# -*- coding: utf-8 -*-
"""
make_launcher.py — 生成可随文件夹整体迁移的 Windows .cmd 启动器（纯标准库）

特点：
  · 用 %~dp0 定位同目录的 .blend 与面板脚本：整个文件夹移动/改名/带空格或中文路径后仍可用。
  · Blender 路径查找顺序：环境变量 OUTFIT_BLENDER → --blender-default 默认安装路径 → PATH 中的 blender.exe。
  · 避免在 if (...) 代码块里展开含特殊字符的路径；错误提示一律 ASCII，非 ASCII 文件名通过编码参数写入。
  · 可运行前设置 OUTFIT_BLENDER 指向任意 Blender 4.2 LTS 的 blender.exe。

用法：
  python make_launcher.py --out "C:/.../启动换装.cmd" --blend-name "模型换装.blend" \
      --panel-name "pmx_outfit_panel.py" [--encoding gbk] [--wildcard-blend]
"""
import argparse
from pathlib import Path

DEFAULT_BLENDER_WIN = r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe"


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--blend-name", default="", help="与 .cmd 同目录的 .blend 文件名（wildcard 模式下可省略）")
    p.add_argument("--panel-name", default="pmx_outfit_panel.py")
    p.add_argument("--blender-default", default=DEFAULT_BLENDER_WIN)
    p.add_argument("--encoding", default="gbk", help="cmd 文本编码：中文 Windows 用 gbk；纯 ASCII 文件名可用 ascii/utf-8")
    p.add_argument("--wildcard-blend", action="store_true", help="不写死 .blend 名：取同目录第一个 *.blend（适合每个交付目录只放一个 .blend）")
    p.add_argument("--addon-mode", action="store_true", help="面板已作为常驻插件安装：启动器只打开 .blend，不传 --python，也不要求同目录有面板脚本")
    return p.parse_args()


def build_cmd(blend_name, panel_name, blender_default, wildcard, addon_mode=False):
    lines = [
        "@echo off",
        "setlocal EnableExtensions",
        'set "HERE=%~dp0"',
        'set "BLENDER=%OUTFIT_BLENDER%"',
    ]
    if blender_default:
        lines.append(f'if not defined BLENDER if exist "{blender_default}" set "BLENDER={blender_default}"')
    lines += [
        'if not defined BLENDER for /f "delims=" %%I in (\'where blender.exe 2^>nul\') do if not defined BLENDER set "BLENDER=%%I"',
        "if not defined BLENDER goto :err_blender",
    ]
    if wildcard:
        lines += [
            'set "BLEND="',
            'for %%F in ("%HERE%*.blend") do if not defined BLEND set "BLEND=%%~fF"',
            "if not defined BLEND goto :err_blend",
        ]
    else:
        if not blend_name:
            raise SystemExit("非 wildcard 模式必须提供 --blend-name")
        lines.append(f'if not exist "%HERE%{blend_name}" goto :err_blend')
    if not addon_mode:
        lines.append(f'if not exist "%HERE%{panel_name}" goto :err_panel')
    target = '"%BLEND%"' if wildcard else f'"%HERE%{blend_name}"'
    if addon_mode:
        lines.append(f'start "" /D "%HERE%" "%BLENDER%" {target}')
    else:
        lines.append(f'start "" /D "%HERE%" "%BLENDER%" {target} --python "%HERE%{panel_name}"')
    lines += [
        "exit /b 0",
        ":err_blender",
        "echo [ERROR] Blender 4.2 LTS was not found. Set OUTFIT_BLENDER to blender.exe or install it to the default path.",
        "pause",
        "exit /b 1",
        ":err_blend",
        "echo [ERROR] Outfit .blend file was not found next to this launcher.",
        "pause",
        "exit /b 1",
    ]
    if not addon_mode:
        lines += [
            ":err_panel",
            f"echo [ERROR] {panel_name} was not found next to this launcher.",
            "pause",
            "exit /b 1",
        ]
    lines.append("")
    return "\r\n".join(lines)


def main():
    args = parse_args()
    text = build_cmd(args.blend_name, args.panel_name, args.blender_default, args.wildcard_blend, args.addon_mode)
    enc = args.encoding.lower()
    try:
        data = text.encode(enc)
    except UnicodeEncodeError as exc:
        raise SystemExit(f"启动器文本无法用编码 {enc} 写入（含非 ASCII 文件名时请用 gbk）：{exc}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print("LAUNCHER_WRITTEN", str(out), "encoding", enc, "bytes", len(data), "mode", "wildcard" if args.wildcard_blend else "exact", "panel", "addon" if args.addon_mode else "script")


if __name__ == "__main__":
    main()
