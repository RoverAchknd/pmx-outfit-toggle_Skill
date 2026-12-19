# -*- coding: utf-8 -*-
"""
import_pmx.py — Blender 4.2 LTS (mmd_tools) 通用 PMX 导入与结构盘点

用法（由 run_pipeline.py 调用，也可单独执行）：
  blender.exe -b --factory-startup --python-exit-code 1 --python import_pmx.py -- \
      --pmx "C:\\path\\model.pmx" --out-dir "C:\\work" [--scale 0.08]

输出：
  <out-dir>/base_import.blend
  <out-dir>/inventory.json

设计原则：不写死任何角色名、表情名或材质名；所有后续语义都交给 config JSON。
"""
import argparse
import json
import sys
import time
from pathlib import Path

import addon_utils
import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--pmx", required=True, help="PMX/PMD 文件路径")
    p.add_argument("--out-dir", required=True, help="输出目录（build 阶段默认读取 base_import.blend）")
    p.add_argument("--scale", type=float, default=0.08, help="mmd_tools 导入缩放（默认 0.08，与 MMD 1 单位≈0.8m 习惯一致）")
    p.add_argument("--clean-model", action="store_true", default=True)
    p.add_argument("--no-clean-model", dest="clean_model", action="store_false")
    p.add_argument("--remove-doubles", action="store_true", default=False)
    return p.parse_args(argv)


def enable_mmd_tools():
    """read_factory_settings 会卸载扩展，必须显式重新启用。返回实际启用的模块名。"""
    candidates = ["bl_ext.blender_org.mmd_tools", "mmd_tools", "blender_mmd_tools"]
    try:
        candidates += [m.__name__ for m in addon_utils.modules() if "mmd_tools" in m.__name__.lower()]
    except Exception:
        pass
    seen = set()
    for name in candidates:
        if not name or name in seen:
            continue
        seen.add(name)
        try:
            mod = addon_utils.enable(name, default_set=True, persistent=True)
        except Exception:
            mod = None
        if "import_model" in dir(bpy.ops.mmd_tools):
            return name
    raise RuntimeError(
        "未找到可用的 mmd_tools 插件（需要 Blender 4.2 扩展 bl_ext.blender_org.mmd_tools 或 addons/mmd_tools）。"
        " 请先在 Blender 偏好设置 → 获取扩展 中安装并启用 MMD Tools 4.x。"
    )


def approx(a, b, eps=1e-5):
    return abs(float(a) - float(b)) <= eps


def describe_overlap(morpha, morphb):
    """比较两个材质表情对材质 alpha 的偏移集合，判断隐藏/显示重叠与包含关系。"""
    ea, eb = morpha["alpha_effect"], morphb["alpha_effect"]
    keys = set(ea) | set(eb)
    hide = [k for k in keys if ea.get(k, 0.0) < -1e-6 and eb.get(k, 0.0) < -1e-6]
    show = [k for k in keys if ea.get(k, 0.0) > 1e-6 and eb.get(k, 0.0) > 1e-6]
    if not hide and not show:
        return None

    def subset(x, y):
        """x 的效果集合是否为 y 的子集（按材质：同号且 |x| <= |y|）。"""
        for k, v in x.items():
            if abs(v) < 1e-6:
                continue
            w = y.get(k, 0.0)
            if abs(w) < 1e-6:
                return False
            if (v > 0) != (w > 0):
                return False
            if abs(v) > abs(w) + 1e-5:
                return False
        return True

    a_sub_b = subset(ea, eb)
    b_sub_a = subset(eb, ea)
    if a_sub_b and b_sub_a:
        relation = "equal"
        higher = ""
    elif a_sub_b:
        relation = "b_superset"
        higher = morphb["name"]
    elif b_sub_a:
        relation = "a_superset"
        higher = morpha["name"]
    else:
        relation = "cross"
        higher = ""
    return {
        "a": morpha["name"],
        "b": morphb["name"],
        "shared_hide_materials": hide,
        "shared_show_materials": show,
        "relation": relation,
        "suggested_higher_priority": higher,
    }


def main():
    args = parse_args()
    pmx = Path(args.pmx).resolve()
    if not pmx.exists():
        raise FileNotFoundError(pmx)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "logs").mkdir(exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mmd_module = enable_mmd_tools()
    t0 = time.time()
    res = bpy.ops.mmd_tools.import_model(
        filepath=str(pmx),
        scale=args.scale,
        clean_model=args.clean_model,
        remove_doubles=args.remove_doubles,
        log_level="INFO",
        save_log=False,
    )
    if res != {"FINISHED"}:
        raise RuntimeError(f"mmd_tools.import_model 返回 {res}")
    elapsed = time.time() - t0

    roots = [o for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == "ROOT"]
    if len(roots) != 1:
        raise RuntimeError(f"期望 1 个 MMD 根对象，实际 {len(roots)} 个")
    root = roots[0]
    mr = root.mmd_root
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and len(o.data.vertices) > 0 and getattr(o, "mmd_type", "NONE") != "RIGID_BODY"]
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]

    # 材质基础 alpha 与槽位
    base_alpha = {}
    material_order = []
    slot_material = []
    for ob in meshes:
        for slot in ob.material_slots:
            mat = slot.material
            if mat is None or mat.name.startswith("mmd_tools_rigid"):
                continue
            if mat.name not in base_alpha:
                base_alpha[mat.name] = float(mat.mmd_material.alpha)
                material_order.append(mat.name)
        # 主网格的材质槽顺序（按多边形数降序的第一个网格）
    primary_mesh = max(meshes, key=lambda o: len(o.data.polygons)) if meshes else None
    if primary_mesh is not None:
        slot_material = [s.material.name if s.material else "" for s in primary_mesh.material_slots]

    # 材质表情
    material_morphs = []
    for mm in mr.material_morphs:
        entries = []
        alpha_effect = {}
        only_alpha = True
        for d in mm.data:
            mat_name = d.material
            if not mat_name and getattr(d, "material_data", None) is not None:
                mat_name = d.material_data.name
            diff_a = float(d.diffuse_color[3])
            edge_a = float(d.edge_color[3])
            offset_type = str(getattr(d, "offset_type", "ADD"))
            # 只改 alpha / 描边透明度 / 描边粗细（edge_weight）时仍视为“仅透明类偏移”，
            # 用于识别“半透明材质”类独立开关；任何 RGB / 高光 / 贴图系数改动都不算。
            rgb_like = (
                list(d.diffuse_color[:3]) + list(d.edge_color[:3]) + list(d.ambient_color[:3]) + list(d.specular_color[:3])
                + list(d.texture_factor) + list(d.sphere_texture_factor) + list(d.toon_texture_factor)
                + [float(d.shininess)]
            )
            if offset_type == "MULT":
                # 乘算基线是 1.0（不变）；alpha 偏移 0.0 相当于隐藏（等效 -1），1.0 等于不变
                entry_only_alpha = all(abs(v - 1.0) < 1e-6 for v in rgb_like)
                eff_a = -(1.0 - diff_a)
            else:
                entry_only_alpha = all(abs(v) < 1e-6 for v in rgb_like)
                eff_a = diff_a
            only_alpha = only_alpha and entry_only_alpha
            if abs(eff_a) > 1e-9:
                alpha_effect[mat_name] = alpha_effect.get(mat_name, 0.0) + eff_a
            entries.append({
                "material": mat_name,
                "offset_type": offset_type,
                "alpha_offset": diff_a,
                "alpha_effect": eff_a,
                "edge_alpha_offset": edge_a,
                "only_alpha": entry_only_alpha,
            })
        material_morphs.append({
            "name": mm.name,
            "name_e": getattr(mm, "name_e", ""),
            "category": getattr(mm, "category", "OTHER"),
            "offset_types": sorted({str(getattr(d, "offset_type", "ADD")) for d in mm.data}),
            "entries": entries,
            "alpha_effect": alpha_effect,
            "only_alpha": only_alpha,
        })

    # 显示框（哪些显示框包含材质表情）
    frames_with_material_morphs = []
    for frame in mr.display_item_frames:
        names = []
        for item in frame.data:
            if getattr(item, "type", "") == "MORPH" and getattr(item, "morph_type", "") == "material_morphs":
                names.append(item.name)
        names = [n for n in names if n]
        if names:
            frames_with_material_morphs.append({"name": frame.name, "material_morphs": names})

    # 重叠候选（提示互斥关系，不自动下结论）
    overlaps = []
    for i in range(len(material_morphs)):
        for j in range(i + 1, len(material_morphs)):
            info = describe_overlap(material_morphs[i], material_morphs[j])
            if info:
                overlaps.append(info)

    images = []
    for im in bpy.data.images:
        if im.source not in {"FILE", "SEQUENCE", "MOVIE"}:
            continue
        abspath = bpy.path.abspath(im.filepath)
        images.append({
            "name": im.name,
            "filepath": im.filepath,
            "abspath": abspath,
            "exists": Path(abspath).exists(),
            "packed": im.packed_file is not None,
            "size": list(im.size),
        })

    inventory = {
        "schema_version": 1,
        "source_pmx": str(pmx),
        "source_dir": str(pmx.parent),
        "blender_version": bpy.app.version_string,
        "mmd_tools_module": mmd_module,
        "import": {"scale": args.scale, "elapsed_sec": round(elapsed, 2)},
        "root": {
            "name": root.name,
            "mmd_root_name": mr.name,
            "comment": getattr(mr, "comment_text", ""),
        },
        "stats": {
            "objects": len(bpy.data.objects),
            "meshes": len(meshes),
            "armatures": len(armatures),
            "bones": sum(len(a.data.bones) for a in armatures),
            "vertices": sum(len(o.data.vertices) for o in meshes),
            "polygons": sum(len(o.data.polygons) for o in meshes),
            "materials": len(material_order),
            "images": len(images),
            "vertex_morphs": len(mr.vertex_morphs),
            "material_morphs": len(mr.material_morphs),
            "bone_morphs": len(mr.bone_morphs),
            "uv_morphs": len(mr.uv_morphs),
            "group_morphs": len(mr.group_morphs),
            "rigid_bodies": sum(1 for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == "RIGID_BODY"),
            "joints": sum(1 for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == "JOINT"),
        },
        "primary_mesh": {
            "name": primary_mesh.name if primary_mesh else None,
            "material_slots": slot_material,
        },
        "base_alpha": base_alpha,
        "material_morphs": material_morphs,
        "material_frames": frames_with_material_morphs,
        "overlap_candidates": overlaps,
        "images": images,
        "images_missing": [im["name"] for im in images if not im["exists"]],
    }

    base_blend = out_dir / "base_import.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(base_blend), compress=True)
    inv_path = out_dir / "inventory.json"
    inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")

    print("IMPORT_OK", json.dumps({
        "inventory": str(inv_path),
        "base_blend": str(base_blend),
        "stats": inventory["stats"],
        "morph_names": [m["name"] for m in material_morphs],
        "material_frames": frames_with_material_morphs,
        "images_missing": inventory["images_missing"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
