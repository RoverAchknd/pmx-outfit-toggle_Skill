# -*- coding: utf-8 -*-
"""
build_outfit_blend.py — 通用「PMX 材质表情 → Blender Toggle」构建器（Blender 4.2 LTS）

前置：当前打开的 .blend 是 import_pmx.py 生成的 base_import.blend（含未绑定的 MMD 根对象与材质表情）。
用法：
  blender.exe -b work/base_import.blend --python-exit-code 1 --python build_outfit_blend.py -- \
      --config work/outfit_config.json --out-blend "C:/.../MyModel_Outfit.blend" \
      --manifest work/manifest.json [--panel-script path/to/pmx_outfit_panel.py] [--no-pack]

配置语义见 references/config_reference.md。本脚本不硬编码任何模型/角色/表情名。
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

import addon_utils
import bpy
from mathutils import Vector

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PANEL = SKILL_ROOT / "assets" / "templates" / "pmx_outfit_panel.py"
CONFIG_TEXT_NAME = "pmx_outfit_config.json"


def ensure_mmd_tools():
    """确保 mmd_tools 算子可用（不同安装方式：扩展 / 传统 addon）。"""
    if "morph_slider_setup" in dir(bpy.ops.mmd_tools):
        return
    cands = ["bl_ext.blender_org.mmd_tools", "mmd_tools", "blender_mmd_tools"]
    try:
        cands += [m.__name__ for m in addon_utils.modules() if "mmd_tools" in m.__name__.lower()]
    except Exception:
        pass
    for name in cands:
        try:
            addon_utils.enable(name, default_set=True, persistent=True)
        except Exception:
            pass
        if "morph_slider_setup" in dir(bpy.ops.mmd_tools):
            return
    raise RuntimeError("mmd_tools 未启用或版本过旧（需要 morph_slider_setup 算子，mmd_tools 4.x）")


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--out-blend", required=True)
    p.add_argument("--manifest", default="")
    p.add_argument("--panel-script", default=str(DEFAULT_PANEL))
    p.add_argument("--no-pack", action="store_true")
    return p.parse_args(argv)


def allowed_icons():
    try:
        icons = {i.identifier for i in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items}
    except Exception:
        return None
    return icons | {"NONE"}


def check_icon(icon, allowed, where, errors):
    if not icon or icon == "NONE" or allowed is None:
        return
    if icon not in allowed:
        errors.append(f"[icon] {where} 使用了不存在的 Blender 图标: {icon!r}")


def _derived_entries(spec):
    """解析 toggle/preset 的 derived 配置，返回 ([(材质名, 偏移类型, alpha 值)], error)。"""
    ty = str(spec.get("offset_type", "MULT")).upper()
    if ty not in ("ADD", "MULT"):
        return [], f"derived.offset_type 仅支持 ADD / MULT，实际为 {ty!r}"
    default_alpha = 0.0 if ty == "MULT" else -1.0
    raw = []
    for e in spec.get("entries") or []:
        if not isinstance(e, dict) or not e.get("material"):
            return [], f"derived.entries 条目缺少 material: {e!r}"
        raw.append((str(e["material"]), float(e.get("alpha", default_alpha))))
    for mat in spec.get("materials") or []:
        raw.append((str(mat), float(spec.get("alpha", default_alpha))))
    if not raw:
        return [], "derived 至少需要 materials 或 entries"
    return [(m, ty, a) for m, a in raw], ""


def ensure_derived_morphs(mr, config):
    """按 config 中 toggles/presets 的 derived 声明补建材质表情（原生 PMX 缺失的换装项）。

    MULT：diffuse_color 存 (1,1,1,Alpha2)，Alpha2=0 为乘算隐藏、1 为不变；
    ADD ：diffuse_color 存 (0,0,0,Alpha 偏移)，-1 为加算隐藏、+1 为加算显示。
    返回 (derived_keys, errors)。已存在且内容一致时幂等复用；与原生表情重名且内容不同则报错。
    """
    errors, derived_keys = [], []
    mesh_name, best = "", -1
    for ob in bpy.data.objects:
        if ob.type == "MESH" and len(ob.data.vertices) > best and getattr(ob, "mmd_type", "NONE") != "RIGID_BODY":
            best, mesh_name = len(ob.data.vertices), ob.data.name
    existing_map = {m.name: m for m in mr.material_morphs}
    specs = [(x, "toggle") for x in (config.get("toggles") or [])] + [(x, "preset") for x in (config.get("presets") or [])]
    for item, where in specs:
        spec = item.get("derived")
        if not spec:
            continue
        key = item.get("key")
        entries, err = _derived_entries(spec)
        if err:
            errors.append(f"{where} {key!r} 的 derived 配置无效: {err}")
            continue
        bad_mats = sorted({m for m, _, _ in entries if m not in bpy.data.materials})
        if bad_mats:
            errors.append(f"{where} {key!r} 的 derived 引用了不存在的材质: {bad_mats}")
            continue
        want = sorted((m, ty, round(a, 6)) for m, ty, a in entries)
        if key in existing_map:
            cur = sorted((d.material, str(d.offset_type), round(float(d.diffuse_color[3]), 6)) for d in existing_map[key].data)
            if cur == want:
                derived_keys.append(key)
            else:
                errors.append(f"{where} {key!r} 的 derived 与已有同名材质表情冲突（疑似与原生表情重名）: 现有 {cur}，期望 {want}")
            continue
        mm = mr.material_morphs.add()
        mm.name = key
        mm.name_e = str(spec.get("name_e", ""))
        mm.category = "OTHER"
        for m, ty, a in entries:
            d = mm.data.add()
            if mesh_name:
                d.related_mesh = mesh_name
            d.material = m
            d.offset_type = ty
            d.diffuse_color = (1.0, 1.0, 1.0, a) if ty == "MULT" else (0.0, 0.0, 0.0, a)
        derived_keys.append(key)
        print("DERIVED_MORPH", key, [(m, ty, round(a, 4)) for m, ty, a in entries])
    return derived_keys, errors


def validate_config(config, morph_names, morph_offset_types=None, derived_keys=None):
    """返回 (errors, warnings, normalized_struct)。"""
    errors, warnings = [], []
    morph_offset_types = morph_offset_types or {}
    derived_set = set(derived_keys or ())
    if config.get("schema_version") != 1:
        errors.append("schema_version 必须为 1")
    project = config.get("project") or {}
    for field in ("panel_title", "panel_category", "control_object", "output_basename", "panel_script_name"):
        if not project.get(field):
            errors.append(f"project.{field} 缺失")
    ui = config.get("ui") or {}

    morph_set = set(morph_names)
    presets = list(config.get("presets") or [])
    toggles = list(config.get("toggles") or [])
    ignore = list(config.get("ignore_morphs") or [])
    preset_keys = [p.get("key") for p in presets]
    toggle_keys = [t.get("key") for t in toggles]

    # 唯一性 & 与模型表情的覆盖关系
    for label, keys in (("presets", preset_keys), ("toggles", toggle_keys), ("ignore_morphs", ignore)):
        for k in keys:
            if not k:
                errors.append(f"{label} 中存在空 key")
        dup = sorted({k for k in keys if keys.count(k) > 1})
        if dup:
            errors.append(f"{label} 中 key 重复: {dup}")
    overlap = sorted((set(preset_keys) & set(toggle_keys)) | (set(preset_keys) & set(ignore)) | (set(toggle_keys) & set(ignore)))
    if overlap:
        errors.append(f"同一个材质表情被重复归类: {overlap}")
    unknown = sorted((set(preset_keys) | set(toggle_keys) | set(ignore)) - morph_set)
    if unknown:
        errors.append(f"配置引用了模型里不存在的材质表情: {unknown}（模型共有: {morph_names}）")
    bad_ignore = sorted(derived_set & set(ignore))
    if bad_ignore:
        errors.append(f"构建补建（derived）的开关不应列入 ignore_morphs: {bad_ignore}")
    # 原生材质表情必须全部被覆盖；derived 补建项不参与“覆盖原生”计数
    native_set = morph_set - derived_set
    uncovered = sorted(native_set - set(preset_keys) - set(toggle_keys) - set(ignore))
    if uncovered:
        errors.append(f"以下材质表情未被配置覆盖（请归入 presets/toggles 或 ignore_morphs）: {uncovered}")
    # 支持 ADD（加算，MMDMorphAdd）与 MULT（乘算，MMDMorphMul）两类材质偏移；
    # 两类都由同一个 .placeholder 同名形态键驱动 Fac，面板/驱动逻辑一致，仅验收公式不同。
    allowed_offsets = {"ADD", "MULT"}
    bad_offset = sorted(
        k for k in set(preset_keys) | set(toggle_keys)
        if morph_offset_types.get(k) and set(morph_offset_types[k]) - allowed_offsets
    )
    if bad_offset:
        errors.append(f"以下被使用的材质表情含不支持的偏移类型（仅支持 ADD / MULT）: {bad_offset}；请改列入 ignore_morphs")

    # 预设
    for p in presets:
        k = p.get("key")
        if not p.get("label"):
            errors.append(f"preset {k!r} 缺少 label")
        check_icon(p.get("icon", "NONE"), allowed_icons(), f"presets[{k}].icon", errors)
        exp = p.get("expand") or []
        for e in exp:
            if e not in toggle_keys:
                errors.append(f"preset {k!r} 的 expand 引用了未知 toggle: {e!r}")
                continue
            tm = next(t for t in toggles if t["key"] == e)
            if not tm.get("gated_by_presets", True):
                errors.append(f"preset {k!r} 的 expand 不能包含独立材质开关: {e!r}（gated_by_presets=false）")
    prio = list(config.get("preset_priority") or [])
    if prio:
        if sorted(prio) != sorted(preset_keys):
            errors.append(f"preset_priority 必须与 presets 的 key 集合完全一致；presets={preset_keys}, priority={prio}")
    else:
        prio = list(reversed(preset_keys))
        warnings.append("preset_priority 缺失，按 presets 逆序处理（后列出者优先级高）")
    # 去重并保持高→低
    prio = [k for k in prio if k in preset_keys]

    # 开关
    group_ids = [g.get("id") for g in (config.get("groups") or [])]
    if len(group_ids) != len(set(group_ids)):
        errors.append(f"groups.id 重复: {group_ids}")
    for t in toggles:
        k = t.get("key")
        if not t.get("label"):
            t["label"] = k
        if t.get("group") not in group_ids:
            errors.append(f"toggle {k!r} 的 group={t.get('group')!r} 不在 groups 中: {group_ids}")
        check_icon(t.get("icon", "NONE"), allowed_icons(), f"toggles[{k}].icon", errors)

    # 独占组
    seen_members = {}
    exclusive_groups = []
    for gi, group in enumerate(config.get("exclusive_groups") or []):
        if not isinstance(group, list) or len(group) < 2:
            errors.append(f"exclusive_groups[{gi}] 必须是长度≥2 的 key 列表（高优先级在前）")
            continue
        for k in group:
            if k not in toggle_keys:
                errors.append(f"exclusive_groups[{gi}] 成员 {k!r} 不是 toggles 中的 key")
            elif k in seen_members:
                errors.append(f"独占组成员 {k!r} 同时出现在多个 exclusive_groups 中")
            else:
                seen_members[k] = gi
            if k in toggle_keys and not next(t for t in toggles if t["key"] == k).get("gated_by_presets", True):
                errors.append(f"独立材质开关 {k!r} 不应加入 exclusive_groups")
        exclusive_groups.append(list(group))

    # 图标
    check_icon(ui.get("full_icon", "LOOP_BACK"), allowed_icons(), "ui.full_icon", errors)
    check_icon(ui.get("preset_section_icon", ""), allowed_icons(), "ui.preset_section_icon", errors)
    check_icon(ui.get("locked_icon", ""), allowed_icons(), "ui.locked_icon", errors)
    check_icon(ui.get("expand_icon", ""), allowed_icons(), "ui.expand_icon", errors)
    check_icon(ui.get("reset_icon", ""), allowed_icons(), "ui.reset_icon", errors)
    check_icon(ui.get("status_icon", ""), allowed_icons(), "ui.status_icon", errors)
    check_icon(ui.get("tip_icon", ""), allowed_icons(), "ui.tip_icon", errors)
    check_icon(ui.get("locked_tip_icon", ""), allowed_icons(), "ui.locked_tip_icon", errors)
    for g in config.get("groups") or []:
        check_icon(g.get("icon", ""), allowed_icons(), f"groups[{g.get('id')}].icon", errors)

    return errors, warnings, {
        "presets": presets,
        "toggles": toggles,
        "preset_keys": preset_keys,
        "toggle_keys": toggle_keys,
        "preset_priority": prio,
        "exclusive_groups": exclusive_groups,
        "ignore_morphs": ignore,
    }


def build_driver_expressions(struct):
    """根据「预设优先级 + 独占组 + 门控」生成 21 类通用驱动表达式。

    返回 (all_keys, var_names, expressions, meta)
    - 变量名：v0, v1, ... 按 all_keys 顺序
    - 预设 eff_j = x_j * Π_{更高优先级 h}(1-x_h)
    - 门控 gate = Π_所有预设(1-x_p)
    - toggle eff = x_t * Π_{同组更高优先级 h}(1-x_h)；gated_by_presets=true 时再乘 gate
    """
    presets, toggles = struct["presets"], struct["toggles"]
    priority = struct["preset_priority"]
    all_keys = [p["key"] for p in presets] + [t["key"] for t in toggles]
    var_names = {key: f"v{i}" for i, key in enumerate(all_keys)}

    gate_terms = [f"(1-{var_names[p]})" for p in priority]
    gate = "*".join(gate_terms) if gate_terms else ""

    expressions = {}
    meta = {}
    for idx, pkey in enumerate(priority):
        terms = [var_names[pkey]] + [f"(1-{var_names[h]})" for h in priority[:idx]]
        expressions[pkey] = "*".join(terms)
        meta[pkey] = {"kind": "preset", "priority": idx, "gated": False, "higher_priority": priority[:idx]}

    higher_map = {}
    for group in struct["exclusive_groups"]:
        for i, k in enumerate(group):
            higher_map[k] = group[:i]

    for t in toggles:
        key = t["key"]
        gated = bool(t.get("gated_by_presets", True))
        higher = higher_map.get(key, [])
        base_terms = [var_names[key]] + [f"(1-{var_names[h]})" for h in higher]
        base = "*".join(base_terms)
        if higher and len(base_terms) > 1:
            base = f"({base})"
        if gated and gate:
            expr = f"{gate}*{base}"
        else:
            expr = base
        # 形如 v3*(1-v2) 已经自带括号规则；单变量保持简洁
        expressions[key] = expr
        meta[key] = {"kind": "toggle", "gated": gated, "higher_priority": higher}
    return all_keys, var_names, expressions, meta


def usage_text(config):
    project = config.get("project", {})
    ui = config.get("ui", {})
    launcher = project.get("launcher_name", "启动换装.cmd")
    panel = project.get("panel_script_name", "pmx_outfit_panel.py")
    title = project.get("panel_title", project.get("title", "换装 Toggle"))
    docs = config.get("docs", {})
    lines = [
        f"{title}（Blender 4.2 LTS）使用说明",
        "=" * 58,
        "",
        "【最快打开方式】",
        f"双击“{launcher}”。它会用本机 Blender 4.2 LTS 打开本文件，并临时加载“{panel}”（不改动 Blender 配置）。",
        f"进入 3D 视图后按 N 打开右侧栏，点击“{project.get('panel_category', '换装')}”页签即可看到全部 Toggle 按钮。",
        "",
        "【直接双击本 .blend 打开时】",
        f"方式 A（无需脚本）：选中“{project.get('control_object')}”（打开文件时默认已选中），",
        "  到 属性编辑器 > 物体属性 > 自定义属性 直接勾选各布尔开关，效果与面板一致。",
        f"方式 B（在文件内启用面板）：切到 Scripting 工作区，在文本编辑器选择“{panel}”，点 ▶ 运行，",
        f"  再回 Layout 工作区，按 N 打开“{project.get('panel_category', '换装')}”页签（每次重启 Blender 后需重新运行一次）。",
        "",
        "【换装逻辑】",
        "1. 所有 Toggle 与材质表情同名、一一对应，最终只驱动 .placeholder 同名形态键（原生材质表情，或配置 derived 声明的构建补建材质显隐表情）。",
        f"2. 整体形态为“{ui.get('full_button', '全装')} / " + " / ".join(p.get("label", p["key"]) for p in config.get("presets", [])) + "”单选。",
        f"3. 预设激活时，被门控的逐件开关自动锁定并置灰；点“{ui.get('expand_label', '转为逐件调整')}”可展开为等价的逐件组合。",
        "4. 互斥组（高→低优先级）：" + ("；".join(" > ".join(g) for g in config.get("exclusive_groups", [])) if config.get("exclusive_groups") else "无") + "。",
        "   面板中开启高/低任一方会自动关闭同组其他项；直接改属性同时开启时，驱动器保证只让最高优先级生效。",
        "5. 标记为独立材质开关（gated_by_presets=false）的项不受预设门控，可与任意形态叠加。",
        "",
        "【注意事项】",
        "· 所有贴图已打包进本 .blend，可单独拷走，不依赖原始压缩包或 tex 文件夹。",
        "· 不要再运行 mmd_tools 的 Bind / UNBIND 重绑滑块，否则本文件的驱动器会被覆盖。",
        "· 面板脚本只读写控制空物体上的布尔自定义属性，不改模型/权重/贴图，不联网。",
        "",
    ]
    derived_keys = [x["key"] for x in (config.get("toggles") or []) + (config.get("presets") or []) if x.get("derived")]
    if derived_keys:
        lines.append("   构建补建材质表情（原 PMX 未提供对应原生表情，由配置 derived 声明生成）：" + "、".join(derived_keys) + "。")
    extra = docs.get("extra_notes") or []
    if extra:
        lines.append("【补充说明】")
        lines.extend("· " + str(x) for x in extra)
        lines.append("")
    credits = docs.get("credits") or []
    if credits:
        lines.append("【署名与使用规约（发布作品请保留）】")
        lines.extend(str(x) for x in credits)
        lines.append("")
    return "\n".join(lines)


def main():
    args = parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = Path(args.manifest).resolve() if args.manifest else out_blend.parent / (out_blend.stem + "_manifest.json")

    scene = bpy.context.scene
    roots = [o for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == "ROOT"]
    if len(roots) != 1:
        raise RuntimeError(f"期望 1 个 MMD 根对象，实际 {len(roots)}")
    root = roots[0]
    mr = root.mmd_root
    # 依据 config.derived 补建原生 PMX 缺失的材质显隐表情（必须在 BIND 与校验之前）
    derived_keys, derived_errors = ensure_derived_morphs(mr, config)
    if derived_errors:
        for e in derived_errors:
            print("CONFIG_ERROR", e)
        raise RuntimeError(f"derived 配置校验失败，共 {len(derived_errors)} 个错误")
    morph_names = [m.name for m in mr.material_morphs]
    morph_types = {m.name: sorted({str(getattr(d, "offset_type", "ADD")) for d in m.data}) for m in mr.material_morphs}
    errors, warnings, struct = validate_config(config, morph_names, morph_types, derived_keys=derived_keys)
    for w in warnings:
        print("CONFIG_WARN", w)
    if errors:
        for e in errors:
            print("CONFIG_ERROR", e)
        raise RuntimeError(f"配置校验失败，共 {len(errors)} 个错误")

    project = config["project"]
    all_keys, var_names, expressions, meta = build_driver_expressions(struct)

    # 1) 绑定 mmd_tools 滑块
    if ".placeholder" not in bpy.data.objects:
        ensure_mmd_tools()
        bpy.context.view_layer.objects.active = root
        root.select_set(True)
        res = bpy.ops.mmd_tools.morph_slider_setup(type="BIND")
        if res != {"FINISHED"}:
            raise RuntimeError(f"mmd_tools.morph_slider_setup(BIND) 返回 {res}")
    ph = bpy.data.objects[".placeholder"]
    kbs = ph.data.shape_keys.key_blocks
    missing = [k for k in all_keys if k not in kbs]
    if missing:
        raise RuntimeError(f".placeholder 缺少形态键: {missing}")
    for key in all_keys:
        try:
            ph.data.shape_keys.driver_remove(f'key_blocks["{key}"].value')
        except Exception:
            pass
    ph.hide_viewport = True
    ph.hide_render = True
    dummy = bpy.data.objects.get(".dummy_armature")
    if dummy is not None:
        dummy.hide_viewport = True
        dummy.hide_render = True

    # 2) 控制空物体 + 布尔属性
    ctrl_name = project["control_object"]
    old = bpy.data.objects.get(ctrl_name)
    if old is not None:
        raise RuntimeError(f"对象名已存在: {ctrl_name!r}，请更换 project.control_object")
    ctrl = bpy.data.objects.new(ctrl_name, None)
    ctrl.empty_display_type = "PLAIN_AXES"
    ctrl.empty_display_size = 0.15
    ctrl.location = (-1.05, 0.0, 0.95)
    ctrl.hide_render = True
    ctrl_col = bpy.data.collections.new(ctrl_name + "（控制）")
    scene.collection.children.link(ctrl_col)
    ctrl_col.objects.link(ctrl)

    descriptions = {}
    for p in struct["presets"]:
        descriptions[p["key"]] = p.get("description") or f"预设：{p.get('label', p['key'])}"
    for t in struct["toggles"]:
        descriptions[t["key"]] = t.get("description") or f"开关：{t.get('label', t['key'])}"
    for key in all_keys:
        ctrl[key] = False
        try:
            ctrl.id_properties_ui(key).update(description=descriptions[key], default=False)
        except Exception:
            pass
    scene["pmx_outfit_control"] = ctrl.name
    scene["pmx_outfit_schema"] = 1
    scene["pmx_outfit_project"] = project.get("id", "")
    scene["pmx_outfit_config_text"] = CONFIG_TEXT_NAME
    scene["pmx_outfit_panel_script"] = project.get("panel_script_name", "pmx_outfit_panel.py")

    # 3) 驱动器
    driver_report = {}
    for key in all_keys:
        expr = expressions[key]
        kb = kbs[key]
        kb.slider_min = 0.0
        kb.slider_max = 1.0
        fc = kb.driver_add("value")
        drv = fc.driver
        drv.type = "SCRIPTED"
        for v in reversed(drv.variables):
            drv.variables.remove(v)
        used = sorted(set(re.findall(r"v\d+", expr)), key=lambda s: int(s[1:]))
        for vname in used:
            prop = next(k for k, vn in var_names.items() if vn == vname)
            var = drv.variables.new()
            var.name = vname
            var.type = "SINGLE_PROP"
            tgt = var.targets[0]
            tgt.id_type = "OBJECT"
            tgt.id = ctrl
            tgt.data_path = f'["{prop}"]'
        drv.expression = expr
        driver_report[key] = {"expr": expr, "vars": {v: next(k for k, vn in var_names.items() if vn == v) for v in used}}

    # 4) 摄影棚（可选）
    studio_cfg = config.get("studio") or {}
    if studio_cfg.get("enabled", True):
        studio = bpy.data.collections.new(project.get("id", "outfit") + " · 摄影棚（仅渲染用）")
        scene.collection.children.link(studio)
        world_cfg = studio_cfg.get("world", {})
        world = bpy.data.worlds.new(f"{project.get('id', 'outfit')}_world")
        world.use_nodes = True
        bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        bg.inputs[0].default_value = list(world_cfg.get("color", [0.14, 0.15, 0.18])) + [1.0]
        bg.inputs[1].default_value = float(world_cfg.get("strength", 0.45))
        scene.world = world

        cam_cfg = studio_cfg.get("camera", {})
        auto_frame = bool(cam_cfg.get("auto", False))
        model_min = model_max = None
        if auto_frame:
            # 自动取景：取所有非刚体网格的求值后世界坐标，用 0.5–99.5 百分位剔除离群点（避免个别游离顶点把相机关得太远）
            try:
                import numpy as np
                dg = bpy.context.evaluated_depsgraph_get()
                chunks = []
                for ob in bpy.data.objects:
                    if (
                        ob.type == "MESH"
                        and len(ob.data.vertices) > 0
                        and getattr(ob, "mmd_type", "NONE") != "RIGID_BODY"
                        and not ob.name.startswith("mmd_tools_rigid")
                    ):
                        try:
                            ev = ob.evaluated_get(dg)
                            me = ev.to_mesh()
                            n = len(me.vertices)
                            if n:
                                arr = np.empty(n * 3, dtype=np.float32)
                                me.vertices.foreach_get("co", arr)
                                arr = arr.reshape(n, 3)
                                mw = np.array(ev.matrix_world)
                                arr = arr @ mw[:3, :3].T + mw[:3, 3]
                                chunks.append(arr)
                            ev.to_mesh_clear()
                        except Exception:
                            pass
                if chunks:
                    pts = np.vstack(chunks)
                    lo = np.percentile(pts, 0.5, axis=0)
                    hi = np.percentile(pts, 99.5, axis=0)
                    model_min = Vector((float(lo[0]), float(lo[1]), float(lo[2])))
                    model_max = Vector((float(hi[0]), float(hi[1]), float(hi[2])))
            except Exception as exc:
                print("AUTO_FRAME_FALLBACK", repr(exc))
                pts = []
                for ob in bpy.data.objects:
                    if (
                        ob.type == "MESH"
                        and len(ob.data.vertices) > 0
                        and getattr(ob, "mmd_type", "NONE") != "RIGID_BODY"
                        and not ob.name.startswith("mmd_tools_rigid")
                    ):
                        for c in ob.bound_box:
                            pts.append(ob.matrix_world @ Vector(c))
                if pts:
                    model_min = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
                    model_max = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))

        ground_cfg = studio_cfg.get("ground", {})
        gm = bpy.data.materials.new(f"{project.get('id', 'outfit')}_ground")
        gm.use_nodes = True
        gbsdf = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        gbsdf.inputs["Base Color"].default_value = list(ground_cfg.get("color", [0.095, 0.105, 0.125])) + [1.0]
        gbsdf.inputs["Roughness"].default_value = float(ground_cfg.get("roughness", 0.72))
        ground_z = (
            model_min.z - float(ground_cfg.get("z_offset", 0.008))
            if (auto_frame and model_min is not None)
            else float(ground_cfg.get("z", -0.008))
        )
        bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, ground_z))
        ground = bpy.context.active_object
        ground.name = f"{project.get('id', 'outfit')}_ground"
        ground.data.materials.append(gm)
        for c in list(ground.users_collection):
            c.objects.unlink(ground)
        studio.objects.link(ground)

        cam_data = bpy.data.cameras.new(f"{project.get('id', 'outfit')}_camera")
        cam = bpy.data.objects.new(f"{project.get('id', 'outfit')}_camera", cam_data)
        studio.objects.link(cam)
        res_x, res_y = cam_cfg.get("resolution", [800, 1200])
        lens = float(cam_cfg.get("lens", 66))
        if auto_frame and model_min is not None:
            height = max(model_max.z - model_min.z, 1e-3)
            width = max(model_max.x - model_min.x, model_max.y - model_min.y, height * 0.45)
            sensor = 36.0
            # sensor_fit=AUTO：36mm 对应长边
            if res_y >= res_x:
                vfov = 2.0 * math.atan((sensor / 2.0) / lens)
                hfov = 2.0 * math.atan((sensor * res_x / res_y / 2.0) / lens)
            else:
                hfov = 2.0 * math.atan((sensor / 2.0) / lens)
                vfov = 2.0 * math.atan((sensor * res_y / res_x / 2.0) / lens)
            dist = max(
                (height * 1.12 / 2.0) / math.tan(vfov / 2.0),
                (width * 1.08 / 2.0) / math.tan(hfov / 2.0),
            )
            cam_target = Vector((
                (model_min.x + model_max.x) / 2.0,
                (model_min.y + model_max.y) / 2.0,
                model_min.z + height * 0.52,
            ))
            cam_angle = math.radians(float(cam_cfg.get("yaw_deg", 9.0)))
            cam.location = (
                cam_target.x + math.sin(cam_angle) * dist,
                cam_target.y - math.cos(cam_angle) * dist,
                cam_target.z + 0.02 * dist,
            )
        else:
            cam.location = tuple(cam_cfg.get("location", [0.57, -3.55, 0.86]))
            cam_target = Vector(tuple(cam_cfg.get("target", [0.0, 0.0, 0.78])))
        cam.rotation_euler = (cam_target - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam_data.lens = lens
        cam_data.clip_start = 0.05
        cam_data.clip_end = 100
        scene.camera = cam

        for lc in studio_cfg.get("lights", []):
            ld = bpy.data.lights.new(str(lc.get("name", "light")), "AREA")
            ld.energy = float(lc.get("energy", 200))
            ld.shape = "DISK"
            ld.size = float(lc.get("size", 2.0))
            ld.color = tuple(lc.get("color", [1.0, 1.0, 1.0]))
            lo = bpy.data.objects.new(str(lc.get("name", "light")), ld)
            studio.objects.link(lo)
            lo.location = tuple(lc.get("location", [1.5, -2.5, 2.5]))
            lo.rotation_euler = (Vector(tuple(lc.get("target", [0, 0, 0.85]))) - lo.location).to_track_quat("-Z", "Y").to_euler()

        res_x, res_y = cam_cfg.get("resolution", [800, 1200])
        scene.render.engine = "BLENDER_EEVEE_NEXT"
        scene.render.resolution_x = int(res_x)
        scene.render.resolution_y = int(res_y)
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.filepath = f"//{project.get('preview_name', 'preview.png')}"
        try:
            scene.view_settings.view_transform = studio_cfg.get("view_transform", "Standard")
            scene.view_settings.look = studio_cfg.get("look", "None")
        except Exception:
            pass
        scene.view_settings.exposure = 0.0
        scene.view_settings.gamma = 1.0
        scene.eevee.taa_render_samples = int(cam_cfg.get("samples", 32))

    # 5) 文本块
    def set_text(name, body):
        txt = bpy.data.texts.get(name) or bpy.data.texts.new(name)
        txt.clear()
        txt.write(body)
        txt.use_module = False
        txt.use_fake_user = True
        return txt

    set_text(CONFIG_TEXT_NAME, json.dumps(config, ensure_ascii=False, indent=2))
    panel_path = Path(args.panel_script)
    set_text(project.get("panel_script_name", "pmx_outfit_panel.py"), panel_path.read_text(encoding="utf-8"))
    set_text("★使用说明（先看我）", usage_text(config))

    morph_effect = {m.name: {d.material: float(d.diffuse_color[3]) for d in m.data} for m in mr.material_morphs}
    lines = ["序号\t类型\t控制项(Toggle)\t原生材质表情\t作用材质", "=" * 78]
    idx = 0
    for p in struct["presets"]:
        idx += 1
        lines.append(f"{idx:02d}\t预设\t{p['key']}\t{p['key']}\t{'、'.join(sorted(morph_effect.get(p['key'], {})))}")
    for t in struct["toggles"]:
        idx += 1
        kind = "逐件" if t.get("gated_by_presets", True) else "独立材质"
        lines.append(f"{idx:02d}\t{kind}\t{t['key']}\t{t['key']}\t{'、'.join(sorted(morph_effect.get(t['key'], {})))}")
    lines += ["", "驱动器表达式（v0.. 为控制布尔属性；高→低优先级见 config.preset_priority / exclusive_groups）："]
    for key in all_keys:
        lines.append(f"  .placeholder[\"{key}\"] = {expressions[key]}")
    set_text("换装项与材质对照表", "\n".join(lines))

    # 6) 打包贴图 + 保存
    missing_images = []
    if not args.no_pack:
        bpy.ops.file.pack_all()
        for im in bpy.data.images:
            if im.source in {"FILE", "SEQUENCE", "MOVIE"} and im.packed_file is None:
                missing_images.append(im.name)
        if missing_images:
            print("IMAGE_PACK_MISSING", missing_images)

    for ob in bpy.data.objects:
        try:
            ob.select_set(False)
        except Exception:
            pass
    bpy.context.view_layer.objects.active = ctrl
    ctrl.select_set(True)
    scene.frame_set(1)

    manifest = {
        "schema_version": 1,
        "project": project,
        "blend": str(out_blend),
        "panel_script": str(panel_path.resolve()),
        "control_object": ctrl.name,
        "config_text": CONFIG_TEXT_NAME,
        "all_prop_keys": all_keys,
        "var_names": var_names,
        "expressions": expressions,
        "driver_meta": meta,
        "drivers": driver_report,
        "preset_priority": struct["preset_priority"],
        "presets": [{"key": p["key"], "label": p.get("label", p["key"]), "expand": p.get("expand", [])} for p in struct["presets"]],
        "toggles": [{"key": t["key"], "label": t.get("label", t["key"]), "group": t["group"], "gated_by_presets": bool(t.get("gated_by_presets", True))} for t in struct["toggles"]],
        "exclusive_groups": struct["exclusive_groups"],
        "ignore_morphs": struct["ignore_morphs"],
        "material_morphs": morph_effect,
        "pack_missing": missing_images,
        "warnings": warnings,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), compress=True)
    print("BUILD_OK", json.dumps({
        "blend": str(out_blend),
        "size_MB": round(out_blend.stat().st_size / 1048576, 2),
        "manifest": str(manifest_path),
        "toggles": len(all_keys),
        "pack_missing": missing_images,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
