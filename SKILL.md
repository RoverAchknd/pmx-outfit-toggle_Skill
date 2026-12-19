---
name: pmx-outfit-toggle
description: Import PMX/PMD models whose outfits are driven by MMD material morphs (material edit / 材质表情) into Blender 4.2 LTS + mmd_tools and deliver a config-driven Boolean Toggle panel, driver layer, relocatable Windows launcher and automated validation. Use when asked to read a PMX zip/model in Blender and switch outfits, costumes, accessories or translucent-body states via toggles or checkboxes; when converting MMD “战斗服换装 / outfit / 差分 / 材质表情” into Blender controls; or when reusing the “PMX 多材质换装 → Blender Toggle” pipeline for another model. Keywords: PMX, PMD, MMD, mmd_tools, material morph, 材质表情, 换装, Toggle, Blender 4.2, .blend, outfit switch.
agent_created: true
---

# PMX 多材质换装 → Blender Toggle

## 目标

把「靠多个 MMD 材质表情（material morphs）切换服装/配饰/透明度」的 PMX 模型，变成在 Blender 4.2 LTS 里可一键切换的交付包：

- **数据层**：把每个材质表情绑定为 `.placeholder` 同名形态键滑块，再用控制空物体上的布尔自定义属性 + 驱动器驱动；不改网格、权重、骨架。
- **交互层**：配置驱动的 N 面板（全装 / 预设 / 逐件开关 / 独立材质开关），支持互斥、预设门控、预设展开为逐件。
- **交付层**：自包含 `.blend`（贴图打包、摄影棚、视口预设）+ 通用面板脚本 + 可整体迁移的 `.cmd` 启动器 + 说明 + 验收报告。

核心原则：**脚本零硬编码**。角色名、表情名、分组、预设、互斥关系、UI 文案全部写在 `outfit_config.json`；替换模型时只换配置与输入文件。

## 适用与不适用

适用：
- Blender 4.2.x LTS；已安装并启用 mmd_tools 4.x（扩展 `bl_ext.blender_org.mmd_tools` 或传统 addon `mmd_tools`）。
- 输入为 `.zip`（含 PMX/PMD + `tex/` + 可选 `readme.txt`）、单个 `.pmx/.pmd` 或包含 PMX 的目录。
- 模型换装逻辑主要由**材质表情**实现，偏移类型为 **ADD**（加算：alpha 偏移 −1、+1、−0.45 等）或 **MUL/MULT**（乘算：alpha 系数 0 隐藏、1 不变、0.62 半透明；可混在同一 morph 内）。两类都由同一个 `.placeholder` 同名形态键驱动 Fac，驱动与面板完全一致，仅 `validate_outfit.py` 的期望 alpha 公式不同（MUL 链先算、ADD 链后算）。
- 运行环境为 Windows（`.cmd` 启动器 + 默认 Blender 路径），系统 Python 3.8+（仅标准库；无需 pip 包）。

不适用（需先确认或改用其它方案）：
- 换装靠**顶点/骨骼/UV 表情**或独立网格对象：本流水线不处理；可只借用 `finalize_viewport.py` 思路。
- 材质表情**只改 RGB/高光/贴图系数而不影响 alpha**（调色、发色、材质参数类）：面板与验收只核对 alpha 显隐；除非用户明确要求，否则列入 `ignore_morphs`。
- 若一个 morph 同时含 alpha 与 RGB 变化且语义是换装，可正常纳入（验收只核对 alpha，RGB 变化会随 Fac 一并生效）。
- Blender 4.3+ 或未安装 mmd_tools：先安装匹配版本；本 Skill 只在 4.2 LTS + mmd_tools 4.5.11 实测（2026-12-19，Blender 4.2.21 LTS）。
- 无 `.pmx/.pmd` 源文件、只有 `.blend`：跳过 `prepare`，直接写 `outfit_config.json` 后从 `build` 阶段开始（需自备 `base_import.blend`，含已导入的 MMD 根对象）。

## 输入要求

1. 源模型：`.zip / .pmx / .pmd / 目录`；PMX 内的贴图路径能被 mmd_tools 解析（zip 会自动安全解压到 `<work>/src/`）。
2. 可选 `readme.txt`：自动解析 `N. 名称 ： 描述` 行，用于填充开关描述；没有也能生成草稿。
3. 手工决策（必须由操作者/Agent 审查）：
   - 哪些材质表情是「一键预设」，哪些是「逐件开关」，哪些是「独立材质开关（不受预设门控）」；
   - 预设的优先级（同时为真时谁生效）；
   - 互斥组及高→低优先级；
   - 预设展开为哪些逐件开关（通常可直接用自动草稿的最小等价集合）；
   - 面板分组、中文标签、说明文字、署名（credits）。
4. 敏感信息：如源文件名/说明含个人路径、账号等，先在交付配置与日志中脱敏；不要上传到外部。
5. 目标输出目录（默认桌面根目录，具体按用户当次规则）不得覆盖无关已有文件；同名交付文件先确认。

## 输出结果

`build` 在 `--out-dir` 生成（`<basename>` 来自 `project.output_basename`）：

| 文件 | 作用 |
|---|---|
| `<basename>.blend` | 自包含成品：模型 + 布尔属性 + 驱动器 + `.placeholder`（隐藏）+ 打包贴图 + 摄影棚 + 内嵌 `pmx_outfit_config.json` / 面板脚本 / 使用说明 / 对照表文本 |
| `pmx_outfit_panel.py`（`project.panel_script_name`） | 通用、配置驱动的侧栏面板脚本，支持两种加载方式：① 启动器 `--python` 直载；② 复制到 `scripts/addons/` 启用为常驻插件（打开带配置的 `.blend` 后由 `load_post` 自动切换页签与标题，多进程重启后仍生效） |
| `启动… .cmd`（`project.launcher_name`） | 可随文件夹迁移的启动器；`%~dp0` 定位同目录 `.blend` 与面板；Blender 路径依次查 `OUTFIT_BLENDER` 环境变量 → 默认安装路径 → `PATH` |
| `<basename>_说明.txt`（`project.readme_name`） | UTF-8 BOM + CRLF 使用说明（快速上手、开关一览、互斥/门控规则、FAQ、署名） |
| `preview` 目录（可选 `--preview`） | `preview_states` 各状态的 800×1200 渲染图，位于 `<work>/previews/` |

`<work>` 保留：`inventory.json`、`base_import.blend`、`outfit_config.draft.json`、`outfit_config.json`、`manifest.json`、`validation_report.json`、`logs/*.log`、`previews/`。

## 标准流程

> 所有命令用系统 Python 运行 `run_pipeline.py`；`$SKILL` 代指本 Skill 根目录。Windows 中文路径务必加引号。

### Step 1 — prepare：导入 + 盘点 + 自动草稿

```bash
python -X utf8 "$SKILL/scripts/run_pipeline.py" prepare \
  --input "C:/Users/<user>/Desktop/模型.zip" \
  --work-dir "C:/Users/<user>/WorkBuddy/<project>/work/<model_slug>" \
  --blender "C:/Program Files/Blender Foundation/Blender 4.2/blender.exe" \
  --project-id "<slug>" --project-title "<标题>" \
  --panel-title "<面板标题>" --panel-category "<页签名称>" \
  --control-name "<控制空物体名>" --output-basename "<成品基名>"
```

产物：`src/`（解压后的源）、`base_import.blend`、`inventory.json`、`outfit_config.draft.json`。  
`inventory.json` 重点字段：`material_morphs[].{name, offset_types, alpha_effect, only_alpha}`、`material_frames`（原生显示框与材质表情归属）、`overlap_candidates`（重叠关系与包含方向建议）、`stats`、`images_missing`、`base_alpha`。  
自动草稿规则见 `references/config_reference.md` §4；**任何自动推断都必须人工过一遍**。

### Step 2 — 审查并定稿 `outfit_config.json`

复制 `outfit_config.draft.json` 为 `outfit_config.json`，按下表逐项核对（字段全文见 `references/config_reference.md`）：

| 检查点 | 要确认什么 |
|---|---|
| `presets` | 哪些 key 是预设；`label/icon/expand/description` 是否合理；`expand` 只能包含 `gated_by_presets=true` 的 toggle |
| `preset_priority` | 高→低；必须与 `presets` key 集合完全一致；同时为真时只有最高优先级生效 |
| `toggles` | 逐件/独立开关的 `group`、`label`、`gated_by_presets`；独立材质开关必须 `false` 且不进 `exclusive_groups` |
| `exclusive_groups` | 每个元素是「高→低」列表；一个 toggle 只能出现在一个组；典型来源：`overlap_candidates` 中 `relation` 为 `a_superset/b_superset` 的对 |
| `groups` | 面板分组顺序、标题、图标、`columns`（1/2）、`lock_in_preset`；group id 必须被 toggles 引用 |
| 覆盖性 | 所有 `material_morphs` 必须恰好归类到 `presets` / `toggles` / `ignore_morphs` 之一；重复或遗漏都会构建失败 |
| 缺失部件补建 | 若 PMX 原生材质表情少于模型可见可拆部件（例如只有头环/耳羽开关，但泳装、鞋、面饰等是独立材质），可在对应 toggle 加 `"derived": {"offset_type": "MULT", "materials": ["材质名", ...]}`，由 `build` 补建等价材质表情；**上线前必须逐项渲染并按材质清单核对隐藏材质是否同时承载肢体末端（手/前臂/小腿/足）**：如本模型 `手套·袖饰` 含整只手、`丝袜·蕾丝长筒袜` 含小腿时，隐藏会造成“双手消失/小腿消失”的变形，禁止暴露；此类限制与原因写进 `docs.extra_notes` |
| `ui` / `docs` | `full_button/status_*` 等中文文案；`docs.credits` 放署名与版权规约；`docs.extra_notes` 放模型特有注意点 |
| `studio` / `preview_states` | 相机、灯光、分辨率（竖幅默认 800×1200）、预览状态列表；无需摄影棚可 `studio.enabled=false` |

**语义示例（示例模型案例，可直接参考/复用）**：
- 2 个预设：`一键轻装战衣`（expand 3 项）、`一键素体形态`（expand 13 项）；`preset_priority = [一键素体形态, 一键轻装战衣]`（同时开时素体赢）。
- 4 个互斥组：`切换背领外衣 > 脱外衣`、`脱上衣 > 脱上衣袖子`、`脱内层连体衣 > 连体衣镂空`、`去水晶枝条 > 去腿部水晶`。
- `透明水晶躯体` 是唯一独立材质开关（`gated_by_presets=false`、`material` 组、`lock_in_preset=false`）。
- 完整配置见 `assets/examples/sample_outfit.config.json`。

### Step 3 — build：构建 + 整理 + 生成启动器/说明 + 验收

```bash
python -X utf8 "$SKILL/scripts/run_pipeline.py" build \
  --work-dir "C:/.../work/<model_slug>" \
  --out-dir "C:/Users/<user>/Desktop" \
  [--config "C:/.../outfit_config.json"] [--preview] [--wildcard-blend] [--launcher-encoding gbk]
```

执行顺序（日志在 `<work>/logs/`）：

1. `build_outfit_blend.py`：校验 config → `mmd_tools.morph_slider_setup(type="BIND")` → 建控制空物体与布尔属性 → 写通用驱动器 → 摄影棚 → 写内嵌配置/面板/说明/对照表 → 打包贴图 → 保存 `.blend` + `manifest.json`。
2. `finalize_viewport.py`：隐藏纯物理集合与骨架叠加（保留数据）→ 活动对象设为控制空物体 → Layout 3D 视图设为材质预览 + 场景灯光/世界 + 关闭叠加层 + 相机视角。
3. 复制 `pmx_outfit_panel.py` 到输出目录；`make_launcher.py` 生成启动器；`write_readme.py` 生成说明。
4. `validate_outfit.py` 重开成品 `.blend` 跑全量验收（示例模型为 78 项），写 `validation_report.json`；任一失败 `build` 返回非零。
5. 可选 `--preview`：`render_preview.py` 按 `preview_states` 渲染状态图到 `<work>/previews/`。

`build` 默认不修改 Blender 用户配置、不安装插件、不改系统设置。若用户明确要求把面板安装为常驻插件，按用户安全规则**先确认并备份 `userpref.blend`**，走以下手动流程（不在本流水线自动执行）：

1. 备份 `%APPDATA%\Blender Foundation\Blender\4.2\config\userpref.blend` 到交付目录，校验 SHA-256 一致。
2. 复制 `pmx_outfit_panel.py` 到 `%APPDATA%\Blender Foundation\Blender\4.2\scripts\addons\pmx_outfit_panel.py`。
3. 启用并保存偏好：`blender.exe -b --python-expr "import bpy; bpy.ops.preferences.addon_enable(module='pmx_outfit_panel'); bpy.ops.wm.save_userpref()"`。
4. 用 `make_launcher.py --addon-mode` 重新生成启动器（只打开 `.blend`，不再传 `--python`，也不要求同目录有面板脚本）。
5. 验证：全新 `blender -b` 进程里 `pmx_outfit_panel` 在 `preferences.addons` 中；打开成品后 `PMXOUTFIT_PT_panel.bl_category/bl_label` 等于配置值；真实 GUI 无 `--python` 启动可点页签与按钮。

### Step 4 — 验证交付（真实 GUI 冒烟 + 迁移测试，建议每次必做）

自动验收覆盖数据链路与算子，但**不替代真实窗口测试**；至少做一次：

1. **启动器迁移测试**：把输出目录的 `.blend + .cmd`（脚本模式再加 `面板.py`）复制到含空格/中文/括号的新目录，运行 `.cmd`；确认 Blender 窗口标题里的 `.blend` 路径指向新目录、进程正常存在，再正常关闭。
2. **GUI 面板测试（真窗口）**：
   - 脚本模式：`blender.exe "<成品>.blend" --python "<面板.py>" --window-geometry 40 40 1500 950`；
   - 常驻插件模式：**不要**再传 `--python`，直接 `blender.exe "<成品>.blend" --window-geometry 40 40 1500 950`（可另加验证脚本），确认插件自动加载且页签由配置同步；
   - 用 Win32 鼠标事件点击 3D 视图侧栏中 `panel_category` 页签，截图确认面板绘制无异常；
   - 点击一个逐件开关、一个预设按钮，确认 `ctrl` 属性、按钮高亮、视口模型变化；
   - 注意：`Region.active_panel_category` 只读，不能用 Python 直接切页签，只能模拟鼠标点击；`SpaceView3D.show_region_ui = True` 可在计时器回调里打开侧栏。
   - 点击对象：文字按钮中心坐标可用截图 × (1500/1080) 估算；如果 `mouse_event` 不生效，用 `PostMessageW(hwnd, WM_LBUTTONDOWN/UP, ...)` 向客户区投递坐标（本 Skill 实测有效）。
3. 记录结果：验收报告路径、检查项数、GUI 截图/迁移测试是否通过。

### Step 5 — 打印交付摘要

列出：所有输出绝对路径与大小、验收结果（X/Y 通过）、GUI/迁移测试结论、可复用资源（scripts/config/evidence），并提醒：**本次是否改动了 Blender 配置**（默认未改动；若安装了常驻插件，须给出插件路径、备份路径与回退方法）。

## 核心机制（为何这样设计）

1. **材质表情不是网格形态键**：mmd_tools 导入后 `material_morphs` 仅存在 `mmd_root`，不会自动变成可用滑块。必须对根对象执行 `bpy.ops.mmd_tools.morph_slider_setup(type="BIND")`，生成零顶点占位对象 `.placeholder`（示例模型为 139 个形态键：118 顶点表情 + 21 材质表情）和材质节点驱动器（本模型 51 个）。
2. **材质显隐本质**：每个材质由 `MMDShaderDev` 驱动，材质表情以 `MMDMorphAdd` 组节点插入链路；`Alpha_out = Alpha_in + Fac × Alpha2`，`Fac` 由 `.placeholder` 同名形态键驱动，`Alpha2` 是该表情对目标材质的 alpha 偏移。因此**只改 `.placeholder` 形态键就能改变显隐**，不需要移动网格或隐藏对象。
3. **自定义属性 + 形态键驱动器**：控制空物体上每个 key 一个布尔自定义属性；`.placeholder` 每个形态键一个驱动器表达式读取这些布尔值。预设/互斥/门控全部在表达式内完成，即使用户绕过面板直接改属性，也不会重复扣减。
4. **必须 `update_tag`**：Blender 对“自定义属性变化 → 读取它的驱动器”不会自动重算。算子写属性后必须 `ctrl.update_tag(refresh={"OBJECT"})` 再 `context.view_layer.update()`；否则 GUI 面板与脚本读数会停留在旧状态（实测踩坑，已固化在面板 `refresh()` 与验收中）。
5. **打包贴图**：`bpy.ops.file.pack_all()`；必须验证所有 `FILE` 类型图像 `packed_file is not None`，否则 `.blend` 换位置后丢贴图。
6. **启动器可迁移**：批处理内不写死绝对路径（可被环境变量覆盖的 Blender 默认路径除外）；用 `%~dp0` 定位同目录文件；避免在 `if (...)` 块中展开含括号路径（用 `goto` 标签）。实测复制到 `…\relocation test (搬家) 空格\子目录` 后仍可拉起 Blender 并打开新位置 `.blend`。

## 关键参数速查

`run_pipeline.py`：

| 参数 | 适用 | 默认 | 说明 |
|---|---|---|---|
| `--input` | prepare/all | 必填 | `.zip / .pmx / .pmd / 目录` |
| `--work-dir` | 全部 | 必填 | 中间产物与日志目录；build 读取其中的 `base_import.blend` |
| `--out-dir` | build/all | 必填 | 最终交付目录 |
| `--config` | build/all/validate | `<work>/outfit_config.json` | 定稿配置；draft 需先审查另存 |
| `--blender` | 全部 | 环境变量 `OUTFIT_BLENDER` → `C:\Program Files\Blender Foundation\Blender 4.2\blender.exe` → `PATH` | 严格要求 4.2.x |
| `--scale` | prepare | `0.08` | mmd_tools 导入缩放 |
| `--project-id/--project-title/--panel-title/--panel-category/--control-name/--output-basename` | prepare | 见 `generate_config.py` | 只用于草稿；定稿以 config 为准 |
| `--preview` | build | 关 | 按 `preview_states` 渲染 PNG 到 `<work>/previews/` |
| `--wildcard-blend` | build | 关 | 启动器改为匹配同目录第一个 `*.blend`（仅当文件夹只有一个 `.blend`） |
| `--launcher-encoding` | build | `gbk` | 中文 Windows（CP936）用 gbk；纯 ASCII 文件名可 ascii |
| `--addon-mode` | `make_launcher.py` | 关 | 面板已装为常驻插件时用：启动器只打开 `.blend`，不传 `--python`、不检查面板脚本是否存在 |
| `--skip-validate` / `--no-pack` | build | 关 | 调试用；交付时不要加 |

`outfit_config.json` 关键字段（完整说明见 `references/config_reference.md`）：

| 字段 | 说明 |
|---|---|
| `project.control_object` | 控制空物体名（也是 `scene["pmx_outfit_control"]` 的值） |
| `project.output_basename` | 成品 `.blend` / 说明 / 预览图的基名 |
| `presets[].{key,label,icon,expand,description}` | 一键预设；`key` 必须等于原生材质表情名 |
| `preset_priority[]` | 预设优先级，高→低；必须与 presets key 集合一致 |
| `toggles[].{key,label,group,icon,gated_by_presets,description}` | 逐件/独立开关；`gated_by_presets=true` 会被预设门控并锁定 |
| `toggles[].derived.{offset_type,materials\|entries,alpha}` | 可选：为缺失原生材质表情的部件补建材质显隐表情（`MULT` 默认 alpha=0 隐藏，`ADD` 默认 -1 隐藏）；key 不得与原生表情重名，材质必须存在；`entries:[{material,alpha}]` 可逐材质设值 |
| `exclusive_groups[][]` | 互斥组（高→低）；成员必须都是 `gated_by_presets=true` 的 toggle |
| `groups[].{id,title,icon,columns,lock_in_preset}` | 面板分组；`lock_in_preset` 决定预设激活时该组是否置灰 |
| `ignore_morphs[]` | 不想暴露的材质表情；仍计入覆盖性校验 |
| `ui.*` | 文案/图标/缩放（`full_button`、`status_*`、`locked_box`、`tips` 等） |
| `studio.*` / `preview_states[]` | 摄影棚与预览状态（可关闭） |
| `docs.credits[]` / `docs.extra_notes[]` | 署名与说明，写入 `.blend` 文本块与 `_说明.txt` |

驱动公式（`x_*` 为对应 key 的布尔变量）：

```
预设优先级 p0 > p1 > ...：  eff(p_i) = x_i · Π_{j<i}(1 - x_j)
门控：                      gate = Π_所有预设(1 - x_p)
独占组 g0 > g1 > ...：      base(g_i) = x_i · Π_{j<i}(1 - x_j)
逐件开关（gated）：          eff = gate · base
独立材质开关：              eff = base           （gated_by_presets=false，不进独占组）
```

## 必须保留的约束

1. **脚本零硬编码**：不得把具体角色/表情/材质名写进脚本；只允许出现在 config、说明、示例、测试数据中。自动草稿仅是脚手架，语义判断必须写进 config。
2. **key 规则**：原生开关/预设的 `key` 必须精确等于 `mmd_root.material_morphs` 里的名称；`ignore_morphs` 与两者并集必须覆盖全部原生 material morphs，不重不漏。`derived` 补建开关的 key 不得与原生表情重名、不参与原生覆盖计数，`materials/entries` 必须引用模型内实际存在的材质；补建表情写入 `mmd_root.material_morphs` 后与原生表情走同一套绑定/驱动/验收。
3. **材质偏移只支持 ADD 与 MUL(MULT)**：未知 `offset_type` 构建会报错，不要静默忽略。MUL 公式：`alpha *= (Fac * Alpha2 + (1 - Fac))`，ADD 公式：`alpha += Fac * Alpha2`；mmd_tools 对每个材质先串 MUL 后串 ADD，验收脚本按真实节点链顺序读取。
4. **配置不变量**：`expand` 只能包含门控开关；`preset_priority` 与 presets key 集必须完全一致；每个 toggle 最多在一个 `exclusive_groups` 中；独立开关不得进入 `exclusive_groups`。
5. **不要重跑 BIND / UNBIND**：成品 `.blend` 中再次运行 mmd_tools 的 Bind/Unbind 会覆盖/清除本流水线驱动器。需重建时从 `base_import.blend` 重新 `build`。
6. **刷新顺序不能省**：算子/脚本修改布尔属性后必须 `ctrl.update_tag(refresh={"OBJECT"})` → `view_layer.update()`；验收脚本也以此为前提。
7. **贴图必须打包**：交付 `.blend` 中不能有 `FILE` 图像未打包；不要把原始 `tex/` 依赖带进交付承诺。
8. **不隐式改 Blender 配置**：不自动安装插件、不改 `userpref.blend`、不开启 `Auto Run Python Scripts`；需要常驻插件须先征得用户确认并备份配置。常驻安装后不要再让启动器传 `--python` 同一面板（会与插件重复注册），用 `--addon-mode` 重建启动器。
9. **启动器与文件必须同目录**：`.blend + .cmd`（脚本模式另加 `面板.py`）必须放在同一文件夹；启动器依赖 `%~dp0`。批处理编码默认 gbk（中文 Windows CP936）；纯 ASCII 文件名可用 ascii/utf-8。非 wildcard 模式写死 `.blend` 文件名，改文件名需重新生成启动器。
10. **GUI 验证不能省**：自动验收用桩布局无法发现真实 UI 坐标/DPI/收起侧栏/图标渲染问题；首次交付至少做一次真实窗口冒烟 + 目录迁移测试。
11. **署名与授权**：`docs.credits` 必须保留原作者署名与授权提示；修改/再分发前查阅源模型 Readme 授权条款（如禁止商用/二次配布）。不得删除或篡改原模型内嵌说明文本。
12. **版本边界**：已实测环境为 Windows + Blender 4.2.21 LTS + mmd_tools 4.5.11 + Python 3.13（仅标准库）。其它版本/系统需重跑完整验收并在交付说明中标注未验证。

## 常见故障 → 根因 → 处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 按 N 没有目标页签 | 打开方式未加载面板脚本；或常驻插件未启用 | 用生成的 `.cmd` 启动；脚本模式确认 `--python` 路径；常驻模式在偏好设置 > 插件确认 `PMX Outfit Toggle (config-driven)` 已启用，并检查 `load_post` 里是否有 `_on_load_post` 处理器 |
| 常驻插件打开文件后页签仍叫“换装” | `load_config()` 读不到当前 `.blend` 的 `pmx_outfit_config.json`（或场景属性 `pmx_outfit_config_text` 指向别处） | 检查内嵌配置文本名；`_sync_panel_identity()` 会按配置值回退默认；必要时在 GUI 中打开文本编辑器确认 |
| 面板显示“未找到换装配置文本” | `.blend` 内没有 `pmx_outfit_config.json`，或场景属性 `pmx_outfit_config_text` 指向别的文本 | 重新 `build`；检查场景自定义属性与文本块 |
| 点按钮高亮变了但模型不变 | 驱动器未重算（漏 `update_tag`）或 `.placeholder` 被重新绑定覆盖 | 用 `validate_outfit.py` 定位失败项；不要重跑 BIND，从 `base_import.blend` 重建 |
| 贴图/材质发黑或缺失 | 未 `pack_all` 或源 `tex/` 被移动后未打包 | 检查 `validate` 的「全部文件贴图已打包」；重新构建打包后再移动 `.blend` |
| 启动器提示找不到 Blender | 未装在默认 4.2 路径且 `PATH` 无 `blender.exe` | 设置 `OUTFIT_BLENDER=C:\...\blender.exe` 或重装到默认路径 |
| 启动器中文乱码/路径含括号异常 | `.cmd` 编码与系统代码页不符，或路径含括号时用了 `if (...)` 块内展开 | 用 `make_launcher.py --encoding gbk` 重新生成；保持其 `goto` 结构；复制整个文件夹再迁移测试 |
| 构建报「不存在的 Blender 图标」 | `ui/groups/presets/toggles` 里写了无效 icon 名 | 改成 Blender 4.2 合法图标（常用：`LOOP_BACK/USER/MOD_CLOTH/SOLO_ON/MATERIAL/MODIFIER/LOCKED/FILE_REFRESH/INFO/DOT/ERROR/NONE`） |
| 构建报「不支持的偏移类型」 | 材质表情 `offset_type` 不是 ADD / MULT | 改列入 `ignore_morphs`，或扩展 `build_driver_expressions` 与校验逻辑后再用 |
| 展开后与原生预设视觉不一致 | `expand` 遗漏/多选了逐件开关 | 看 `draft_notes`，以「展开组合 alpha ≡ 原生预设 alpha」验收项为准；最小等价集合 = 被覆盖且不被同组更高优先级覆盖项包含的开关 |
| 开关一开就缺手/缺腿或模型“变形” | 被隐藏材质同时承载肢体网格（手套含手、袜装含小腿、鞋含足） | 立即删除该 `derived` 开关并重建；渲染验证剩余开关；把该材质列入 `docs.extra_notes` 说明不可拆。判据：身体材质包围盒是否覆盖该肢体范围（如身体 x 只到 0.406 而袖套到 0.548 → 手在手套材质里） |
| 面板底部被截断 | 侧栏高度不足（锁定框 + 多组开关） | 属正常可滚动；`row_scale/preset_row_scale` 可调小，或放大窗口 |
| 报 `mmd_tools.morph_slider_setup` 不存在 | 未启用 mmd_tools 4.x 或版本过旧 | 在偏好设置启用 MMD Tools 4.x；脚本已自动尝试扩展/传统 addon 两种模块名 |

## 资源索引

- `references/config_reference.md` — `outfit_config.json` 全字段 schema、校验规则、自动草稿启发式、驱动公式。
- `references/workflow.md` — 分步 runbook、验收项清单、GUI 冒烟与迁移测试要点、适配新模型检查清单。
- `references/blender_mmd_notes.md` — mmd_tools 行为、实测数字与版本、性能、视口整理与已知限制。
- `assets/templates/pmx_outfit_panel.py` — 通用面板脚本（也会复制到交付目录）。
- `assets/examples/sample_outfit.config.json` — 示例模型定稿配置（可直接对照/改字段复用）。
- `scripts/run_pipeline.py` — 编排器：`prepare / build / all / validate`。
- `scripts/import_pmx.py`、`generate_config.py`、`build_outfit_blend.py`、`finalize_viewport.py`、`validate_outfit.py`、`make_launcher.py`、`write_readme.py`、`render_preview.py` — 各阶段独立脚本（可单独调用）。

## 实测基线（2026-12-19）

示例模型 PMX（`示例模型-示例配色`，21 个材质表情、38 材质槽、269,634 顶点、334,524 面、608 骨骼、375 刚体、490 关节、118 顶点表情；Blender 4.2.21 LTS，mmd_tools 4.5.11）：

- `prepare`：导入约 12.9s，21 张图 0 缺失；自动草稿准确推断 2 预设 / 18 逐件 / 1 独立材质 / 4 互斥组 / 最小 expand。
- `build`：成品约 295 MB；`validate_outfit.py` **78 项全部通过**（21 单项、4 独占组、预设门控、2 预设展开等价、算子端到端、3 种 draw 桩状态）。
- 真实 GUI：点击页签、逐件「脱外衣」、预设「轻装战衣」均生效；迁移到 `relocation test (搬家) 空格\子目录` 后启动器仍可拉起并打开新路径 `.blend`。
