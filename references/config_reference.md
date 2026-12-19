# outfit_config.json 字段与规则参考（schema_version = 1）

配置文件是流水线唯一的“模型语义输入”。脚本不硬编码任何名字；`inventory.json` 提供事实，`outfit_config.json` 提供决策。示例见 `assets/examples/sample_outfit.config.json`。

## 1. 顶层结构

```jsonc
{
  "schema_version": 1,
  "project": { ... },
  "ui": { ... },
  "groups": [ ... ],
  "presets": [ ... ],
  "preset_priority": [ "高优先级预设 key", "次高预设 key" ],
  "toggles": [ ... ],
  "exclusive_groups": [ [ "高优先级 key", "低优先级 key" ] ],
  "ignore_morphs": [ "不暴露的材质表情名" ],
  "studio": { ... },
  "preview_states": [ ... ],
  "docs": { "credits": [ ... ], "extra_notes": [ ... ] }
}
```

`schema_version` 必须为整数 `1`（其他值直接报错）。未知顶层字段允许存在（如自动草稿的 `draft_notes`），构建与面板会忽略。

## 2. 字段说明

### 2.1 project

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 建议 | 英文/数字 slug，用于摄影棚集合/对象前缀与报告标识 |
| `title` | 建议 | 人类可读标题，写入使用说明与报告 |
| `panel_title` | 是 | 侧栏面板标题（`bl_label`），如 `示例模型 · 换装` |
| `panel_category` | 是 | 侧栏竖排页签名称（`bl_category`），如 `示例换装`；用 --python 加载时生效 |
| `control_object` | 是 | 控制空物体名称；写入 `scene["pmx_outfit_control"]`；不得与 base blend 已有对象重名 |
| `output_basename` | 是 | 成品基名：`<output_basename>.blend` |
| `panel_script_name` | 是 | 复制到输出目录的面板文件名（建议保持 ASCII：`pmx_outfit_panel.py`） |
| `launcher_name` | 否 | 启动器文件名，默认 `启动换装.cmd` |
| `readme_name` | 否 | 说明文件名，默认 `<output_basename>_说明.txt` |
| `preview_name` | 否 | `.blend` 默认渲染输出名（仅摄影棚用） |

### 2.2 ui（文案与图标）

| 字段 | 默认 | 含义 |
|---|---|---|
| `full_button` / `full_icon` | `全装` / `LOOP_BACK` | 整体形态第一颗按钮（全装） |
| `status_full` / `status_custom` / `status_preset_suffix` | `原装全装` / `逐件自定义` / `（一键预设）` | 状态栏文案 |
| `independent_prefix` | ` ＋ ` | 独立材质开关开启时追加到状态后的分隔符（如 ` ＋ 透明水晶躯体`） |
| `preset_section_title` / `preset_section_icon` | `整体形态` / `OUTLINER_OB_GROUP_INSTANCE` | 预设区标题 |
| `preset_row_scale` | `1.25` | 预设按钮行高度系数 |
| `locked_box` / `locked_icon` | `预设模式：逐件开关已锁定` / `LOCKED` | 预设激活时提示框 |
| `expand_label` / `expand_icon` | `转为逐件调整` / `MODIFIER` | 展开按钮 |
| `reset_label` / `reset_icon` | `全部恢复默认` / `FILE_REFRESH` | 底部重置按钮（清空全部，含独立开关） |
| `row_scale` | `1.06` | 开关按钮默认高度系数 |
| `status_icon` / `tip_icon` / `locked_tip_icon` | `INFO` / `INFO` / `DOT` | 图标 |
| `tips` | 1 条提示 | 底部提示文字数组 |
| `locked_tip` | 文案 | 预设激活时追加提示，也用作「预设下点击被门控开关」的警告文案 |

所有图标必须是 Blender 4.2 合法图标 identifier；`build_outfit_blend.py` 会用 `UILayout.label` 的 icon 枚举校验并报错。

### 2.3 groups

```json
{"id": "clothing", "title": "服装（逐件开关）", "icon": "MOD_CLOTH", "columns": 2, "lock_in_preset": true, "row_scale": 1.06}
```

- `id`：唯一字符串；`toggles[].group` 必须引用它。
- `columns`：每行按钮数；1 或 2 最佳（奇数个时最后一行补空位保持半宽）。
- `lock_in_preset`：预设激活时整组置灰（被门控）。独立材质开关所在组应为 `false`。
- 组内按钮顺序 = `toggles[]` 在配置中的顺序（过滤出该组）。
- 未归类到任何 group 的 toggle 会被面板兜底放到「其他开关」组，但 `build` 会先报错要求修正 `group`。

### 2.4 presets / preset_priority

```json
{"key": "一键素体形态", "label": "素体形态", "icon": "USER", "expand": ["脱外衣", "..."], "description": "..."}
```

- `key`：**精确等于**原生材质表情名，不能重复，不能同时出现在 toggles / ignore_morphs。
- `label`：面板按钮文字；`icon`：按钮图标（`NONE` 允许）；`description`：写入属性描述、说明文档、对照表。
- `expand`：点「转为逐件调整」时依次点亮的逐件开关集合。**只能包含 `gated_by_presets=true` 的 toggle**，不得含独立材质开关或别的预设。可以为 `[]`（展开后变为全装）。
- `preset_priority`：数组，高→低优先级；必须与 `presets` 的 key 集合**完全一致**（排序不同）。缺省时按 `presets` 逆序并给出警告（需人工确认）。
- 面板按钮顺序 = `presets[]` 顺序；`preset_priority` 只影响同时为真时的驱动优先级与状态显示。

### 2.5 toggles

```json
{"key": "脱外衣", "label": "脱外衣", "group": "clothing", "icon": "NONE", "gated_by_presets": true, "description": "隐藏白紫战斗披风外衣"}
```

- `key`：精确等于原生材质表情名。
- `label`：按钮文字，缺省回落 key。
- `gated_by_presets`：默认 `true`。
  - `true`：受所有预设门控（任意预设开启时其滑块在驱动器里归零），面板在预设激活时按所在组 `lock_in_preset` 置灰，算子拒绝切换。
  - `false`：独立材质开关；驱动器表达式不含门控，预设下仍可切换；**不得**进入 `exclusive_groups`；通常放 `material` 组且 `lock_in_preset=false`。
- `description`：写入 `ctrl.id_properties_ui(key).description` 与说明/对照表。
- `derived`（可选，补建缺失的原生材质表情）：

```json
{"key": "脱袖套手套", "label": "脱·袖套手套", "group": "clothing", "gated_by_presets": true,
 "derived": {"offset_type": "MULT", "materials": ["手套·袖饰"]}}
```

  - 适用于 PMX 未提供材质表情、但用户需要切换的独立材质部件。`build` 会在 `BIND` 前把该声明写成真实的 `mmd_root.material_morphs` 条目，之后与原生表情完全同链路（派生形态键、材质节点驱动、验收公式一致）。
  - `offset_type`：`MULT`（默认，`MULT` 时 `alpha` 为目标乘数，默认 `0.0`=隐藏、`1.0`=不变）或 `ADD`（`alpha` 为加算偏移，默认 `-1.0`=隐藏）。
  - `materials: ["材质A", ...]` 或 `entries: [{"material": "材质A", "alpha": 0.0}]`；材质名必须存在于 blend。key 不得与原生表情重名；已存在且内容一致时幂等复用。
  - **安全前提**：只能用于独立部件材质；若材质同时承载肢体末端（手套含手/前臂、袜装含小腿/足、鞋含足）、躯干，隐藏会缺肢（模型变形），或底模自带遮挡占位，则不要暴露为开关，并把原因写入 `docs.extra_notes`。验证方法：逐项渲染并放大检查手/脚 + 对照身体材质包围盒（身体不含的肢体范围在哪个材质里）。

### 2.6 exclusive_groups

```json
[["切换背领外衣", "脱外衣"], ["脱上衣", "脱上衣袖子"], ["脱内层连体衣", "连体衣镂空"], ["去水晶枝条", "去腿部水晶"]]
```

- 每个内层数组是**高→低优先级**顺序，长度 ≥ 2。
- 语义：同一组内若多个布尔值同时为真，只有最高优先级成员在驱动器中生效（低优先级成员乘 `(1-更高成员布尔值)` 的连乘）。面板正常点击时，开启任一方会自动关闭同组其他成员。
- 每个 key 只能属于一个 `exclusive_groups` 成员；成员必须都是 `gated_by_presets=true` 的 toggle。
- 允许链式/多成员（如 `[A, B, C]` 表示 A > B > C）；自动草稿按「效果数量降序 + 文件顺序」排序，多成员或 `cross/equal` 关系必须人工复核。

### 2.7 ignore_morphs

列出不想暴露的材质表情（例如纯视觉滤镜、保留表情）。它们不生成属性/驱动器/按钮，但参与覆盖性校验，并计入对照表外。

### 2.8 studio / preview_states

`studio` 为 `build_outfit_blend.py` 的摄影棚参数（全部可选，缺省用默认值）：

```json
{
  "enabled": true,
  "camera": {"location": [0.57, -3.55, 0.86], "target": [0, 0, 0.78], "lens": 66, "resolution": [800, 1200], "samples": 32},
  "world": {"color": [0.14, 0.15, 0.18], "strength": 0.45},
  "ground": {"color": [0.095, 0.105, 0.125], "roughness": 0.72, "z": -0.008},
  "lights": [{"name": "主光", "location": [1.7, -2.6, 2.5], "energy": 240, "size": 2.2, "color": [1, 0.97, 0.94], "target": [0, 0, 0.85]}],
  "view_transform": "Standard", "look": "None"
}
```

- 相机 `sensor_fit` 保持默认 `AUTO`；竖幅 2:3 时 36mm 传感器宽度作用在长边，`lens=66`、距离约 3.55m 可完整收入示例模型的光环与双足；换模型后若构图过紧/过松，调 `lens`（数值越小越广）与 `camera.location/target`。
- 地面对象/相机/灯/世界命名带 `project.id` 前缀，避免与模型重名。
- `enabled: false` 时不建摄影棚，`render_preview.py` 将不可用（除非自带相机）。

`preview_states`：`[{"name": "全装", "file": "state_full.png", "on": []}, {"name": "轻装", "file": "state_preset_1.png", "on": ["一键轻装战衣"]}]`；`on` 是直接置真的属性 key 数组（不经过互斥/门控 UI 逻辑，仅用于展示；不要在 on 里同时列互斥双方，否则由驱动优先级兜底）。输出到 `<work>/previews/<file>`。

### 2.9 docs

- `credits`：字符串数组，写入 `.blend` 的「★使用说明」与 `_说明.txt`（署名与版权规约）。
- `extra_notes`：模型特有注意点（原生行为怪癖、材质特性等），写入两处说明。

## 3. 校验规则（`build_outfit_blend.py` 构建前检查，任一失败即退出）

1. `schema_version == 1`；project 必填字段非空。
2. presets / toggles / ignore_morphs 内 key 非空且各自不重复；三者两两不相交。
3. 三个列表的 key 并集 == 模型原生 `material_morphs` 集合 + `derived` 声明的 key（不允许引用不存在的 key；原生表情不允许遗漏；`derived` key 不得与原生重名；`derived` 材质必须存在且不列入 `ignore_morphs`）。
4. 被使用的 presets/toggles 的 `offset_type` 只允许 `ADD` 与 `MULT`（MUL 乘算已支持）；出现其它类型即报错（可改入 ignore_morphs）。
5. 每个 preset 有 `label`；`expand` 的每一项都必须是 toggles 中的 key 且 `gated_by_presets` 不为 false。
6. `preset_priority` 为空则警告并按 presets 逆序；非空则集合必须与 presets key 集合一致。
7. groups.id 不重复；每个 toggle 的 `group` 必须在 groups 中；toggle/preset/group/ui 里的 icon 必须为合法 Blender 4.2 图标。
8. `exclusive_groups` 每项长度 ≥ 2；成员都是 toggles 中的 key 且 `gated_by_presets=true`；一个 key 只能出现一次。
9. `control_object` 名不能已在 base blend 中存在。

## 4. 自动草稿（`generate_config.py`）规则与局限

输入 `inventory.json` 与可选 `readme`：

| 步骤 | 规则 | 局限/需人工确认 |
|---|---|---|
| 预设识别 | 名称匹配正则 `(一键|预设|全套|preset)`（不区分大小写） | 其它命名习惯（如“全脱/All Off”）识别不到，需手动改 `presets` |
| label | 以 `一键` 开头且长度>2 则去掉前缀 | 其它命名规则需手改 |
| 独立材质识别 | `only_alpha=true` 且存在非 ±1 的 alpha 偏移（差值 >0.05），如 −0.45/−0.5 | 若半透明是 −1 抵消式，或同时改 RGB，则不会被识别；需手动 `gated_by_presets=false` |
| 逐件开关 | 剩下的全部 | — |
| 互斥组 | 读取 `overlap_candidates`（两两共享同一材质的同号 alpha 偏移），取逐件开关之间的连通分量，按「效果条数降序、文件顺序」排优先级 | 仅按“效果数量”粗略判优先级；`cross/equal` 会写入 warning；3 成员以上需复核 |
| expand | 被预设覆盖的逐件开关（同材质同号且绝对值 ≤ 预设）中，剔除「同独占组更高优先级成员也在覆盖集」的项 → 最小等价集合 | 依赖互斥组判断；若互斥组配得不对，expand 可能保留冗余项（alpha 校验仍可能通过，但展开后按钮会多亮几个，语义不干净） |
| 描述 | 解析 readme 行 `^\s*\d+[\.、．]\s*(.+?)\s*[:：]\s*(.+)$`，按名称匹配 | 其它格式解析不到则写默认描述；不影响功能 |
| preset_priority | 默认 `reversed(预设 UI 顺序)`（更“彻底”的通常列在后面） | 必须人工确认；同时为真时应让谁生效 |
| groups | 仅 `main`（全部逐件，2 列，锁定）+ `material`（独立材质，1 列，不锁定） | 手动按服装/配饰/其它拆组并改标题与图标 |

草稿里的 `draft_notes` 会汇总上述推断结果 + 来自 inventory 的 warning + 待核对清单。定稿时可删除 `draft_notes`。

## 5. 驱动表达式生成规则（`build_driver_expressions`）

变量名按 `presets[] + toggles[]` 顺序分配为 `v0, v1, …`；每个变量通过 `SINGLE_PROP` 指向控制空物体 `["key"]`。

```
preset_priority = [p0, p1, ..., pn-1]          # 高→低
gate = (1-p0) * (1-p1) * ... * (1-pn-1)        # 无预设时为 "1"（不乘）

eff(preset_i) = x_i * (1-p0) * ... * (1-p_{i-1})
eff(toggle)   = [gate *] x_t * (1-h1) * ...     # h* 为同独占组中排在它前面的更高优先级成员
```

示例（示例模型定稿配置实际生成；变量编号按 `presets[] + toggles[]` 顺序：v0=一键轻装战衣，v1=一键素体形态，v2=脱外衣，v3=切换背领外衣，v4=脱内裙，v5=脱上衣，v6=脱上衣袖子，v7=连体衣镂空，v8=脱内层连体衣，v9=脱长袖换裸手，v10=脱天翼高跟鞋，v11..v17=配饰，v18=去水晶枝条，v19=去腿部水晶，v20=透明水晶躯体）：

```
一键素体形态  = v1
一键轻装战衣  = v0*(1-v1)
脱外衣        = (1-v1)*(1-v0)*(v2*(1-v3))     # gate * 脱外衣 * (1-背领变体)
切换背领外衣  = (1-v1)*(1-v0)*v3
脱上衣        = (1-v1)*(1-v0)*v5
脱上衣袖子    = (1-v1)*(1-v0)*(v6*(1-v5))     # gate * 袖子 * (1-脱上衣)
连体衣镂空    = (1-v1)*(1-v0)*(v7*(1-v8))
脱内层连体衣  = (1-v1)*(1-v0)*v8
去水晶枝条    = (1-v1)*(1-v0)*v18
去腿部水晶    = (1-v1)*(1-v0)*(v19*(1-v18))
透明水晶躯体  = v20                            # 独立材质开关：无 gate、无独占因子
```

注意：不同配置的变量编号会变化；以 `<work>/manifest.json` 的 `var_names` 与 `expressions` 为准。

## 6. 最小合法配置骨架

```json
{
  "schema_version": 1,
  "project": {
    "id": "demo", "title": "Demo", "panel_title": "Demo 换装", "panel_category": "换装",
    "control_object": "换装控制", "output_basename": "demo_outfit",
    "panel_script_name": "pmx_outfit_panel.py", "launcher_name": "启动换装.cmd",
    "readme_name": "demo_outfit_说明.txt", "preview_name": "demo_outfit_界面预览.png"
  },
  "ui": {"full_button": "全装", "status_full": "原装全装", "status_custom": "逐件自定义", "status_preset_suffix": "（一键预设）", "tips": ["提示：按 N 可收起侧栏。"]},
  "groups": [{"id": "main", "title": "开关", "icon": "MOD_CLOTH", "columns": 2, "lock_in_preset": true}],
  "presets": [],
  "preset_priority": [],
  "toggles": [
    {"key": "原生材质表情A", "label": "表情A", "group": "main", "gated_by_presets": true, "description": "..."},
    {"key": "原生材质表情B", "label": "表情B", "group": "main", "gated_by_presets": true, "description": "..."}
  ],
  "exclusive_groups": [],
  "ignore_morphs": [],
  "studio": {"enabled": false},
  "preview_states": []
}
```
