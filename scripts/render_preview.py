# -*- coding: utf-8 -*-
"""
render_preview.py — 按 config.preview_states 批量渲染状态图（可选阶段）

用法：
  blender.exe -b final.blend --python-exit-code 1 --python render_preview.py -- \
      --config work/outfit_config.json --out-dir work/previews

配置示例（outfit_config.json 内）：
  "preview_states": [
    {"name": "全装", "file": "state_full.png", "on": []},
    {"name": "预设A", "file": "state_preset_1.png", "on": ["<原生材质表情名 A>"]},
    {"name": "自定义", "file": "state_custom.png", "on": ["<逐件开关 key 1>", "<逐件开关 key 2>"]}
  ]
依赖 final.blend 内的摄影棚（相机、灯光、世界、地面）；未配置摄影棚时请在 .blend 中自备。
"""
import argparse
import json
import sys
from pathlib import Path

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--states", default="", help="逗号分隔的 state name/file 过滤；留空=全部")
    return p.parse_args(argv)


def main():
    args = parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    scene = bpy.context.scene
    ctrl_name = scene.get("pmx_outfit_control")
    ctrl = bpy.data.objects.get(ctrl_name) if ctrl_name else None
    if ctrl is None:
        raise RuntimeError("未找到控制空物体")
    keys = [p["key"] for p in cfg.get("presets", [])] + [t["key"] for t in cfg.get("toggles", [])]
    states = cfg.get("preview_states") or [{"name": "full", "file": "state_full.png", "on": []}]
    if args.states:
        wanted = {s.strip() for s in args.states.split(",") if s.strip()}
        states = [s for s in states if s.get("name") in wanted or s.get("file") in wanted]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if scene.camera is None:
        raise RuntimeError("场景没有相机；请启用 studio 配置或手动布置摄影棚")
    for st in states:
        on = set(st.get("on", []))
        for k in keys:
            ctrl[k] = (k in on)
        ctrl.update_tag(refresh={"OBJECT"})
        bpy.context.view_layer.update()
        scene.render.filepath = str((out_dir / st.get("file", "state.png")).resolve())
        bpy.ops.render.render(write_still=True)
        print("PREVIEW_RENDERED", st.get("name"), scene.render.filepath)


if __name__ == "__main__":
    main()
