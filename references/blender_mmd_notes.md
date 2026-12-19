# Blender 4.2 LTS + mmd_tools 技术笔记与已知限制

## 1. 实测环境与基线（2026-12-19）

| 项 | 值 |
|---|---|
| OS | Windows（中文，命令提示符活动代码页 CP936） |
| Blender | 4.2.21 LTS（`C:\Program Files\Blender Foundation\Blender 4.2\blender.exe`） |
| mmd_tools | 4.5.11，扩展 id `bl_ext.blender_org.mmd_tools`，位于 `%APPDATA%\Blender Foundation\Blender\4.2\extensions\blender_org\mmd_tools` |
| Python（编排器/生成器） | 3.13.14，仅标准库 |
| 测试模型 | 示例模型（PMX，1 个 33.7MB 主文件 + 21 张 tex） |
| 模型数据 | 269,634 顶点 / 334,524 面 / 38 材质槽（主网格）/ 608 骨骼 / 375 刚体 / 490 关节 / 118 顶点表情 / 21 材质表情 |
| 导入耗时 | 约 12.9 s（另加 Blender 启动约 2–3 s） |
| 成品 `.blend` | 约 294.95–294.99 MB（含打包贴图、物理数据、摄影棚；Blender 压缩保存） |
| Eevee 渲染 800×1200 | 冷启动首张约 11 s（着色器编译），进程内后续每张约 0.9 s；32 samples |
| 自动验收 | 78 项，全 PASS（21 单项 + 4 独占组 + 预设门控 + 2 展开展开等价 + 算子 + draw 桩） |

> 该模型最重的材质是 `天翼水晶高跟鞋`（约 21.4 万面、Alpha 贴图），几乎所有面数都在这里；预览/渲染偏慢主要来自它。

## 2. mmd_tools 导入与绑定行为

- **扩展在 factory reset 后失效**：`bpy.ops.wm.read_factory_settings(use_empty=True)` 会卸载扩展。脚本必须在之后调用 `addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=True)`；若找不到，再尝试 `mmd_tools` / `blender_mmd_tools` 及 `addon_utils.modules()` 中名称含 `mmd_tools` 的模块。
- **BIND 前提**：`bpy.ops.mmd_tools.morph_slider_setup(type="BIND")` 依赖活动对象能解析到 MMD 根对象（`FnModel.find_root_object(active_object)`）。应先把根对象设为活动/选中。BIND 结果：
  - 生成 `.placeholder`（0 顶点 mesh，挂在根对象下）和 `.dummy_armature`；
  - `.placeholder` 的形态键 = `Basis` + 全部 vertex/bone/uv/material/group 表情（示例模型：1+118+21=140；不含 Basis 为 139）；
  - 给占位对象各表情形态键写入驱动器：顶点表情→对应网格 shape key；材质表情→各材质的 morph 节点组输入 `Fac`；
  - 材质节点图被改写：`mmd_shader` 的输入链前插入一串 `MMDMorphAdd`（组节点 `MMDMorphAdd`），`Alpha2` 是偏移 alpha，`Fac` 是滑块值；示例模型共 51 个材质节点驱动器（示例模型的 `mmd_edge.*` 材质不存在，所以只有主材质）。
- **材质显隐公式（ADD）**：`Alpha_out = clamp(Alpha_in + Σ Fac_i × Alpha2_i, 0, 1)`。例如 `白紫战斗披风外衣` 原 alpha=1，脱外衣 morph 的 `Alpha2=-1`，Fac=1 时输出 0；`外衣背领变体` 基础 alpha=0，切换背领外衣给 +1 → 1；`素体裸手` 基础 0，脱长袖换裸手给 +1 → 1；`透明水晶躯体` 给 −0.45，素体躯干 1→0.55（裸手基础 0 时 −0.45 被 clamp 0，单独开透明不会露出裸手）。
- **MUL（乘算）公式**：`Alpha_out = Alpha_in × (Fac × Alpha2 + (1 − Fac))`。`Alpha2=0` 且 Fac=1 时整条材质 alpha→0（隐藏）；`Alpha2=1` 不变；`Alpha2=0.62` 变半透明。mmd_tools 对每个材质构建的节点链是「全部 MUL（`MMDMorphMul`）在前、全部 ADD（`MMDMorphAdd`）在后」，同一 morph 可对不同材质分别用 MUL 与 ADD。验收脚本 `actual_state()` 沿 `mmd_shader.Alpha ← mmd_bind.Alpha1` 链接回溯得到真实顺序，`expected_alphas()` 按同一顺序先 MUL 后 ADD 计算。
- **负 alpha 输入**：同时叠加互斥项可能给 Alpha 2 以下负值；着色器阶段会被钳制，视觉等价，但驱动器层面应通过互斥优先级避免重复扣减（本流水线已做）。
- **`.placeholder` 可隐藏**：`ph.hide_viewport=True; ph.hide_render=True` 后，形态键与驱动器仍会被 depsgraph 求值（验收 78 项通过可证）。`.dummy_armature` 同理隐藏。

## 3. 本次踩过的坑（复用必看）

1. **算子改了属性，但驱动器不重算**：直接 `ctrl[key]=True` 后只 `view_layer.update()` 不够；需要 `ctrl.update_tag(refresh={"OBJECT"})` 再 `view_layer.update()`。最初版本漏掉 `update_tag`，数据层测试（测试脚本自己 update_tag）全过，但真实 GUI 点按钮只变属性、模型外观与占位对象不变。已固化在 `pmx_outfit_panel.refresh()`。
2. **`read_factory_settings` 后算子找不到**：报 `Calling operator "bpy.ops.mmd_tools.import_model" error, could not be found`。处理见 §2。
3. **`kb.id_data.animation_data` vs 对象 animation_data**：形态键驱动器挂在 `Key` 数据块（`ph.data.shape_keys.animation_data.drivers`），不是 Object 的 `ph.animation_data`。验收脚本最初查错对象导致 77/78；修正为 `ph.data.shape_keys.animation_data` 后 78/78。
4. **`Region.active_panel_category` 只读**：不能通过 Python 直接切 N 面板页签；真实 GUI 截屏测试需模拟鼠标点击页签（Win32 `mouse_event` 或向窗口客户区 `PostMessageW`）。`SpaceView3D.show_region_ui` 可直接置 True 打开侧栏。
5. **`mouse_event` 在某些坐标不触发按钮**：示例模型面板的「轻装战衣」按钮坐标在 1500×950 下约 (1016, 269) 客户区像素，用 `PostMessageW(hwnd, WM_MOUSEMOVE/WM_LBUTTONDOWN/WM_LBUTTONUP, lParam=(y<<16)|x)` 稳定生效（`mouse_event` 可能受 DPI/焦点影响）。GUI 脚本要 `ClientToScreen` + 置前台 + 等待 0.25s；点击后等 ≥3s 让面板刷新/模型材质编译。
6. **VSCode 等其它程序抢占鼠标**：模拟点击时需 `ShowWindow(SW_RESTORE)` + `SetForegroundWindow`，且窗口位置固定（本 Skill 用 `--window-geometry 40 40 1500 950`）；截图用 `bpy.ops.screen.screenshot(filepath=...)` 只截 Blender 客户区，避免截到用户桌面隐私内容。
7. **视口默认太乱**：刚导入的 blend 有 375 刚体 + 490 关节 + 608 骨骼显示，且默认 Solid/透视视角；直接打开几乎看不到模型。必须执行 `finalize_viewport.py`：隐藏全物理集合（所有对象 `mmd_type` 属于 `RIGID_BODY/JOINT` 的 collection）、隐藏骨架对象（保留 Armature modifier）、Layout 3D 视图 MATERIAL + scene lights/world + 关闭 overlay + 相机视角。整理后真实 GUI 截图干净、首屏即模型。
8. **Text Editor 脚本不会自动运行**：`AUTOEXEC=False`（用户偏好）；因此内嵌的 `pmx_outfit_panel.py` 不能靠 `use_module=True` 自动加载，也不能改用户偏好。启动器用 `--python` 临时加载最稳。`bpy.data.texts` 中保留 `use_module=False`。
9. **面板高度与滚动**：面板在预设激活时会多出锁定框+展开按钮，侧栏不够高时底部重置按钮或提示需要滚动（正常）。初始版本 `row_scale=1.2` 时连重置按钮都被裁；收紧到 `row_scale=1.06`、`preset_row_scale=1.25` 后默认高度可完整显示重置按钮；更长内容（如预设锁定态）仍可滚动查看。
10. **中文路径/编码**：`.cmd` 在中文 Windows 默认按 CP936 解码；`make_launcher.py --launcher-encoding gbk`。批处理中把含括号的 `%~dp0` 放在 `if (...)` 块里展开会触发解析错误，所以模板用 `set "HERE=%~dp0"` + `goto` 标签。
11. **`render_preview.py` 相机画幅**：Blender 相机默认 `sensor_fit='AUTO'`，竖幅（800×1200）时 36mm 传感器宽度作用在长边方向；示例模型高约 1.47m（含光环），使用 lens=66 + 距离约 3.55m 才完整收入头顶光环和双足（lens=80~92 会裁切）。不同模型必须试拍再定。

## 4. 启动器（`make_launcher.py`）行为

生成范式：

```bat
@echo off
setlocal EnableExtensions
set "HERE=%~dp0"
set "BLENDER=%OUTFIT_BLENDER%"
if not defined BLENDER if exist "<默认 Blender 路径>" set "BLENDER=<默认 Blender 路径>"
if not defined BLENDER for /f "delims=" %%I in ('where blender.exe 2^>nul') do if not defined BLENDER set "BLENDER=%%I"
if not defined BLENDER goto :err_blender
if not exist "%HERE%<blend 名>" goto :err_blend
if not exist "%HERE%<面板名>" goto :err_panel
start "" /D "%HERE%" "%BLENDER%" "%HERE%<blend 名>" --python "%HERE%<面板名>"
exit /b 0
:err_blender
echo [ERROR] Blender 4.2 LTS was not found. ...
...
```

- `%OUTFIT_BLENDER%` 为空时 `set "BLENDER=%OUTFIT_BLENDER%"` 等于取消定义；后续两个 `if not defined` 依次回退默认路径与 PATH。
- **迁移要求**：`.blend`、`.cmd`、面板 `.py` 同目录；移动/改名整个文件夹、路径含空格中文括号 `()` 均可用（实测：`...\work\relocation test (搬家) 空格\子目录\`）。
- **`--wildcard-blend`**：不写死 `.blend` 名，用 `for %%F in ("%HERE%*.blend")` 取第一个；仅当该目录只有一个 `.blend`。默认（非 wildcard）更安全：写死 `output_basename.blend`，可与其他 `.blend` 共存（如桌面根目录）。
- 修改 `.blend` 或面板文件名 → 重新运行 `make_launcher.py`（或 `build`）；否则启动器 `err_blend/err_panel` 报错。
- 面板脚本在 `--python` 模式下从 .blend 文本块读取 `project.panel_category/panel_title` 后动态设置面板类属性；若安装为常驻插件，在启动空场景时无配置，页签回退默认 `换装` / `换装 Toggle`（功能仍读取打开文件的内嵌配置；安装插件需用户确认）。

## 5. 明确不支持 / 边界

- **MUL 类材质表情（已支持）**：`MMDMorphMul` 的 alpha 是乘法链 `A_in × (Fac × A2 + (1 − Fac))`，与 ADD 的线性链不同但共用同一 `Fac` 驱动；2026-12-19 已在纯 MUL 示例模型与 6 个 MUL/ADD 混合模型上验证（23–60 项验收全 PASS）。注意 `Alpha2 = 0` 才是"隐藏"，`Alpha2 = 1` 是"不变"；`import_pmx.py` 对 MUL 的等效 alpha 效果记为 `−(1 − Alpha2)` 仅供草稿参考。
- **混有 RGB/高光/贴图系数变化的材质表情**：驱动与验收只核对 `diffuse_color[3]` 的 alpha 效果，不校验颜色偏移。换装 morph 带 RGB 变化（如部分 MUL 换装）可正常纳入并随 Fac 生效；但**只改 RGB 不改 alpha** 的调色/发色 morph 应列入 `ignore_morphs`。
- **顶点/骨骼/UV 表情换装、物件级隐藏**：不覆盖。若模型同时有这些，把材质表情部分接入即可；其余可用 MMD 原生滑块/Shape Keys 手工处理。
- **Blender 4.3+/4.5 LTS**：未验证；`run_pipeline.py` 严格要求 `4.2.x`。`mmd_tools` 版本差异可能改变节点输入名/绑定行为，升级需重跑全部测试。
- **非 Windows 环境**：`make_launcher.py` 生成 `.cmd`；Linux/macOS 需手写 `--python` 启动命令，其余脚本理论可运行但未实测。
- **多个 PMX / 一个 PMX 多个 root**：`import_pmx.py` 对多 PMX 只取路径最短者并提示；多 root 直接报错。本流水线面向单模型。
- **重复材质/多网格**：`base_alpha` 按材质名去重；材质节点 eval 遍历所有以 `mmd_bind` 开头的 GROUP 节点。适用于 mmd_tools BIND 产生的结构；若模型由多个 mesh 组成，只要都在 `root.mmd_root` 下，驱动照常生成在 `.placeholder` 上；但对照表/alpha 校验只按材质名。
- **pytest/unittest**：未包含；`validate_outfit.py` 即验收器。修改脚本后先运行系统 `python -m py_compile`（仅语法）再用示例模型测试数据跑 `validate` 回归。
