# -*- coding: utf-8 -*-
"""
generate_config.py — 从 inventory.json 自动起草 outfit config（初稿）。

用法：
  python generate_config.py --inventory work/inventory.json --out work/outfit_config.draft.json \
      [--project-id my_model] [--panel-title "换装 Toggle"] [--panel-category "换装"] \
      [--control-name "换装控制"] [--output-basename "my_model_outfit"] [--readme readme.txt]

自动推断（均为启发式，生成后请人工复核 draft_notes）：
  1. 名称含“一键 / 预设 / 全套 / preset”的材质表情 → 预设（presets）；其余为逐件开关。
  2. 仅修改透明类通道且 alpha 偏移不是 ±1 的开关 → 独立材质开关（gated_by_presets=false，material 组）。
  3. 某开关的 alpha 效果被预设完全覆盖 → 自动列入该预设的 expand 列表。
  4. 两个开关作用于同一材质且效果集合有包含关系 → 自动归入同一 exclusive_groups 并按效果数降序排优先级。
  5. 可选：从 readme 中解析 “N. 名称 ： 描述” 形式的行作为开关说明。
"""
import argparse
import json
import re
from pathlib import Path

PRESET_RE = re.compile(r"(一键|预设|全套|preset)", re.IGNORECASE)
README_LINE_RE = re.compile(r"^\s*\d+\s*[\.、．]\s*(.+?)\s*[:：]\s*(.+?)\s*$")


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--inventory", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--project-id", default="")
    p.add_argument("--project-title", default="")
    p.add_argument("--panel-title", default="")
    p.add_argument("--panel-category", default="换装")
    p.add_argument("--control-name", default="换装控制")
    p.add_argument("--output-basename", default="")
    p.add_argument("--readme", default="")
    return p.parse_args()


def parse_readme_descriptions(path):
    desc = {}
    if not path:
        return desc
    p = Path(path)
    if not p.exists():
        return desc
    for line in p.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
        m = README_LINE_RE.match(line)
        if not m:
            continue
        name, text = m.group(1).strip(), m.group(2).strip()
        if name and text and len(name) <= 40:
            desc[name] = text
    return desc


def effect_size(m):
    return sum(1 for v in m["alpha_effect"].values() if abs(v) > 1e-9)


def covered_by(toggle, preset):
    """toggle 的 alpha 效果是否被 preset 完全覆盖（同材质、同号、|toggle| <= |preset|）。"""
    te = toggle["alpha_effect"]
    pe = preset["alpha_effect"]
    if not te:
        return False
    for mat, v in te.items():
        if abs(v) < 1e-9:
            continue
        w = pe.get(mat, 0.0)
        if abs(w) < 1e-9:
            return False
        if (v > 0) != (w > 0):
            return False
        if abs(v) > abs(w) + 1e-5:
            return False
    return True


def is_independent_candidate(m):
    if not m.get("only_alpha"):
        return False
    vals = [abs(v) for v in m["alpha_effect"].values() if abs(v) > 1e-9]
    if not vals:
        return False
    # 有 fractional alpha 偏移（不是整 1 的隐藏/显示）才视为材质叠加开关
    return any(abs(v - 1.0) > 0.05 for v in vals)


def studio_defaults():
    return {
        "enabled": True,
        "camera": {"location": [0.57, -3.55, 0.86], "target": [0.0, 0.0, 0.78], "lens": 66, "resolution": [800, 1200], "samples": 32},
        "world": {"color": [0.14, 0.15, 0.18], "strength": 0.45},
        "ground": {"color": [0.095, 0.105, 0.125], "roughness": 0.72},
        "lights": [
            {"name": "主光", "location": [1.7, -2.6, 2.5], "energy": 240, "size": 2.2, "color": [1.0, 0.97, 0.94], "target": [0, 0, 0.85]},
            {"name": "辅光", "location": [-2.2, -2.4, 1.5], "energy": 100, "size": 2.5, "color": [0.9, 0.95, 1.0], "target": [0, 0, 0.85]},
            {"name": "轮廓光", "location": [0.3, 2.6, 2.2], "energy": 260, "size": 1.8, "color": [0.95, 0.97, 1.0], "target": [0, 0, 0.85]},
        ],
        "view_transform": "Standard",
        "look": "None",
    }


def main():
    args = parse_args()
    inv = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
    morphs = inv["material_morphs"]
    order = {m["name"]: i for i, m in enumerate(morphs)}
    notes = []
    desc_map = parse_readme_descriptions(args.readme)
    if desc_map:
        notes.append(f"从 readme 解析到 {len(desc_map)} 条描述。")

    presets_raw, toggles_raw, independent_raw = [], [], []
    for m in morphs:
        if PRESET_RE.search(m["name"]):
            presets_raw.append(m)
        elif is_independent_candidate(m):
            independent_raw.append(m)
        else:
            toggles_raw.append(m)

    if not presets_raw:
        notes.append("未识别到名称含“一键/预设/全套/preset”的材质表情：presets 为空，全部作为逐件开关；如需预设请手动添加。")
    if not independent_raw:
        notes.append("未识别到仅改半透明通道的材质开关（或不存在此类表情）：material 组可能为空，可手动将某项标为 gated_by_presets=false。")

    # 独占组（按重叠候选的连通分量 + 效果数量降序；仅限逐件开关）
    gated_names = [m["name"] for m in toggles_raw]
    adj = {n: set() for n in gated_names}
    warnings = []
    for ov in inv.get("overlap_candidates", []):
        a, b = ov["a"], ov["b"]
        if a not in adj or b not in adj:
            continue  # 涉及预设或独立材质开关，不自动编组
        adj[a].add(b)
        adj[b].add(a)
        if ov["relation"] in ("cross", "equal"):
            warnings.append(f"重叠关系 {a} ↔ {b} 为 {ov['relation']}，无法确定优先级，已按效果数量/文件顺序排序，请复核。")
    seen, exclusive_groups = set(), []
    for name in gated_names:
        if name in seen or not adj[name]:
            continue
        comp, stack = [], [name]
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.append(cur)
            stack.extend(adj[cur] - set(comp))
        seen.update(comp)
        comp.sort(key=lambda n: (-effect_size(next(m for m in morphs if m["name"] == n)), order[n]))
        exclusive_groups.append(comp)
        if len(comp) > 2:
            notes.append(f"独占组 {comp} 含 3 个及以上成员，已按效果数量降序，请复核优先级。")
    higher_auto = {}
    for comp in exclusive_groups:
        for i, n in enumerate(comp):
            higher_auto[n] = comp[:i]

    # 预设：expand 仅保留“被预设覆盖且没有被同组更高优先级覆盖项包含”的逐件开关（最小等价集合）
    presets = []
    for m in presets_raw:
        key = m["name"]
        label = key[2:] if key.startswith("一键") and len(key) > 2 else key
        covered = [t["name"] for t in toggles_raw if covered_by(t, m)]
        expand = [n for n in covered if not any(h in covered for h in higher_auto.get(n, []))]
        presets.append({
            "key": key,
            "label": label,
            "icon": "MOD_CLOTH",
            "expand": expand,
            "description": desc_map.get(key, f"一键切换为「{label}」形态（对应原生材质表情「{key}」）。"),
        })
    preset_keys = [p["key"] for p in presets]

    # 开关
    toggles = []
    for m in toggles_raw:
        toggles.append({
            "key": m["name"],
            "label": m["name"],
            "group": "main",
            "icon": "NONE",
            "gated_by_presets": True,
            "description": desc_map.get(m["name"], f"切换「{m['name']}」对应的原生材质表情。"),
        })
    for m in independent_raw:
        toggles.append({
            "key": m["name"],
            "label": m["name"],
            "group": "material",
            "icon": "NONE",
            "gated_by_presets": False,
            "description": desc_map.get(m["name"], f"独立材质开关「{m['name']}」，可与任意形态叠加。"),
        })

    groups = [
        {"id": "main", "title": "逐件开关" + ("" if toggles_raw else "（空）"), "icon": "MOD_CLOTH", "columns": 2, "lock_in_preset": True},
    ]
    if independent_raw:
        groups.append({"id": "material", "title": "材质（独立叠加）", "icon": "MATERIAL", "columns": 1, "lock_in_preset": False})

    # 预设优先级：默认后列出的优先级更高（与原生 MMD 一键表情的常见叠加顺序一致：更“彻底”的在后）
    preset_priority = list(reversed(preset_keys))

    panel_title = args.panel_title or (args.project_title + " · 换装" if args.project_title else "换装 Toggle")
    output_basename = args.output_basename or (args.project_id + "_outfit" if args.project_id else "outfit_toggle_package")
    project_id = args.project_id or Path(inv["source_pmx"]).stem.replace(" ", "_")

    config = {
        "schema_version": 1,
        "project": {
            "id": project_id,
            "title": args.project_title or project_id,
            "panel_title": panel_title,
            "panel_category": args.panel_category,
            "control_object": args.control_name,
            "output_basename": output_basename,
            "panel_script_name": "pmx_outfit_panel.py",
            "launcher_name": "启动换装.cmd",
            "readme_name": output_basename + "_说明.txt",
            "preview_name": output_basename + "_界面预览.png",
        },
        "ui": {
            "full_button": "全装",
            "full_icon": "LOOP_BACK",
            "status_full": "原装全装",
            "status_custom": "逐件自定义",
            "status_preset_suffix": "（一键预设）",
            "independent_prefix": " ＋ ",
            "preset_section_title": "整体形态",
            "preset_section_icon": "OUTLINER_OB_GROUP_INSTANCE",
            "preset_row_scale": 1.25,
            "locked_box": "预设模式：逐件开关已锁定",
            "locked_icon": "LOCKED",
            "expand_label": "转为逐件调整",
            "expand_icon": "MODIFIER",
            "reset_label": "全部恢复默认",
            "reset_icon": "FILE_REFRESH",
            "status_icon": "INFO",
            "tip_icon": "INFO",
            "locked_tip_icon": "DOT",
            "tips": ["提示：互斥项自动互斥；按 N 可收起侧栏。"],
            "locked_tip": "逐件微调请先点“转为逐件调整”。",
            "row_scale": 1.06,
        },
        "groups": groups,
        "presets": presets,
        "preset_priority": preset_priority,
        "toggles": toggles,
        "exclusive_groups": exclusive_groups,
        "ignore_morphs": [],
        "studio": studio_defaults(),
        "preview_states": [
            {"name": "全装", "file": "state_full.png", "on": []},
            *[
                {"name": p["label"], "file": f"state_preset_{i + 1}.png", "on": [p["key"]]}
                for i, p in enumerate(presets)
            ],
        ],
        "docs": {
            "credits": [],
            "extra_notes": [],
        },
        "draft_notes": [
            f"共 {len(morphs)} 个材质表情：预设 {len(presets)}，逐件开关 {len(toggles_raw)}，独立材质开关 {len(independent_raw)}。",
            "预设优先级（高→低）：" + (" → ".join(preset_priority) if preset_priority else "(无)") + "；如不符合预期请调整 preset_priority。",
            "独占组（高→低）：" + ("；".join(" > ".join(g) for g in exclusive_groups) if exclusive_groups else "(无)") + "。",
            "自动分组仅使用 main / material；可按语义拆分为 clothing / accessory 等分组，并自定义 label 与描述。",
            *warnings,
            *notes,
            "生成定稿前请逐项核对：presets、expand、exclusive_groups、gated_by_presets、ui 文案、docs.credits。",
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DRAFT_CONFIG_WRITTEN", out)
    print("DRAFT_SUMMARY", json.dumps({
        "presets": [p["key"] for p in presets],
        "preset_priority": preset_priority,
        "toggles": len(toggles),
        "exclusive_groups": exclusive_groups,
        "notes": config["draft_notes"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
