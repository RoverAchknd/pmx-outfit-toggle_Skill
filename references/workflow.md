# 分步 Runbook 与验收清单

本文档补充 SKILL.md 的操作细节，供执行 Agent 在新模型上直接照做。所有脚本位于本 Skill 的 `scripts/`，面板模板位于 `assets/templates/`。

## 0. 环境自检（一次性）

```bash
# 1) Blender 4.2 LTS 与 mmd_tools
"/c/Program Files/Blender Foundation/Blender 4.2/blender.exe" -b --factory-startup \
  --python-expr "import bpy, addon_utils; print(bpy.app.version_string); mods=[m.__name__ for m in addon_utils.modules() if 'mmd' in m.__name__.lower()]; print(mods)"
# 期望：4.2.x ...；包含 bl_ext.blender_org.mmd_tools 或 mmd_tools

# 2) 系统 Python（仅标准库）
python --version
```

要点：
- `bpy.ops.wm.read_factory_settings(use_empty=True)` 会卸载扩展；`import_pmx.py` 已在内部重新 `addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=True)` 并回退到传统 `mmd_tools` 模块名。若两者都找不到，报错提示先安装 MMD Tools 4.x。
- 无 mmd_tools 时不要尝试在线安装；先询问用户并按用户规则确认安装与回退。

## 1. prepare 阶段（导入 + 盘点 + 自动草稿）

```bash
python -X utf8 "<skill>/scripts/run_pipeline.py" prepare \
  --input "<zip|pmx|dir>" --work-dir "<work>" \
  --project-id "<slug>" --project-title "<标题>" \
  --panel-title "<面板标题>" --panel-category "<页签>" \
  --control-name "<控制对象>" --output-basename "<基名>"
```

实际做的事：
1. `.zip` → 安全解压到 `<work>/src/`（拒绝 `../` 越界条目）；查找唯一 `.pmx/.pmd` 与第一个 `*readme*.txt/md`。
2. `blender -b --factory-startup --python-exit-code 1 --python import_pmx.py -- --pmx ... --out-dir <work> --scale 0.08`：
   - 导入并保存 `<work>/base_import.blend`；
   - 写 `<work>/inventory.json`：统计、`material_morphs`（含 `alpha_effect`、`offset_types`、`only_alpha`、`entries`）、`material_frames`、`overlap_candidates`、`images` / `images_missing`、`base_alpha`、`base_alpha inventory`；
   - 此时 `base_import.blend` 中**尚未** BIND，`.placeholder` 不存在；`material_morphs` 保存在 `mmd_root`。
3. `generate_config.py` → `<work>/outfit_config.draft.json`，打印 `DRAFT_SUMMARY`（presets、priority、toggles 数、exclusive_groups、notes）。
4. 日志：`<work>/logs/01_import.log`、`02_draft_config.log`。

把日志里的 `IMPORT_OK` 转述给用户前先做敏感信息甄别（源路径可能含用户名；交付说明与报告尽量用相对名）。

## 2. 人工定稿配置

按 `references/config_reference.md` 逐项检查。推荐顺序：

1. **看 `material_frames`**：若原生有专门的换装显示框（如「战斗服换装」），框内 21 项就是用户心智模型，尽量保持全部覆盖并沿用名称。
2. **读 readme**：理解每个材质表情的语义，修正 `label/description`；补充 `docs.extra_notes`（如原生预设不隐藏某配饰、透明材质实际 alpha 值）。
3. **确认 presets 与 priority**：草稿仅按 `一键` 关键字识别；更多预设可手动加进 `presets`（从 toggles 挪出），并同步 `preset_priority`。一个模型没有预设也合法（`presets=[]`, `preset_priority=[]`）。
4. **确认 gated_by_presets**：只有希望“可与任意形态叠加”的材质开关设为 `false`；通常只有半透明/材质质感类 1 个。其余全部 `true`。
5. **确认 exclusive_groups**：草稿来自 `overlap_candidates` 的连通分量，但优先级按效果数排序只是启发式。
   - 判优先级原则：若效果集合 A ⊂ B（B 隐藏/显示的材料覆盖 A），则 B 优先级更高（同时开时只让 B 生效，避免 A 的双重扣减）。
   - 例：`切换背领外衣` 同时隐藏原披风并显示变体 → 覆盖 `脱外衣`，故 `[切换背领外衣, 脱外衣]`。
   - `脱上衣` 覆盖 `脱上衣袖子`；`脱内层连体衣` 覆盖 `连体衣镂空`；`去水晶枝条` 覆盖 `去腿部水晶`。
   - 交叉关系（各有独有材质）无法安全自动排序：看 readme 或实际 MMD 行为决定，或者拆成两个不互斥组/保持独立（会重复扣减但 alpha 会被 clamp 0）。
6. **确认 expand**：草稿给出最小等价集合。验证方法有两个：点「转为逐件调整」后检查亮起的开关是否符合直觉；运行验收的「展开 ≡ 原生预设」项必须通过。
7. **拆组与文案**：按服装/配饰/材质拆分 `groups`，改 `title/icon`，把对应 `toggles[].group` 改到新组 id。为独立材质组设 `lock_in_preset=false`。
8. **`docs.credits`**：必须保留作者/底模/移植者署名与授权规约（来自 readme）；不要删掉。
9. **缺部件时补建 `derived`**：若 readme/面板对照发现原生材质表情不足（如只有头环/耳羽开关，但泳装、鞋、面饰等为独立材质），给对应 toggle 加 `derived`（`MULT` / `materials`）。**逐项渲染并放大检查肢体末端（手/脚）**：不仅看整体轮廓，还要核对材质清单与身体材质包围盒——手套材质常包含整只手、袜装材质常包含小腿/足，隐藏即“双手消失/缺腿”，属于模型变形，禁止暴露；底模为遮挡版露出占位贴片则不暴露或明确注明。`derived` 开关在说明中标注“构建补建材质表情”。

保存为 `<work>/outfit_config.json`（UTF-8，无 BOM 即可）。草稿可保留作对照。

## 3. build 阶段

```bash
python -X utf8 "<skill>/scripts/run_pipeline.py" build \
  --work-dir "<work>" --out-dir "<out_dir>" [--preview]
```

分步日志与检查点（全部在 `<work>/logs/`）：

| 日志 | 脚本 | 成功标志 | 失败时看 |
|---|---|---|---|
| `03_build.log` | `build_outfit_blend.py` | `BUILD_OK {...}` | `CONFIG_ERROR ...`（配置校验）；`Traceback` |
| `04_finalize.log` | `finalize_viewport.py` | `FINALIZE_OK {...}` | 是否缺少相机/armature（非致命） |
| `05_launcher.log` | `make_launcher.py` | `LAUNCHER_WRITTEN ...` | 编码错误（文件名非 ASCII 需 gbk） |
| `06_readme.log` | `write_readme.py` | `README_WRITTEN ...` | 路径权限 |
| `07_validate.log` | `validate_outfit.py` | `VALIDATION_RESULT PASS` | 第一条 `FAIL` 的 detail |
| `08_preview.log` | `render_preview.py`（可选） | `PREVIEW_RENDERED ...` | 无相机（studio.enabled=false） |

`build` 失败退出码非零；`run_pipeline` 会打印日志末尾 50 行并停止，不会产出一半 OK 的假成功。

### 3.1 可选：把面板安装为常驻插件（必须先获用户明确同意，并先备份）

`build` 默认只做 `--python` 脚本直载、不改 Blender 配置。只有用户明确要求"常驻/重启后自动启用"时才执行：

1. **备份**：把 `%APPDATA%\Blender Foundation\Blender\4.2\config\userpref.blend` 复制到交付目录（如 `userpref_Blender4.2_备份_<日期>.blend`），比对大小与 SHA-256，确认备份成功后再动偏好。
2. **安装文件**：复制 `pmx_outfit_panel.py` 到 `%APPDATA%\Blender Foundation\Blender\4.2\scripts\addons\pmx_outfit_panel.py`（legacy addon，Blender 4.2 可直接识别）。
3. **启用并保存**：`blender.exe -b --python-expr "import bpy; print(bpy.ops.preferences.addon_enable(module='pmx_outfit_panel')); bpy.ops.wm.save_userpref()"`；确认 `preferences.addons` 含该模块且 `userpref.blend` 时间戳更新。
4. **重建启动器**：`python make_launcher.py --out "<桌面>/启动….cmd" --blend-name "<basename>.blend" --addon-mode`（启动器只打开 `.blend`，不再传 `--python`；避免与常驻插件重复注册）。同步更新 `_说明.txt` 的打开方式与回退说明。
5. **验证**（缺一不可）：
   - 全新 `blender -b "<成品>.blend" --python verify.py`：插件在 `preferences.addons`；`load_post` 处理器数量 = 1；`PMXOUTFIT_PT_panel.bl_category/bl_label` 等于 config 的 `panel_category/panel_title`；`bpy.ops.pmx_outfit.toggle/preset/expand_preset` 全部生效且材质 alpha 变化；`reset` 后 alpha 回到基线。
   - 真实 GUI：直接 `blender.exe "<成品>.blend" --window-geometry 40 40 1500 950`（**不传 `--python` 面板**，只可另加验证脚本），展开侧栏、点击配置页签、点击按钮，截图确认。
   - 启动器实测：运行新 `.cmd` 确认窗口出现并加载正确 `.blend`；复制整个目录（`.blend + .cmd`）到含空格/中文/括号的新目录再跑一次，确认仍可用（常驻插件随 Blender 偏好生效，与目录无关）。
6. **面板机制**：常驻插件启动时无配置 → 默认页签「换装」；`load_post` 处理器 `_on_load_post` 在打开带内嵌 `pmx_outfit_config.json` 的 `.blend` 后调用 `_sync_panel_identity()` 重注册面板类并切到配置页签/标题；无配置文件则回退默认。

## 4. 验收项清单（`validate_outfit.py` 自动 + 手工）

### 4.1 自动验收（示例模型 78 项，通用模型数量随 presets/toggles 变化）

- **meta**：配置文本存在且与磁盘语义一致；内嵌面板脚本与磁盘一致；控制物体存在且 21 类布尔属性齐全、初始全关、UI 元数据可读；`.placeholder` 存在且隐藏、含全部目标形态键、每个形态键挂驱动器；全部文件贴图 packed。示例模型：21 张图未打包=0、驱动=21。
- **baseline**：全关 → 全部滑块 0；alpha 等于原生基础 alpha（如 `素体裸手`、`外衣背领变体` 基础为 0）。
- **single**：每个 key（presets + toggles）单独开启 → 只有自身滑块为 1，其余 0；alpha 与原生偏移一致。
- **exclusive**：每个独占组全员置真 → 只有组内最高优先级滑块 1；alpha 与单独开最高项一致。
- **preset_gating**：所有预设 + 所有开关全开 → 预设按 `preset_priority` 取最高者 1，其余预设 0，全部 gated 开关 0，全部独立材质开关 1；alpha 同步核对。
- **expand_equivalence**：每个预设的 `expand` 逐件组合的 alpha 与原生预设一致（即使驱动滑块被互斥规则简化，材质结果必须完全一致）。
- **operators**（加载磁盘上面板脚本并注册）：reset；每个独占组按顺序点击的互斥清零；每个预设的 `preset(preset_key)` 清空逐件+保留独立、预设下 gated 算子返回 CANCELLED、独立算子仍 FINISHED、`expand_preset` 分布正确且求值等价；`preset(preset_key="")` 全装保留独立；最终 reset 全关。
- **draw 桩**：用假 layout 走 `draw()`：全关按钮齐全且全装高亮；预设激活时 gated 按钮 `enabled=False`、独立按钮仍可用、展开按钮出现、预设高亮且全装不高亮；逐件自定义时全装不高亮且状态文案含 `status_custom`。

### 4.2 手工验收（每次新交付必做）

1. **真实窗口 + 面板**：按 SKILL.md Step 4 启动 Blender 窗口，打开侧栏并点击对应页签，截图。检查：页签中文显示、状态栏、整体形态 3 按钮（高亮）、服装/配饰/材质分组、底部重置按钮。
2. **真实点击**：
   - 点一个逐件开关（如「脱外衣」）：属性应变化；按钮高亮；视口模型外衣消失；状态变「逐件自定义」。
   - 点一个预设（如「轻装战衣」）：逐件开关清空并置灰；展开按钮出现；视口外观切到预设形态；状态为「轻装战衣（一键预设）」。
   - 点「透明水晶躯体」：即使在预设下也保持可用（`group.lock_in_preset=false`）。
   - 点「转为逐件调整」：预设高亮取消；对应逐件开关亮起；gated 按钮恢复可用；外观与预设一致。
   - 点「全部恢复默认」：所有开关关、状态回全装。
3. **迁移测试**：复制 `.blend + .cmd`（脚本模式还需面板脚本）以及说明到新目录（最好包含空格/中文/括号），运行 `.cmd`：窗口标题出现且 `.blend` 路径指向新目录；加载后按 N 能看到页签。关闭窗口即可（不保存）。参考实现 `scripts/test_launcher_relocation.py`（未随本仓库分发）。常驻插件模式下只需 `.blend + .cmd`，前提是本机 Blender 偏好已启用该插件。
4. **关掉/重开**：确认 `.blend` 单独复制到别处再打开，材质预览/渲染无丢贴图（打包校验已覆盖，但真实打开确认一次）。
5. **署名**：检查 `_说明.txt` 与 `.blend` 内「★使用说明」含 `docs.credits`。

## 5. 适配新模型的检查清单（复制型任务）

- [ ] 运行完整 `prepare`，查看 `inventory.json` 的 `stats.material_morphs > 0`；若为 0，此 Skill 不适用（换装可能不是材质表情）。
- [ ] 查看 `material_morphs[].offset_types`：`ADD` 与 `MULT`（MUL）均受支持；`MUL` 的 alpha 语义是「0=隐藏、1=不变、0.62=半透明」，按语义分类即可，其它未知类型才需停下扩展代码。
- [ ] 把所有 21 类（或 N 类）材质表情恰好归类：presets / toggles / ignore_morphs；无遗漏。
- [ ] 修正语义：预设 label/description、`preset_priority`、独立开关 `gated_by_presets=false`、互斥组高→低、`expand`。
- [ ] 重设 `project.*`（id、标题、页签、控制对象、基名、启动器/说明/预览文件名），避免与旧模型冲突。
- [ ] 摄影棚取景：优先 `"camera": {"auto": true, "yaw_deg": 9, "lens": 66, "resolution": [800, 1200]}`——`build_outfit_blend.py` 会按模型真实网格包围盒自动计算相机距离/目标与地面高度（`ground.z_offset` 默认 0.008），适配不同身高的模型；也可手写 `location/target/lens` 与 `ground.z`。
- [ ] 更新 `ui.*` 中文文案与 `docs.credits/extra_notes`。
- [ ] `build` → 78/相似量级验收全 PASS。
- [ ] 至少跑一次真实 GUI 与目录迁移测试；截图/日志留作证据。
- [ ] 复用时保持 `scripts/` 与 `assets/templates/pmx_outfit_panel.py` 同目录结构；只复制输出目录的 4 个交付文件给最终用户即可。

## 5.5 多模型批量处理（同目录一批相似 PMX 包）

1. 先做只读盘点（zip 清单 / PMX 头 / 材质表情与偏移类型 / readme 署名），确认所有包「单 PMX + 贴图 + 材质表情」；结果写入 `survey.json`。
2. 写一个批量配置库（统一 `project/ui/groups/studio` 模板；`camera.auto=true`）与逐模型配置 `configs/<slug>.json`；跑覆盖校验（toggles+presets+ignore 必须等于模型全部材质表情，不重不漏）。
3. 批量 `prepare`（每模型独立 work 目录）→ 批量 `build + validate`（单模型失败不阻塞整批，日志与结果 JSON 落盘）→ 按需 `render_preview` 生成默认全装预览。
4. 每模型交付目录统一含：`.blend`、`pmx_outfit_panel.py`、启动器 `.cmd`、说明 `.txt`、预览 `.png`、`outfit_config.json`；顶层写汇总报告（逐模型开关数/互斥组/忽略项/验收通过数/异常记录）。
5. 异常处理要点：MUL 首次验收常见「期望值过滤掉 Alpha2=0」的误判；自动取景用 0.5–99.5 百分位求值包围盒避免离群顶点拉远镜头；重复构建时就地覆盖输出文件，不整目录删除。
6. 参考实现（未随本仓库分发）：`ram_survey.py`、`ram_make_configs.py`、`ram_config_lib.py`、`ram_prepare_all.py`、`ram_outfit_batch.py`、`ram_report.py`（2026-12-19 在 11 个模型上实测：440 项验收全 PASS）。

## 6. 常见修改场景

| 需求 | 改哪里 |
|---|---|
| 新增/删除一键预设 | `outfit_config.json` 的 `presets`、`preset_priority`，必要时把对应 key 从 `toggles` 挪到 `presets` 或反向。改完重新 `build`。 |
| 改互斥优先级 | `exclusive_groups` 内调整顺序（高→低）；重新 `build` 并用 `draft_notes`/验收确认。 |
| 增加第 3 个独立材质开关 | 把 toggle 的 `gated_by_presets` 设 `false`、移到 `material` 组；确保不在 `exclusive_groups`。 |
| 原生缺少换装表情但部件独立可隐藏 | 给 toggle 加 `derived: {"offset_type": "MULT", "materials": [...]}`，重建并逐项渲染确认无缺肢；把“部件与底模共用不可拆”的项写入 `docs.extra_notes`。 |
| 改面板分组/标题/图标 | `groups` 与 `toggles[].group`；图标先用合法名（`build` 会校验）。 |
| 关闭摄影棚/预览 | `studio.enabled=false`；不传 `--preview`。 |
| 想用 ASCII 面板名/启动器 | `project.panel_script_name = "pmx_outfit_panel.py"`、`launcher_name = "start_outfit.cmd"`、`readme_name="README.txt"`；`--launcher-encoding ascii`。 |
| 交付目录只放一个 .blend 且想免写死文件名 | `build --wildcard-blend`；否则默认精确匹配 `output_basename + ".blend"`。 |
| 修改/升级 Blender 版本 | 先跑完整 `prepare/build/validate` + 真窗口测试；更新 SKILL.md 的实测基线。 |
