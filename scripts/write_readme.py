# -*- coding: utf-8 -*-
"""
write_readme.py — 根据 outfit config 生成桌面端《使用说明》txt（UTF-8 with BOM，Windows 记事本可直接打开）

用法：python write_readme.py --config work/outfit_config.json --out "C:/.../模型换装_说明.txt"
"""
import argparse
import json
from pathlib import Path


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--out", required=True)
    return p.parse_args()


def main():
    args = parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    project, ui, docs = cfg.get("project", {}), cfg.get("ui", {}), cfg.get("docs", {})
    presets, toggles, groups = cfg.get("presets", []), cfg.get("toggles", []), cfg.get("groups", [])
    gtitle = {g["id"]: g.get("title", g["id"]) for g in groups}
    blend_name = project.get("output_basename", "outfit") + ".blend"
    panel_name = project.get("panel_script_name", "pmx_outfit_panel.py")
    launcher = project.get("launcher_name", "启动换装.cmd")
    readme_name = project.get("readme_name", project.get("output_basename", "outfit") + "_说明.txt")
    preview = project.get("preview_name", project.get("output_basename", "outfit") + "_界面预览.png")

    L = []
    L.append(f"{project.get('title', project.get('panel_title', '换装'))}（Blender 4.2 LTS）使用说明")
    L.append("=" * 62)
    L.append("")
    L.append("一、交付文件（均与启动器放在同一目录）")
    L.append(f"  1. {blend_name}    模型本体 + Toggle 驱动器 + 打包贴图 + 摄影棚")
    L.append(f"  2. {launcher}         一键启动器（推荐；不改动 Blender 配置；整个文件夹可任意移动/改名）")
    L.append(f"  3. {panel_name}          通用侧栏面板脚本（启动器自动加载，也已内嵌进 .blend 文本块）")
    L.append(f"  4. {readme_name}        本说明")
    L.append(f"  5. {preview}       可选：真实界面截图（由制作者另附）")
    L.append("")
    L.append("二、怎么打开")
    L.append(f"  【推荐】双击“{launcher}”")
    L.append("     → 自动用 Blender 4.2 LTS 打开同目录的 .blend 并临时加载面板脚本（不安装插件、不改配置）")
    L.append(f"     → 在 3D 视图按 N 打开右侧栏 → 点击竖排页签“{project.get('panel_category', '换装')}”")
    L.append("     → 即可看到全部 Toggle 按钮。")
    L.append("     · 若 Blender 不在默认目录：设置环境变量 OUTFIT_BLENDER=C:\\path\\to\\blender.exe，或安装到默认路径。")
    L.append("")
    L.append("  【直接双击 .blend 时】")
    L.append(f"     方式 A（无需脚本）：默认已选中“{project.get('control_object')}”，")
    L.append("       到 属性编辑器（橙色方块）> 物体属性 > 自定义属性 直接勾选各布尔开关，效果与面板一致。")
    L.append(f"     方式 B（启用面板）：切到 Scripting 工作区 → 文本编辑器选择“{panel_name}” → 点 ▶ 运行 →")
    L.append(f"       回 Layout，按 N → 点击“{project.get('panel_category', '换装')}”页签（每次重启 Blender 后需再点一次运行）。")
    L.append("")
    L.append("三、换装项一览")
    if presets:
        L.append("  整体形态（互斥）")
        L.append(f"    · {ui.get('full_button', '全装')}：恢复初始形态（清空预设与被门控的逐件开关，保留独立材质开关）")
        for p in presets:
            L.append(f"    · {p['key']}：{p.get('description', '')}")
            if p.get("expand"):
                L.append(f"        转为逐件后等价于：{' + '.join(p['expand'])}")
    L.append("  逐件 / 独立开关")
    idx = 0
    for g in groups:
        items = [t for t in toggles if t.get("group") == g["id"]]
        if not items:
            continue
        L.append(f"    [{gtitle.get(g['id'], g['id'])}]")
        for t in items:
            idx += 1
            gate = "（独立材质，可叠加）" if not t.get("gated_by_presets", True) else ""
            mark = "（构建补建材质表情）" if t.get("derived") and "补建" not in t.get("description", "") else ""
            L.append(f"    {idx:02d} {t['key']}：{t.get('description', '')}{gate}{mark}")
    L.append("")
    L.append("四、交互与逻辑")
    L.append("  · 所有 Toggle 与材质表情同名、一一对应，最终只驱动 .placeholder 同名形态键，不改网格/权重；")
    L.append("    标注“构建补建材质表情”的项因原 PMX 未提供对应原生表情，由构建脚本写入等价材质表情实现，视觉效果等同原生。")
    L.append("  · 预设激活时，被门控的逐件开关自动锁定并置灰；点“转为逐件调整”展开为等价逐件组合后可继续微调。")
    L.append("  · 互斥组（高 → 低优先级）：")
    groups_x = cfg.get("exclusive_groups", [])
    if groups_x:
        for g in groups_x:
            L.append("      " + "  >  ".join(g))
    else:
        L.append("      （无）")
    L.append("    面板中点击开启任一方会自动关闭同组其他项；若直接改属性同时开启，驱动器保证只有最高优先级生效、不会重复扣减。")
    L.append("  · 预设与逐件开关叠加时，驱动器会把被门控的逐件滑块强制归零，避免材质 alpha 重复扣减。")
    L.append("  · 材质多为 Alpha 镂空，请保持“材质预览（Material Preview）”或渲染视图；视口默认已设为材质预览 + 相机视角 + 关闭叠加层。")
    L.append("  · 物理刚体/关节辅助集合与骨架叠加默认隐藏（数据仍保留，可在大纲视图重新打开）。")
    L.append("")
    L.append("五、常见问题")
    L.append(f"  Q：按 N 后没看到“{project.get('panel_category', '换装')}”页签？")
    L.append(f"  A：说明当前 Blender 没有加载面板脚本。请用“{launcher}”打开，或按“方式 B”运行内嵌脚本。")
    L.append("  Q：移动文件夹后启动器还能用吗？")
    L.append("  A：能。启动器用 %~dp0 定位同目录的 .blend 与面板脚本，Blender 路径可用环境变量 OUTFIT_BLENDER 覆盖。")
    L.append("  Q：贴图会丢吗？")
    L.append("  A：所有贴图已打包进 .blend，单独复制 .blend 也能显示。")
    L.append("  Q：还能做 MMD 动作/物理吗？")
    L.append("  A：可以。骨架、骨骼、刚体/关节仍在文件内，只是默认隐藏了辅助显示；做动作时在骨架/集合上重新显示即可。")
    extra = docs.get("extra_notes") or []
    if extra:
        L.append("")
        L.append("六、补充说明")
        for x in extra:
            L.append(f"  · {x}")
    credits = docs.get("credits") or []
    if credits:
        L.append("")
        L.append("七、署名与使用规约（发布作品请保留）")
        for c in credits:
            L.append(f"  {c}")
    L.append("")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"\xef\xbb\xbf" + "\r\n".join(L).encode("utf-8"))
    print("README_WRITTEN", str(out), "bytes", out.stat().st_size)


if __name__ == "__main__":
    main()
