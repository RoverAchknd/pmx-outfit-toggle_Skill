# -*- coding: utf-8 -*-
"""
run_pipeline.py — PMX 多材质换装 → Blender Toggle 的总编排器（Windows + 标准库 Python 3.8+）

子命令：
  prepare  解压/定位 PMX → Blender 导入 → inventory.json + base_import.blend → 自动起草 config.draft.json
  build    用定稿 config 构建：驱动 .blend → 整理视口 → 复制面板脚本 → 生成启动器/说明 → 自动验收 [→ 可选渲染预览]
  all      prepare + build（需要 config 已存在；适合已定稿后一键重建）
  validate 对已有交付重新跑验收

典型流程：
  python run_pipeline.py prepare --input "X:/模型.zip" --work-dir "work/my_model" --blender "C:/Program Files/Blender Foundation/Blender 4.2/blender.exe"
  # 审查/编辑 work/my_model/outfit_config.draft.json → 另存为 work/my_model/outfit_config.json
  python run_pipeline.py build --work-dir "work/my_model" --out-dir "C:/Users/.../Desktop"

注意：本脚本不包含任何角色/表情硬编码；模型语义全部来自 config JSON。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
PANEL_TEMPLATE = SKILL_DIR / "assets" / "templates" / "pmx_outfit_panel.py"
DEFAULT_BLENDER = r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe"
DEFAULT_BLENDER_LINUX = "/usr/bin/blender"

KEEP_MARKERS = (
    "IMPORT_OK", "DRAFT_CONFIG_WRITTEN", "DRAFT_SUMMARY", "BUILD_OK", "FINALIZE_OK",
    "LAUNCHER_WRITTEN", "README_WRITTEN", "REPORT_WRITTEN", "VALIDATION_RESULT",
    "PREVIEW_RENDERED", "FAIL ", "CONFIG_ERROR", "CONFIG_WARN", "IMAGE_PACK_MISSING", "Traceback",
)


def eprint(*a):
    print(*a, file=sys.stderr)


def locate_blender(explicit=""):
    candidates = [
        explicit,
        os.environ.get("OUTFIT_BLENDER", ""),
        os.environ.get("BLENDER_EXE", ""),
        DEFAULT_BLENDER if os.name == "nt" else "",
        DEFAULT_BLENDER_LINUX if os.name != "nt" else "",
        shutil.which("blender") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return str(Path(c).resolve())
    raise SystemExit(
        "找不到 Blender 4.2 LTS。请用 --blender 指定 blender.exe，或设置环境变量 OUTFIT_BLENDER。已尝试: "
        + " | ".join(x for x in candidates if x)
    )


def check_blender_version(blender):
    cmd = [blender, "-b", "--factory-startup", "--python-expr", "import bpy; print('BLENDER_VERSION', bpy.app.version_string)"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    ver = ""
    for line in (res.stdout or "").splitlines():
        if line.strip().startswith("BLENDER_VERSION"):
            parts = line.strip().split()
            ver = parts[1] if len(parts) > 1 else ""
    if not ver:
        raise SystemExit(f"无法识别 Blender 版本：{blender}\n{res.stderr[-500:]}")
    if not ver.startswith("4.2."):
        raise SystemExit(f"本 Skill 仅验证过 Blender 4.2 LTS，当前为 {ver}（{blender}）。如需尝试其它版本，请直接调用各脚本。")
    return ver


def run_cmd(cmd, log_path, cwd=None, markers=KEEP_MARKERS, timeout=1800, quiet=True):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    with log_path.open("w", encoding="utf-8", errors="replace") as f:
        f.write("CMD: " + " ".join(str(x) for x in cmd) + "\n\n")
        f.flush()
        proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=timeout)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    if not quiet:
        print(text)
    for line in text.splitlines():
        if any(line.strip().startswith(m) for m in markers):
            print("  |", line.strip()[:1600])
    if proc.returncode != 0:
        eprint(f"[失败] 命令退出码 {proc.returncode}，日志：{log_path}")
        eprint("\n".join(text.splitlines()[-50:]))
        raise SystemExit(proc.returncode)
    return text


def run_blender(blender, script, script_args, log_path, blend=None, factory=False, timeout=1800, quiet=True):
    cmd = [blender, "-b"]
    if factory:
        cmd.append("--factory-startup")
    if blend:
        cmd.append(str(blend))
    cmd += ["--python-exit-code", "1", "--python", str(script), "--"] + [str(x) for x in script_args]
    return run_cmd(cmd, log_path, cwd=str(Path(log_path).parent), timeout=timeout, quiet=quiet)


def safe_extract_zip(zip_path, dst):
    """防 Zip Slip 的安全解压。"""
    dst = Path(dst).resolve()
    dst.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            target = (dst / info.filename).resolve()
            if not str(target).startswith(str(dst) + os.sep) and target != dst:
                raise SystemExit(f"压缩包内含越界路径，拒绝解压：{info.filename}")
        zf.extractall(dst)
    return dst


def resolve_input(input_path, work_dir):
    """返回 (pmx_path, readme_path, src_note)。支持 .zip / .pmx / .pmd / 目录。"""
    p = Path(input_path).expanduser().resolve()
    if not p.exists():
        raise SystemExit(f"输入不存在：{p}")
    src_dir = work_dir / "src"
    readme = None
    if p.is_file() and p.suffix.lower() == ".zip":
        if src_dir.exists():
            shutil.rmtree(src_dir)
        safe_extract_zip(p, src_dir)
        search_root = src_dir
    elif p.is_dir():
        search_root = p
    elif p.suffix.lower() in (".pmx", ".pmd"):
        search_root = p.parent
    else:
        raise SystemExit(f"不支持的输入类型：{p}（需要 .zip / .pmx / .pmd / 目录）")
    pmxs = sorted([q for q in search_root.rglob("*") if q.suffix.lower() in (".pmx", ".pmd")], key=lambda q: len(str(q)))
    # 若输入是具体文件，优先使用它
    if p.is_file() and p.suffix.lower() in (".pmx", ".pmd"):
        pmxs = [p]
    if not pmxs:
        raise SystemExit(f"输入中未找到 .pmx / .pmd 文件：{search_root}")
    if len(pmxs) > 1:
        eprint("[提示] 找到多个 PMX/PMD，选用路径最短的一个：", [str(x) for x in pmxs[:5]])
    pmx = pmxs[0]
    for cand in sorted(search_root.rglob("*")):
        if cand.is_file() and cand.suffix.lower() in (".txt", ".md") and "readme" in cand.name.lower():
            readme = cand
            break
    return pmx, readme, str(p)


def find_outfit_config_path(work_dir, config_arg=""):
    if config_arg:
        c = Path(config_arg).expanduser().resolve()
        if not c.exists():
            raise SystemExit(f"config 不存在：{c}")
        return c
    for name in ("outfit_config.json", "pmx_outfit_config.json"):
        c = work_dir / name
        if c.exists():
            return c
    raise SystemExit(f"未找到 {work_dir / 'outfit_config.json'}；请先把 outfit_config.draft.json 审查后另存为 outfit_config.json，或用 --config 指定。")
    

def cmd_prepare(args):
    work_dir = Path(args.work_dir).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    blender = locate_blender(args.blender)
    ver = check_blender_version(blender)
    print(f"[prepare] Blender {ver} @ {blender}")
    pmx, readme, src_note = resolve_input(args.input, work_dir)
    print(f"[prepare] PMX: {pmx}")
    if readme:
        print(f"[prepare] readme: {readme}")
    run_blender(
        blender, SCRIPTS_DIR / "import_pmx.py",
        ["--pmx", str(pmx), "--out-dir", str(work_dir), "--scale", str(args.scale)]
        + (["--remove-doubles"] if args.remove_doubles else []),
        work_dir / "logs" / "01_import.log",
        factory=True, quiet=not args.verbose,
    )
    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        raise SystemExit("导入脚本未生成 inventory.json，请查看日志")
    draft_path = work_dir / "outfit_config.draft.json"
    gen_args = [
        str(SCRIPTS_DIR / "generate_config.py"),
        "--inventory", str(inv_path), "--out", str(draft_path),
        "--panel-category", args.panel_category,
        "--control-name", args.control_name,
    ]
    for flag, val in (("--project-id", args.project_id), ("--project-title", args.project_title), ("--panel-title", args.panel_title), ("--output-basename", args.output_basename)):
        if val:
            gen_args += [flag, val]
    if readme:
        gen_args += ["--readme", str(readme)]
    run_cmd([sys.executable, "-X", "utf8"] + gen_args, work_dir / "logs" / "02_draft_config.log", quiet=not args.verbose)
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    print("[prepare] 完成。下一步：审查并定稿配置：")
    print(f"  草稿: {draft_path}")
    print(f"  定稿: {work_dir / 'outfit_config.json'}  （复制草稿后人工修改 presets/toggles/groups/exclusive_groups/ui/docs）")
    print(f"  统计: {json.dumps(inv['stats'], ensure_ascii=False)}")
    return 0


def cmd_build(args):
    work_dir = Path(args.work_dir).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    blender = locate_blender(args.blender)
    ver = check_blender_version(blender)
    config_path = find_outfit_config_path(work_dir, args.config)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    project = config["project"]
    base_blend = work_dir / "base_import.blend"
    if not base_blend.exists():
        raise SystemExit(f"缺少 {base_blend}，请先运行 prepare。")
    basename = project["output_basename"]
    final_blend = out_dir / (basename + ".blend")
    manifest_path = work_dir / "manifest.json"
    report_path = work_dir / "validation_report.json"
    panel_name = project.get("panel_script_name", "pmx_outfit_panel.py")
    launcher_name = project.get("launcher_name", "启动换装.cmd")
    readme_name = project.get("readme_name", basename + "_说明.txt")

    print(f"[build] config: {config_path}")
    print(f"[build] Blender {ver} @ {blender}")
    print(f"[build] 输出目录: {out_dir}")
    run_blender(
        blender, SCRIPTS_DIR / "build_outfit_blend.py",
        ["--config", str(config_path), "--out-blend", str(final_blend), "--manifest", str(manifest_path), "--panel-script", str(PANEL_TEMPLATE)]
        + (["--no-pack"] if args.no_pack else []),
        work_dir / "logs" / "03_build.log",
        blend=base_blend, quiet=not args.verbose,
    )
    if not final_blend.exists():
        raise SystemExit("构建脚本未生成最终 .blend，请查看日志")
    run_blender(
        blender, SCRIPTS_DIR / "finalize_viewport.py",
        ["--out-blend", str(final_blend)],
        work_dir / "logs" / "04_finalize.log",
        blend=final_blend, quiet=not args.verbose,
    )
    panel_out = out_dir / panel_name
    shutil.copyfile(PANEL_TEMPLATE, panel_out)
    print("  | PANEL_COPIED", str(panel_out))
    run_cmd(
        [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "make_launcher.py"), "--out", str(out_dir / launcher_name),
         "--blend-name", final_blend.name, "--panel-name", panel_name, "--encoding", args.launcher_encoding]
        + (["--wildcard-blend"] if args.wildcard_blend else []),
        work_dir / "logs" / "05_launcher.log", quiet=not args.verbose,
    )
    run_cmd(
        [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "write_readme.py"), "--config", str(config_path), "--out", str(out_dir / readme_name)],
        work_dir / "logs" / "06_readme.log", quiet=not args.verbose,
    )

    if not args.skip_validate:
        run_blender(
            blender, SCRIPTS_DIR / "validate_outfit.py",
            ["--config", str(config_path), "--panel-script", str(panel_out), "--report", str(report_path)],
            work_dir / "logs" / "07_validate.log",
            blend=final_blend, quiet=not args.verbose,
        )
        if not report_path.exists():
            raise SystemExit("验收未生成报告")
        rep = json.loads(report_path.read_text(encoding="utf-8"))
        if rep["summary"]["result"] != "PASS":
            raise SystemExit(f"验收失败：{rep['summary']}")
        print("  | VALIDATION_SUMMARY", json.dumps(rep["summary"], ensure_ascii=False))

    if args.preview:
        run_blender(
            blender, SCRIPTS_DIR / "render_preview.py",
            ["--config", str(config_path), "--out-dir", str(work_dir / "previews")],
            work_dir / "logs" / "08_preview.log",
            blend=final_blend, quiet=not args.verbose, timeout=1800,
        )

    print("[build] 完成：")
    for f in sorted(out_dir.iterdir()):
        if f.is_file() and (f.name in {final_blend.name, panel_name, launcher_name, readme_name}):
            print(f"  - {f}  ({f.stat().st_size / 1048576:.2f} MB)" if f.stat().st_size > 1048576 else f"  - {f}")
    print(f"  manifest: {manifest_path}")
    if not args.skip_validate:
        print(f"  validation: {report_path}")
    return 0


def cmd_validate(args):
    work_dir = Path(args.work_dir).expanduser().resolve()
    config_path = find_outfit_config_path(work_dir, args.config)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    project = config["project"]
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else (work_dir / "out")
    blend = out_dir / (project["output_basename"] + ".blend")
    panel_path = out_dir / project.get("panel_script_name", "pmx_outfit_panel.py")
    blender = locate_blender(args.blender)
    report_path = work_dir / "validation_report.json"
    run_blender(
        blender, SCRIPTS_DIR / "validate_outfit.py",
        ["--config", str(config_path), "--panel-script", str(panel_path), "--report", str(report_path)],
        work_dir / "logs" / "07_validate.log", blend=blend, quiet=not args.verbose,
    )
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    print("VALIDATION_SUMMARY", json.dumps(rep["summary"], ensure_ascii=False))
    return 0 if rep["summary"]["result"] == "PASS" else 1


def cmd_all(args):
    cmd_prepare(args)
    config_path = args.config or str(Path(args.work_dir).expanduser().resolve() / "outfit_config.json")
    if not Path(config_path).exists():
        raise SystemExit(f"prepare 已完成，但尚未定稿 config：{config_path}。请编辑 config 后运行 build。")
    args.config = config_path
    return cmd_build(args)


def add_prepare_args(p):
    p.add_argument("--input", required=True, help=".zip / .pmx / .pmd / 含 PMX 的目录")
    p.add_argument("--work-dir", required=True)
    p.add_argument("--blender", default="")
    p.add_argument("--scale", type=float, default=0.08)
    p.add_argument("--remove-doubles", action="store_true")
    p.add_argument("--readme", default="", help="（保留参数，实际自动发现 readme.txt）")
    p.add_argument("--project-id", default="")
    p.add_argument("--project-title", default="")
    p.add_argument("--panel-title", default="")
    p.add_argument("--panel-category", default="换装")
    p.add_argument("--control-name", default="换装控制")
    p.add_argument("--output-basename", default="")
    p.add_argument("--verbose", action="store_true")


def add_build_args(p):
    p.add_argument("--work-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--config", default="")
    p.add_argument("--blender", default="")
    p.add_argument("--launcher-encoding", default="gbk")
    p.add_argument("--wildcard-blend", action="store_true", help="启动器改为匹配同目录第一个 *.blend（仅当目录里只有一个 .blend）")
    p.add_argument("--no-pack", action="store_true")
    p.add_argument("--skip-validate", action="store_true")
    p.add_argument("--preview", action="store_true", help="按 config.preview_states 渲染状态图到 work/previews")
    p.add_argument("--verbose", action="store_true")


def main():
    ap = argparse.ArgumentParser(description="PMX 多材质换装 → Blender Toggle 编排器")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_prep = sub.add_parser("prepare"); add_prepare_args(p_prep); p_prep.set_defaults(func=cmd_prepare)
    p_build = sub.add_parser("build"); add_build_args(p_build); p_build.set_defaults(func=cmd_build)
    p_all = sub.add_parser("all"); add_prepare_args(p_all); p_all.add_argument("--out-dir", required=True); p_all.add_argument("--config", default=""); p_all.add_argument("--launcher-encoding", default="gbk"); p_all.add_argument("--wildcard-blend", action="store_true"); p_all.add_argument("--no-pack", action="store_true"); p_all.add_argument("--skip-validate", action="store_true"); p_all.add_argument("--preview", action="store_true"); p_all.set_defaults(func=cmd_all)
    p_val = sub.add_parser("validate"); p_val.add_argument("--work-dir", required=True); p_val.add_argument("--out-dir", default=""); p_val.add_argument("--config", default=""); p_val.add_argument("--blender", default=""); p_val.add_argument("--verbose", action="store_true"); p_val.set_defaults(func=cmd_validate)
    args = ap.parse_args()
    rc = args.func(args)
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()
