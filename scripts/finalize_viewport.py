# -*- coding: utf-8 -*-
"""
finalize_viewport.py — 整理 .blend 的打开体验（通用，不含模型硬编码）

做四件事：
  1. 隐藏物理辅助集合（全部由 RIGID_BODY / JOINT 组成的集合）与骨架叠加；保留数据与修改器。
  2. 让控制空物体成为活动/选中对象（直接双击 .blend 时便于查看“自定义属性”）。
  3. 把 Layout 工作区的 3D 视图设为：材质预览 + 场景灯光/世界 + 关闭叠加层 + 相机视角（若有相机）。
  4. 另存到 --out-blend（默认覆盖当前文件）。

用法：
  blender.exe -b built.blend --python-exit-code 1 --python finalize_viewport.py -- --out-blend built.blend
"""
import argparse
import sys

import bpy

MMD_PHYSICS_TYPES = {"RIGID_BODY", "JOINT"}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out-blend", default="")
    p.add_argument("--no-camera-view", action="store_true", help="不切到相机视角（当没有摄影棚/相机时自动退回透视）")
    return p.parse_args(argv)


def main():
    args = parse_args()
    scene = bpy.context.scene

    # 1) 物理辅助集合
    hidden_cols = []
    for col in bpy.data.collections:
        objs = list(col.objects)
        if objs and all(getattr(o, "mmd_type", "NONE") in MMD_PHYSICS_TYPES for o in objs):
            col.hide_viewport = True
            col.hide_render = True
            hidden_cols.append(col.name)

    # 2) 隐藏骨架（Armature 修改器仍求值）
    hidden_arms = []
    for arm in [o for o in bpy.data.objects if o.type == "ARMATURE"]:
        try:
            arm.hide_set(True)
        except Exception:
            pass
        arm.hide_viewport = True
        arm.show_in_front = False
        hidden_arms.append(arm.name)

    # 3) Layout 视图
    configured = []
    screens = [s for s in bpy.data.screens if s.name == "Layout"] or list(bpy.data.screens)
    for screen in screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            sp = area.spaces.active
            try:
                sp.shading.type = "MATERIAL"
                sp.shading.use_scene_lights = True
                sp.shading.use_scene_world = True
            except Exception:
                pass
            try:
                sp.overlay.show_overlays = False
            except Exception:
                pass
            sp.show_region_ui = False
            if sp.region_3d is not None:
                if scene.camera is not None and not args.no_camera_view:
                    sp.region_3d.view_perspective = "CAMERA"
                    sp.region_3d.view_camera_zoom = 0.0
                    sp.region_3d.view_camera_offset = (0.0, 0.0)
                else:
                    sp.region_3d.view_perspective = "PERSP"
            configured.append(screen.name)

    # 4) 控制物体设为活动对象
    ctrl_name = scene.get("pmx_outfit_control")
    ctrl = bpy.data.objects.get(ctrl_name) if ctrl_name else None
    for ob in bpy.data.objects:
        try:
            ob.select_set(False)
        except Exception:
            pass
    if ctrl is not None:
        bpy.context.view_layer.objects.active = ctrl
        ctrl.select_set(True)

    panel_text = scene.get("pmx_outfit_panel_script", "pmx_outfit_panel.py")
    for t in bpy.data.texts:
        if t.name == panel_text or t.name.endswith("_panel.py"):
            t.use_module = False

    out = args.out_blend or bpy.data.filepath
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    print("FINALIZE_OK", {"out": out, "hidden_physics_collections": hidden_cols, "hidden_armatures": hidden_arms, "screens": sorted(set(configured)), "active": ctrl.name if ctrl else None})


if __name__ == "__main__":
    main()
