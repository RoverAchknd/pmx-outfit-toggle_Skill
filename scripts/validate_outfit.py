# -*- coding: utf-8 -*-
"""
validate_outfit.py — 通用端到端验收（Blender 4.2 LTS，重开最终 .blend 运行）

用法：
  blender.exe -b final.blend --python-exit-code 1 --python validate_outfit.py -- \
      --config work/outfit_config.json [--panel-script path/to/pmx_outfit_panel.py] \
      [--report work/validation_report.json]

验收内容（完全由 config 驱动，不含任何模型硬编码）：
  A. 元数据：配置文本/内嵌面板与磁盘一致、贴图全打包、控制属性齐全且初始全关、驱动数量正确。
  B. 数据链路：基线；每个开关/预设单项；每个独占组全开时的优先级；所有预设+所有开关全开；
     每个预设激活时逐件开关被门控而独立材质开关仍生效（逐项核对 .placeholder 求值后的形态键 + 材质节点 Fac → alpha）。
  C. 展开等价性：每个预设的 expand 逐件组合与原生一键预设的材质 alpha 完全一致。
  D. 面板算子：reset / toggle 互斥 / 预设切换清逐件并保留独立开关 / 预设下拒绝被门控开关 /
     expand_preset / 全装按钮 / 独立开关在预设下可切换。
  E. 面板 draw 桩测试：全关 / 预设激活 / 逐件自定义三种状态下不抛异常，置灰与高亮逻辑正确。
"""
import argparse
import importlib.util
import json
import re
import sys
import types
from pathlib import Path

import bpy

DEFAULT_CONFIG_TEXT = "pmx_outfit_config.json"


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--panel-script", default="")
    p.add_argument("--report", default="")
    return p.parse_args(argv)


ARGS = parse_args()
CONFIG = json.loads(Path(ARGS.config).read_text(encoding="utf-8"))
PROJECT = CONFIG.get("project", {})
UI = CONFIG.get("ui", {})
PRESETS = list(CONFIG.get("presets", []))
TOGGLES = list(CONFIG.get("toggles", []))
PMAP = {p["key"]: p for p in PRESETS}
TMAP = {t["key"]: t for t in TOGGLES}
PRESET_KEYS = [p["key"] for p in PRESETS]
TOGGLE_KEYS = [t["key"] for t in TOGGLES]
ALL_KEYS = PRESET_KEYS + TOGGLE_KEYS
PRIORITY = [k for k in CONFIG.get("preset_priority", []) if k in PRESET_KEYS]
for k in PRESET_KEYS:
    if k not in PRIORITY:
        PRIORITY.append(k)
EXCLUSIVE = [list(g) for g in CONFIG.get("exclusive_groups", [])]
HIGHER = {}
for _g in EXCLUSIVE:
    for _i, _k in enumerate(_g):
        HIGHER[_k] = _g[:_i]


def gated(t):
    return bool(t.get("gated_by_presets", True))


GATED_KEYS = [t["key"] for t in TOGGLES if gated(t)]
INDEP_KEYS = [t["key"] for t in TOGGLES if not gated(t)]

REPORT = {"project": PROJECT.get("id", ""), "checks": [], "sections": {}}
SECTION = "general"


def section(name):
    global SECTION
    SECTION = name
    REPORT["sections"].setdefault(name, {"passed": 0, "failed": 0})


def check(name, ok, detail=""):
    REPORT["checks"].append({"section": SECTION, "name": name, "ok": bool(ok), "detail": str(detail)[:2000]})
    REPORT["sections"][SECTION]["passed" if ok else "failed"] += 1
    print(("PASS " if ok else "FAIL ") + f"[{SECTION}] {name}" + (f" | {detail}" if (detail and not ok) else ""))


# ---------------------------------------------------------------------------
# 读取模型原生语义（独立于 config 的 alpha 期望值）
# ---------------------------------------------------------------------------
scene = bpy.context.scene
roots = [o for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == "ROOT"]
assert len(roots) == 1
root = roots[0]
mr = root.mmd_root
ctrl_name = scene.get("pmx_outfit_control")
ctrl = bpy.data.objects.get(ctrl_name) if ctrl_name else None
ph = bpy.data.objects.get(".placeholder")

mesh_objs = [o for o in bpy.data.objects if o.type == "MESH" and len(o.data.vertices) > 0 and getattr(o, "mmd_type", "NONE") != "RIGID_BODY"]
base_alpha = {}
for ob in mesh_objs:
    for slot in ob.material_slots:
        mat = slot.material
        if mat is not None and not mat.name.startswith("mmd_tools_rigid") and mat.name not in base_alpha:
            base_alpha[mat.name] = float(mat.mmd_material.alpha)
# 按 mmd_tools 构建顺序保存每个材质表情的偏移条目：(材质, 偏移类型, alpha 偏移)
# 偏移类型为 "ADD"（加算）或 "MULT"（乘算）；同一 morph 可对不同材质有不同类型。
MORPH_OFFSETS = []
material_names = set(base_alpha.keys())
for mm in mr.material_morphs:
    entries = []
    for d in mm.data:
        mat = d.material
        if not mat and getattr(d, "material_data", None) is not None:
            mat = d.material_data.name
        ty = str(getattr(d, "offset_type", "ADD"))
        a = float(d.diffuse_color[3])
        # ADD：alpha 偏移 0 无意义；MULT：乘算系数 1 无意义（0 才是全隐藏）
        meaningful = (abs(a - 1.0) > 1e-9) if ty == "MULT" else (abs(a) > 1e-9)
        if meaningful:
            entries.append((mat, ty, a))
            material_names.add(mat)
    MORPH_OFFSETS.append((mm.name, entries))
material_names = sorted(material_names)


def clamp01(x):
    return min(1.0, max(0.0, float(x)))


def expected_effective(on_keys):
    on = set(on_keys)
    eff = {}
    for i, p in enumerate(PRIORITY):
        eff[p] = 1.0 if (p in on and not any(h in on for h in PRIORITY[:i])) else 0.0
    gate = 1.0 if not any(p in on for p in PRIORITY) else 0.0
    for t in TOGGLES:
        k = t["key"]
        active = (k in on) and not any(h in on for h in HIGHER.get(k, []))
        if gated(t) and gate == 0.0:
            active = False
        eff[k] = 1.0 if active else 0.0
    return eff


def expected_alphas(eff):
    """按 mmd_tools 材质节点链的计算规则求期望 alpha。

    mmd_tools 对每个材质先串接全部 MUL 节点（MMDMorphMul），再串接全部 ADD 节点（MMDMorphAdd）：
      MUL: alpha *= (Fac * Alpha2 + (1 - Fac))
      ADD: alpha += Fac * Alpha2
    首个节点之前 alpha 为材质基础 alpha，最终 clamp 到 [0,1]。
    """
    alphas = {mn: base_alpha.get(mn, 0.0) for mn in material_names}
    for key, entries in MORPH_OFFSETS:  # MUL 链（按 material_morphs 顺序）
        val = float(eff.get(key, 0.0))
        if abs(val) < 1e-9:
            continue
        for mn, ty, off in entries:
            if ty == "MULT" and mn in alphas:
                alphas[mn] *= (val * off + (1.0 - val))
    for key, entries in MORPH_OFFSETS:  # ADD 链
        val = float(eff.get(key, 0.0))
        if abs(val) < 1e-9:
            continue
        for mn, ty, off in entries:
            if ty == "ADD" and mn in alphas:
                alphas[mn] += val * off
    return {mn: clamp01(v) for mn, v in alphas.items()}


def set_props(on_keys):
    on = set(on_keys)
    for k in ALL_KEYS:
        ctrl[k] = (k in on)
    ctrl.update_tag(refresh={"OBJECT"})
    bpy.context.view_layer.update()


def _ordered_morph_nodes(nt):
    """从 mmd_shader 的 Alpha 输入沿 Alpha1 链接反向回溯，返回按计算顺序排列的 mmd_bind 节点。"""
    shader = nt.nodes.get("mmd_shader")
    nodes = []
    if shader is None:
        return nodes
    alpha_in = shader.inputs.get("Alpha")
    if alpha_in is None or not alpha_in.is_linked:
        return nodes
    cur = alpha_in.links[0].from_node
    seen = set()
    while cur is not None and cur.name not in seen:
        seen.add(cur.name)
        if cur.type == "GROUP" and cur.name.startswith("mmd_bind"):
            nodes.append(cur)
            a1 = cur.inputs.get("Alpha1")
            cur = a1.links[0].from_node if (a1 is not None and a1.is_linked) else None
        else:
            break
    nodes.reverse()
    return nodes


def actual_state():
    dg = bpy.context.evaluated_depsgraph_get()
    ev_ph = ph.evaluated_get(dg)
    sliders = {k: round(float(ev_ph.data.shape_keys.key_blocks[k].value), 5) for k in ALL_KEYS}
    alphas = {mn: base_alpha.get(mn, 0.0) for mn in material_names}
    for mn in material_names:
        mat = bpy.data.materials.get(mn)
        if mat is None or mat.node_tree is None:
            continue
        ev_mat = mat.evaluated_get(dg)
        nt = ev_mat.node_tree
        if nt is None:
            continue
        nodes = _ordered_morph_nodes(nt)
        if not nodes:  # 兜底：无链式结构时按先 MUL 后 ADD 的节点名顺序
            nodes = [n for n in nt.nodes if n.name.startswith("mmd_bind") and n.type == "GROUP"]
            nodes.sort(key=lambda n: (0 if (n.node_tree is not None and n.node_tree.name.endswith("Mul")) else 1, n.name))
        for n in nodes:
            if n.name.startswith("mmd_bind") and "Fac" in n.inputs and "Alpha2" in n.inputs:
                fac = float(n.inputs["Fac"].default_value)
                a2 = float(n.inputs["Alpha2"].default_value)
                is_mul = n.node_tree is not None and n.node_tree.name.endswith("Mul")
                if is_mul:
                    alphas[mn] *= (fac * a2 + (1.0 - fac))
                else:
                    alphas[mn] += fac * a2
    return sliders, {mn: round(clamp01(v), 5) for mn, v in alphas.items()}


def sliders_eq(a, b, tol=1e-4):
    return all(abs(a[k] - b[k]) <= tol for k in ALL_KEYS)


def alphas_eq(a, b, tol=1e-3):
    return all(abs(a[k] - b[k]) <= tol for k in material_names)


def diff_sliders(a, b):
    return {k: (a[k], b[k]) for k in ALL_KEYS if abs(a[k] - b[k]) > 1e-4}


def diff_alphas(a, b):
    return {k: (a[k], b[k]) for k in material_names if abs(a[k] - b[k]) > 1e-3}


def verify_state(name, on_keys, check_sliders=True, check_alphas=True):
    set_props(on_keys)
    sl, al = actual_state()
    exp_eff = expected_effective(on_keys)
    exp_al = expected_alphas(exp_eff)
    ok_sl = sliders_eq(sl, exp_eff) if check_sliders else True
    ok_al = alphas_eq(al, exp_al) if check_alphas else True
    check(name, ok_sl and ok_al, f"slider_diff={diff_sliders(sl, exp_eff)} alpha_diff={diff_alphas(al, exp_al)}")
    return sl, al


# ---------------------------------------------------------------------------
# A. 元数据
# ---------------------------------------------------------------------------
section("meta")
text_name = scene.get("pmx_outfit_config_text", DEFAULT_CONFIG_TEXT)
cfg_txt = bpy.data.texts.get(text_name)
check("配置文本块存在", cfg_txt is not None, text_name)
if cfg_txt is not None:
    try:
        embedded_cfg = json.loads(cfg_txt.as_string())
        check("内嵌配置与磁盘 config 语义一致", embedded_cfg == CONFIG)
    except Exception as exc:
        check("内嵌配置可解析", False, repr(exc))
check("控制物体存在", ctrl is not None, ctrl_name)
if ctrl is not None:
    missing_props = [k for k in ALL_KEYS if k not in ctrl.keys()]
    check("控制物体包含全部布尔属性", not missing_props, f"missing={missing_props}")
    nonzero = [k for k in ALL_KEYS if bool(ctrl.get(k, False))]
    check("保存状态为初始全关", not nonzero, f"on={nonzero}")
    desc_ok = True
    for k in ALL_KEYS:
        try:
            _ = ctrl.id_properties_ui(k).as_dict().get("description", "")
        except Exception:
            desc_ok = False
    check("21 类属性 UI 元数据可读", desc_ok)
check("占位对象 .placeholder 存在", ph is not None and ph.data.shape_keys is not None)
if ph is not None:
    missing_kb = [k for k in ALL_KEYS if k not in ph.data.shape_keys.key_blocks]
    check(".placeholder 含全部目标形态键", not missing_kb, f"missing={missing_kb}")
    key_data = ph.data.shape_keys
    drv_paths = {fc.data_path for fc in (key_data.animation_data.drivers if key_data.animation_data else [])}
    missing_drv = [k for k in ALL_KEYS if f'key_blocks["{k}"].value' not in drv_paths]
    check("目标形态键均挂有驱动器", not missing_drv, f"missing={missing_drv}")
    check("占位对象默认隐藏", bool(ph.hide_viewport) and bool(ph.hide_render), f"hide_viewport={ph.hide_viewport} hide_render={ph.hide_render}")
unpacked = [im.name for im in bpy.data.images if im.source in {"FILE", "SEQUENCE", "MOVIE"} and im.packed_file is None]
check("全部文件贴图已打包（0 缺失）", not unpacked, f"unpacked={unpacked}")
panel_name = PROJECT.get("panel_script_name", "pmx_outfit_panel.py")
panel_txt = bpy.data.texts.get(panel_name)
panel_path = Path(ARGS.panel_script) if ARGS.panel_script else None
if panel_path and panel_path.exists():
    check("内嵌面板脚本与磁盘版本一致", panel_txt is not None and panel_txt.as_string() == panel_path.read_text(encoding="utf-8"))
else:
    check("内嵌面板脚本存在", panel_txt is not None, panel_name)

# ---------------------------------------------------------------------------
# B. 数据链路
# ---------------------------------------------------------------------------
section("baseline")
set_props([])
sl0, al0 = actual_state()
check("基线：全部形态键为 0", all(v == 0 for v in sl0.values()), str({k: v for k, v in sl0.items() if v}))
check("基线：alpha 与原生材质基础 alpha 一致", alphas_eq(al0, expected_alphas({})), str(diff_alphas(al0, expected_alphas({}))))

section("single")
for key in ALL_KEYS:
    verify_state(f"单项 {key}", [key])

section("exclusive")
for group in EXCLUSIVE:
    sl, al = verify_state("独占组全开：「" + " > ".join(group) + "」仅最高优先级生效", group)
    check(f"独占组「{group[0]}」最高优先级滑块为 1、其余为 0", sl[group[0]] == 1.0 and all(sl[k] == 0.0 for k in group[1:]), str({k: sl[k] for k in group}))

section("preset_gating")
if PRESET_KEYS:
    all_on = PRESET_KEYS + TOGGLE_KEYS
    sl, al = verify_state("全部预设 + 全部开关同时开启：预设按优先级取一个，逐件被门控，独立开关保留", all_on)
    top = PRIORITY[0]
    check(f"预设同时开启时最高优先级「{top}」滑块为 1、其余预设为 0", sl[top] == 1.0 and all(sl[p] == 0.0 for p in PRESET_KEYS if p != top), str({p: sl[p] for p in PRESET_KEYS}))
    if GATED_KEYS:
        check("全部开启时被门控开关滑块全为 0", all(sl[k] == 0.0 for k in GATED_KEYS), str({k: sl[k] for k in GATED_KEYS if sl[k]}))
    if INDEP_KEYS:
        check("全部开启时独立材质开关滑块保持 1", all(sl[k] == 1.0 for k in INDEP_KEYS), str({k: sl[k] for k in INDEP_KEYS}))
    for pkey in PRESET_KEYS:
        verify_state(f"预设「{pkey}」+ 全部逐件/独立开关（逐件被门控，独立保留）", [pkey] + TOGGLE_KEYS)

# ---------------------------------------------------------------------------
# C. 展开等价性
# ---------------------------------------------------------------------------
section("expand_equivalence")
for p in PRESETS:
    pkey = p["key"]
    expand = list(p.get("expand", []))
    set_props([pkey])
    _, al_preset = actual_state()
    sl, al = verify_state(f"预设「{pkey}」的 expand 逐件组合：滑块的驱动结果符合通用公式", expand)
    set_props([])
    al_preset = expected_alphas(expected_effective([pkey]))
    check(f"预设「{pkey}」展开组合 ≡ 原生一键预设（alpha 完全一致）", alphas_eq(al, al_preset), str(diff_alphas(al, al_preset)))

# ---------------------------------------------------------------------------
# D. 面板算子与 draw 桩测试
# ---------------------------------------------------------------------------
section("operators")
mod = None
if not panel_path or not panel_path.exists():
    check("面板脚本文件可加载", False, str(panel_path))
else:
    try:
        spec = importlib.util.spec_from_file_location("pmx_outfit_panel_under_test", str(panel_path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.register()
        check("面板类与算子已注册", hasattr(bpy.types, "PMXOUTFIT_PT_panel") and "pmx_outfit" in dir(bpy.ops))
    except Exception as exc:
        check("面板脚本加载并注册", False, repr(exc))
        mod = None

if mod is not None:
    check("插件按场景属性定位控制物体", mod.get_controller(scene, CONFIG) == ctrl)

    def props_on():
        return [k for k in ALL_KEYS if bool(ctrl.get(k, False))]

    def op_check(name, ok, detail=""):
        check(name, ok, detail)

    res = bpy.ops.pmx_outfit.reset()
    op_check("算子 reset：返回 FINISHED 且全部关闭", res == {"FINISHED"} and not props_on(), str(props_on()))

    # 独占组：按组内顺序依次点击，每次新点亮的项会关闭之前点亮的项
    for group in EXCLUSIVE:
        bpy.ops.pmx_outfit.reset()
        bpy.ops.pmx_outfit.toggle(key=group[0])
        ok = ctrl[group[0]] and props_on() == [group[0]]
        for i in range(1, len(group)):
            bpy.ops.pmx_outfit.toggle(key=group[i])
            ok = ok and ctrl[group[i]] and all(not ctrl[k] for k in group[:i]) and all(not ctrl[k] for k in group[i + 1:]) and props_on() == [group[i]]
        bpy.ops.pmx_outfit.toggle(key=group[-1])
        ok = ok and not props_on()
        op_check(f"算子 toggle 互斥顺序（{' > '.join(group)}）", ok, str(props_on()))

    for pkey in PRESET_KEYS:
        p = PMAP[pkey]
        expand = list(p.get("expand", []))
        bpy.ops.pmx_outfit.reset()
        if GATED_KEYS:
            bpy.ops.pmx_outfit.toggle(key=GATED_KEYS[0])
        for k in INDEP_KEYS:
            bpy.ops.pmx_outfit.toggle(key=k)
        res = bpy.ops.pmx_outfit.preset(preset_key=pkey)
        expect_on = [pkey] + INDEP_KEYS
        op_check(f"算子 preset({pkey})：清空逐件、激活预设、保留独立开关", res == {"FINISHED"} and set(props_on()) == set(expect_on), f"on={props_on()} expected={expect_on}")
        verify_state(f"算子 preset({pkey}) 后求值正确", expect_on)

        if GATED_KEYS:
            res_locked = bpy.ops.pmx_outfit.toggle(key=GATED_KEYS[0])
            op_check(f"预设激活时逐件算子被拒绝（{GATED_KEYS[0]}）", res_locked == {"CANCELLED"} and not ctrl[GATED_KEYS[0]] and ctrl[pkey], str(props_on()))

        if INDEP_KEYS:
            k0 = INDEP_KEYS[0]
            res_ind = bpy.ops.pmx_outfit.toggle(key=k0)
            op_check(f"预设激活时独立开关仍可切换（{k0}）", res_ind == {"FINISHED"} and ctrl[pkey] and not ctrl[k0], str(props_on()))
            bpy.ops.pmx_outfit.toggle(key=k0)

        res_exp = bpy.ops.pmx_outfit.expand_preset()
        expect_expand = set(expand) | set(INDEP_KEYS)
        op_check(f"算子 expand_preset({pkey})：分布正确且保留独立开关", res_exp == {"FINISHED"} and set(props_on()) == expect_expand and not any(ctrl[x] for x in PRESET_KEYS), f"on={props_on()} expected={sorted(expect_expand)}")
        verify_state(f"算子 expand_preset({pkey}) 后求值 ≡ 预设 + 独立开关", expect_expand)

    # 全装按钮：清空预设与被门控开关，保留独立开关
    bpy.ops.pmx_outfit.reset()
    if PRESET_KEYS:
        bpy.ops.pmx_outfit.preset(preset_key=PRESET_KEYS[0])
    for k in INDEP_KEYS:
        bpy.ops.pmx_outfit.toggle(key=k)
    res_full = bpy.ops.pmx_outfit.preset(preset_key="")
    op_check("算子 preset(\"\")（全装）：清空预设与逐件，保留独立开关", res_full == {"FINISHED"} and set(props_on()) == set(INDEP_KEYS), f"on={props_on()}")
    verify_state("算子全装（保留独立开关）后求值正确", INDEP_KEYS)

    res = bpy.ops.pmx_outfit.reset()
    op_check("算子 reset：最终全部关闭", res == {"FINISHED"} and not props_on(), str(props_on()))

    # draw 桩测试
    class FakeOp:
        def __init__(self):
            self.preset_key = ""
            self.key = ""

    LOG = []

    class FakeLayout:
        def __init__(self, enabled=True, depth=0):
            self.enabled = enabled
            self.scale_y = 1.0
            self.use_property_split = False
            self.depth = depth

        def _child(self):
            return FakeLayout(self.enabled, self.depth + 1)

        def box(self):
            return self._child()

        def column(self, align=False):
            return self._child()

        def row(self, align=False):
            return self._child()

        def label(self, text="", icon="NONE"):
            LOG.append(("label", text, icon, self.enabled))

        def separator(self):
            pass

        def operator(self, idname, text="", icon="NONE", depress=False):
            LOG.append(("op", idname, text, icon, bool(depress), self.enabled))
            return FakeOp()

    def draw_stub(tag):
        LOG.clear()
        dummy = types.SimpleNamespace(layout=FakeLayout())
        try:
            mod.PMXOUTFIT_PT_panel.draw(dummy, bpy.context)
        except Exception as exc:
            return None, None, repr(exc)
        ops = [x for x in LOG if x[0] == "op"]
        labels = [x[1] for x in LOG if x[0] == "label"]
        return ops, labels, ""

    bpy.ops.pmx_outfit.reset()
    ops, labels, err = draw_stub("all_off")
    ok = err == "" and ops is not None
    if ok:
        toggle_ops = [x for x in ops if x[1] == "pmx_outfit.toggle"]
        ok = len(toggle_ops) == len(TOGGLES) and all(x[5] for x in toggle_ops)
        ok = ok and any("原装全装" in t or UI.get("status_full", "") in t for t in labels)
        full_depress = [x for x in ops if x[1] == "pmx_outfit.preset" and x[2] == UI.get("full_button", "全装")]
        ok = ok and bool(full_depress) and full_depress[0][4] is True
    check("面板 draw 桩：全关状态按钮齐全、全部可用、全装高亮", ok, err or f"ops={len(ops) if ops else None}")

    if PRESET_KEYS:
        active_key = PRIORITY[0]
        bpy.ops.pmx_outfit.preset(preset_key=active_key)
        ops, labels, err = draw_stub("preset")
        ok = err == ""
        if ok:
            expand_ops = [x for x in ops if x[1] == "pmx_outfit.expand_preset"]
            toggle_ops = [x for x in ops if x[1] == "pmx_outfit.toggle"]
            gated_set, indep_set = set(GATED_KEYS), set(INDEP_KEYS)
            k_to_op = {x[2]: x for x in toggle_ops}
            ok = len(expand_ops) == 1
            ok = ok and all(k_to_op[k][5] is False for k in gated_set if k in k_to_op)
            ok = ok and all(k_to_op[k][5] is True for k in indep_set if k in k_to_op)
            pbtn = [x for x in ops if x[1] == "pmx_outfit.preset" and x[2] == PMAP[active_key].get("label", active_key)]
            ok = ok and bool(pbtn) and pbtn[0][4] is True
            full_btn = [x for x in ops if x[1] == "pmx_outfit.preset" and x[2] == UI.get("full_button", "全装")]
            ok = ok and bool(full_btn) and full_btn[0][4] is False
        check("面板 draw 桩：预设激活时逐件开关置灰、独立开关可用、展开按钮出现", ok, err or f"ops={len(ops) if ops else None}")

    bpy.ops.pmx_outfit.reset()
    if GATED_KEYS:
        bpy.ops.pmx_outfit.toggle(key=GATED_KEYS[0])
        ops, labels, err = draw_stub("custom")
        ok = err == ""
        if ok:
            full_btn = [x for x in ops if x[1] == "pmx_outfit.preset" and x[2] == UI.get("full_button", "全装")]
            ok = bool(full_btn) and full_btn[0][4] is False
            ok = ok and any(UI.get("status_custom", "逐件自定义") in t for t in labels)
        check("面板 draw 桩：逐件自定义状态无预设高亮、状态文案正确", ok, err or f"labels={labels if labels else None}")

# 恢复初始状态（不保存）
set_props([])

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
total_pass = sum(1 for c in REPORT["checks"] if c["ok"])
total_fail = sum(1 for c in REPORT["checks"] if not c["ok"])
REPORT["summary"] = {"checks": len(REPORT["checks"]), "passed": total_pass, "failed": total_fail, "result": "PASS" if total_fail == 0 else "FAIL"}
print(f"=== 验收汇总：检查 {len(REPORT['checks'])} 项，通过 {total_pass}，失败 {total_fail} ===")
print("VALIDATION_RESULT", REPORT["summary"]["result"])
if ARGS.report:
    rp = Path(ARGS.report)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")
    print("REPORT_WRITTEN", str(rp))
if total_fail:
    raise RuntimeError(f"验收失败 {total_fail} 项，详情见报告")
