# -*- coding: utf-8 -*-
"""
pmx_outfit_panel.py — 通用 PMX 材质换装 Toggle 面板（Blender 4.2 LTS）

完全由 .blend 内嵌的 `pmx_outfit_config.json` 驱动，不硬编码任何角色名/表情名：
  · 控制对象：场景自定义属性 pmx_outfit_control 指向的空物体（上面存着各开关的布尔自定义属性）
  · 配置文本：pmx_outfit_config.json（或场景自定义属性 pmx_outfit_config_text 指定的文本块名）

使用方式（任选其一）：
  1. 常驻插件：把本文件放到 Blender 用户目录的 scripts/addons/ 下并启用（只需一次）。
     启动时打开任意 .blend 都会自动加载；打开带配置的 .blend 后，
     侧栏页签与面板标题会自动切换为该配置里的 panel_category / panel_title
     （由 load_post 处理器同步，无需再传 --python）。
  2. 脚本直载：blender.exe "xxx.blend" --python "pmx_outfit_panel.py"
     面板分类与标题会从 .blend 内嵌配置读取，退出即失效。
  3. 从 Blender 文本编辑器运行内嵌副本（每次重启后需点一次 ▶）。

注意：同一会话里不要同时用常驻插件和 --python 直载同一面板，二选一。

算子（供其它脚本/测试调用）：
  bpy.ops.pmx_outfit.toggle(key="...")
  bpy.ops.pmx_outfit.preset(preset_key="")        # 空字符串 = 全装（清空预设与被门控开关，保留独立开关）
  bpy.ops.pmx_outfit.expand_preset()              # 把当前激活预设展开为逐件开关
  bpy.ops.pmx_outfit.reset()                      # 全部关闭（含独立材质开关）
"""
import json

import bpy
from bpy.app.handlers import persistent

bl_info = {
    "name": "PMX Outfit Toggle (config-driven)",
    "author": "pmx-outfit-toggle skill",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar (N) > 换装",
    "description": "Config-driven toggle panel for PMX material-morph outfits",
    "category": "3D View",
}

DEFAULT_CONFIG_TEXT = "pmx_outfit_config.json"
CTRL_SCENE_KEY = "pmx_outfit_control"
DEFAULT_CATEGORY = "换装"
DEFAULT_PANEL_TITLE = "换装 Toggle"


# ---------------------------------------------------------------------------
# 配置与状态辅助
# ---------------------------------------------------------------------------
def load_config():
    """读取 .blend 内嵌配置；失败返回 None。"""
    scene = getattr(bpy.context, "scene", None)
    text_name = DEFAULT_CONFIG_TEXT
    if scene is not None:
        text_name = scene.get("pmx_outfit_config_text", DEFAULT_CONFIG_TEXT)
    txt = bpy.data.texts.get(text_name)
    if txt is None:
        return None
    try:
        cfg = json.loads(txt.as_string())
    except Exception:
        return None
    if not isinstance(cfg, dict):
        return None
    return cfg


def toggles_of(config):
    return list(config.get("toggles", []))


def toggle_map(config):
    return {t["key"]: t for t in toggles_of(config)}


def preset_map(config):
    return {p["key"]: p for p in config.get("presets", [])}


def preset_priority(config):
    """返回预设 key 列表（高优先级在前）。"""
    presets = config.get("presets", [])
    keys = [p["key"] for p in presets]
    prio = [k for k in config.get("preset_priority", []) if k in keys]
    for k in keys:
        if k not in prio:
            prio.append(k)
    return prio


def all_prop_keys(config):
    return [p["key"] for p in config.get("presets", [])] + [t["key"] for t in toggles_of(config)]


def is_gated(toggle):
    return bool(toggle.get("gated_by_presets", True))


def get_controller(scene, config):
    scene = scene or bpy.context.scene
    name = scene.get(CTRL_SCENE_KEY)
    ctrl = bpy.data.objects.get(name) if name else None
    if ctrl is not None:
        return ctrl
    # 兜底：找带全部开关属性的空物体
    keys = set(all_prop_keys(config))
    for obj in bpy.data.objects:
        if obj.type == "EMPTY" and keys.issubset(set(k for k in obj.keys() if not k.startswith("_"))):
            return obj
    return ctrl


def active_preset(ctrl, config):
    for key in preset_priority(config):
        if bool(ctrl.get(key, False)):
            return key
    return None


def is_full_state(ctrl, config):
    if active_preset(ctrl, config) is not None:
        return False
    return not any(bool(ctrl.get(t["key"], False)) for t in toggles_of(config) if is_gated(t))


def status_text(ctrl, config):
    ui = config.get("ui", {})
    pmap = preset_map(config)
    active = active_preset(ctrl, config)
    if active is not None:
        text = "当前形态：" + pmap[active].get("label", active) + ui.get("status_preset_suffix", "（一键预设）")
    elif any(bool(ctrl.get(t["key"], False)) for t in toggles_of(config) if is_gated(t)):
        text = "当前形态：" + ui.get("status_custom", "逐件自定义")
    else:
        text = "当前形态：" + ui.get("status_full", "原装全装")
    indep_on = [t.get("label", t["key"]) for t in toggles_of(config) if not is_gated(t) and bool(ctrl.get(t["key"], False))]
    if indep_on:
        text += ui.get("independent_prefix", " ＋ ") + "、".join(indep_on)
    return text


def exclusive_others(config, key):
    others = []
    for group in config.get("exclusive_groups", []):
        if key in group:
            for m in group:
                if m != key and m not in others:
                    others.append(m)
    return others


def refresh(context, ctrl):
    """先 update_tag 再刷新依赖图，否则自定义属性变化不会触发驱动器重算。"""
    try:
        ctrl.update_tag(refresh={"OBJECT"})
    except Exception:
        ctrl.update_tag()
    try:
        context.view_layer.update()
    except Exception:
        pass
    screen = getattr(context, "screen", None)
    if screen is not None:
        for area in screen.areas:
            area.tag_redraw()


# ---------------------------------------------------------------------------
# 算子
# ---------------------------------------------------------------------------
class PMXOUTFIT_OT_toggle(bpy.types.Operator):
    bl_idname = "pmx_outfit.toggle"
    bl_label = "切换换装项"
    bl_description = "切换该换装项的开 / 关状态"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="换装项", default="")

    def execute(self, context):
        config = load_config()
        if config is None:
            self.report({"ERROR"}, "未找到换装配置文本")
            return {"CANCELLED"}
        ctrl = get_controller(context.scene, config)
        tmap = toggle_map(config)
        key = self.key
        if ctrl is None or key not in tmap:
            self.report({"ERROR"}, "未找到控制物体或换装项无效")
            return {"CANCELLED"}
        toggle = tmap[key]
        if not is_gated(toggle):
            ctrl[key] = not bool(ctrl.get(key, False))
            refresh(context, ctrl)
            return {"FINISHED"}
        if active_preset(ctrl, config) is not None:
            self.report({"WARNING"}, config.get("ui", {}).get("locked_tip", "当前为预设形态，请先转为逐件调整"))
            return {"CANCELLED"}
        new_value = not bool(ctrl.get(key, False))
        ctrl[key] = new_value
        if new_value:
            for other in exclusive_others(config, key):
                if other in tmap or other in preset_map(config):
                    ctrl[other] = False
        refresh(context, ctrl)
        return {"FINISHED"}


class PMXOUTFIT_OT_preset(bpy.types.Operator):
    bl_idname = "pmx_outfit.preset"
    bl_label = "切换整体形态"
    bl_description = "切换整体形态（清空预设与被门控的逐件开关，保留独立材质开关）"
    bl_options = {"REGISTER", "UNDO"}

    preset_key: bpy.props.StringProperty(name="预设 Key（空=全装）", default="")

    def execute(self, context):
        config = load_config()
        if config is None:
            self.report({"ERROR"}, "未找到换装配置文本")
            return {"CANCELLED"}
        ctrl = get_controller(context.scene, config)
        if ctrl is None:
            self.report({"ERROR"}, "未找到控制物体")
            return {"CANCELLED"}
        key = self.preset_key
        if key and key not in preset_map(config):
            self.report({"ERROR"}, f"未知预设：{key}")
            return {"CANCELLED"}
        for p in config.get("presets", []):
            ctrl[p["key"]] = False
        for t in toggles_of(config):
            if is_gated(t):
                ctrl[t["key"]] = False
        if key:
            ctrl[key] = True
        refresh(context, ctrl)
        return {"FINISHED"}


class PMXOUTFIT_OT_expand_preset(bpy.types.Operator):
    bl_idname = "pmx_outfit.expand_preset"
    bl_label = "转为逐件调整"
    bl_description = "把当前预设展开为对应的逐件开关，随后可继续单独微调"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        config = load_config()
        if config is None:
            return {"CANCELLED"}
        ctrl = get_controller(context.scene, config)
        if ctrl is None:
            return {"CANCELLED"}
        active = active_preset(ctrl, config)
        if active is None:
            return {"CANCELLED"}
        expand = preset_map(config).get(active, {}).get("expand", [])
        tmap = toggle_map(config)
        for p in config.get("presets", []):
            ctrl[p["key"]] = False
        for t in toggles_of(config):
            if is_gated(t):
                ctrl[t["key"]] = False
        for key in expand:
            if key in tmap:
                ctrl[key] = True
        refresh(context, ctrl)
        return {"FINISHED"}


class PMXOUTFIT_OT_reset(bpy.types.Operator):
    bl_idname = "pmx_outfit.reset"
    bl_label = "全部恢复默认"
    bl_description = "关闭全部换装开关与独立材质开关，回到初始状态"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        config = load_config()
        if config is None:
            return {"CANCELLED"}
        ctrl = get_controller(context.scene, config)
        if ctrl is None:
            return {"CANCELLED"}
        for key in all_prop_keys(config):
            ctrl[key] = False
        refresh(context, ctrl)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# 面板
# ---------------------------------------------------------------------------
class PMXOUTFIT_PT_panel(bpy.types.Panel):
    bl_idname = "PMXOUTFIT_PT_panel"
    bl_label = "换装 Toggle"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "换装"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = False
        config = load_config()
        if config is None:
            box = layout.box()
            box.label(text="未找到换装配置文本", icon="ERROR")
            box.label(text="需要内嵌 pmx_outfit_config.json")
            return
        ui = config.get("ui", {})
        ctrl = get_controller(context.scene, config)
        if ctrl is None:
            box = layout.box()
            box.label(text="未找到换装控制空物体", icon="ERROR")
            box.label(text="请确认打开的是配套 .blend 文件")
            return
        active = active_preset(ctrl, config)

        # 状态栏
        box = layout.box()
        box.column(align=True).label(text=status_text(ctrl, config), icon=ui.get("status_icon", "INFO"))

        # 整体形态：全装 + 各预设（三选一 / 多选一）
        layout.label(text=ui.get("preset_section_title", "整体形态"), icon=ui.get("preset_section_icon", "OUTLINER_OB_GROUP_INSTANCE"))
        row = layout.row(align=True)
        row.scale_y = float(ui.get("preset_row_scale", 1.25))
        op = row.operator("pmx_outfit.preset", text=ui.get("full_button", "全装"), icon=ui.get("full_icon", "LOOP_BACK"), depress=is_full_state(ctrl, config))
        op.preset_key = ""
        for p in config.get("presets", []):
            op = row.operator(
                "pmx_outfit.preset",
                text=p.get("label", p["key"]),
                icon=p.get("icon", "NONE"),
                depress=(active == p["key"]),
            )
            op.preset_key = p["key"]

        if active is not None:
            box = layout.box()
            col = box.column(align=True)
            col.label(text=ui.get("locked_box", "预设模式：逐件开关已锁定"), icon=ui.get("locked_icon", "LOCKED"))
            col.operator("pmx_outfit.expand_preset", text=ui.get("expand_label", "转为逐件调整"), icon=ui.get("expand_icon", "MODIFIER"))

        # 分组开关
        toggles = toggles_of(config)
        group_ids = [g.get("id") for g in config.get("groups", [])]
        # 未归入 groups 的开关兜底放入末尾的 other 组，避免静默丢失
        extra = [t for t in toggles if t.get("group") not in group_ids]
        groups = list(config.get("groups", []))
        if extra:
            groups.append({"id": "__other__", "title": "其他开关", "icon": "NONE", "columns": 2, "lock_in_preset": True})
        for group in groups:
            gid = group.get("id")
            items = extra if gid == "__other__" else [t for t in toggles if t.get("group") == gid]
            if not items:
                continue
            layout.label(text=group.get("title", str(gid)), icon=group.get("icon", "NONE"))
            col = layout.column(align=True)
            locked = bool(group.get("lock_in_preset", True)) and active is not None
            col.enabled = not locked
            col.scale_y = float(group.get("row_scale", ui.get("row_scale", 1.06)))
            cols = max(1, int(group.get("columns", 1)))
            for i in range(0, len(items), cols):
                row = col.row(align=True)
                chunk = items[i:i + cols]
                for item in chunk:
                    op = row.operator(
                        "pmx_outfit.toggle",
                        text=item.get("label", item["key"]),
                        icon=item.get("icon", "NONE"),
                        depress=bool(ctrl.get(item["key"], False)),
                    )
                    op.key = item["key"]
                for _ in range(cols - len(chunk)):
                    row.label(text="")

        # 底部
        layout.separator()
        row = layout.row(align=True)
        row.scale_y = 1.15
        row.operator("pmx_outfit.reset", text=ui.get("reset_label", "全部恢复默认"), icon=ui.get("reset_icon", "FILE_REFRESH"))
        col = layout.column(align=True)
        for tip in ui.get("tips", []):
            col.label(text=tip, icon=ui.get("tip_icon", "INFO"))
        if active is not None and ui.get("locked_tip"):
            col.label(text=ui["locked_tip"], icon=ui.get("locked_tip_icon", "DOT"))


CLASSES = (
    PMXOUTFIT_OT_toggle,
    PMXOUTFIT_OT_preset,
    PMXOUTFIT_OT_expand_preset,
    PMXOUTFIT_OT_reset,
    PMXOUTFIT_PT_panel,
)


def _desired_identity(cfg):
    """返回 (页签分类, 面板标题)：有配置用配置，无配置回退默认值。"""
    project = cfg.get("project", {}) if isinstance(cfg, dict) else {}
    cat = project.get("panel_category") or DEFAULT_CATEGORY
    title = project.get("panel_title") or DEFAULT_PANEL_TITLE
    return cat, title


def _sync_panel_identity():
    """按当前 .blend 内嵌配置刷新面板页签/标题；有变化时重注册面板类。

    Blender 的 Panel.bl_category / bl_label 在注册时确定，运行时想切换只能
    unregister -> 改类属性 -> register。返回 True 表示实际发生了切换。
    """
    try:
        cfg = load_config()
    except Exception:
        cfg = None
    cat, title = _desired_identity(cfg)
    cls = PMXOUTFIT_PT_panel
    if getattr(cls, "bl_category", None) == cat and getattr(cls, "bl_label", None) == title:
        return False
    try:  # 先按旧属性注销
        bpy.utils.unregister_class(cls)
    except Exception:
        pass
    cls.bl_category = cat
    cls.bl_label = title
    try:
        bpy.utils.register_class(cls)
    except Exception as exc:  # 注册失败时至少记录原因，不影响算子
        print("[pmx_outfit] 页签同步失败:", repr(exc))
    try:  # 触发所有 3D 视图重绘
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    except Exception:
        pass
    return True


def _deferred_sync():
    """load_post 之后延迟再同步一次，覆盖 UI 区域尚未就绪的情况。"""
    try:
        _sync_panel_identity()
    except Exception as exc:
        print("[pmx_outfit] 延迟同步失败:", repr(exc))
    return None


@persistent
def _on_load_post(_dummy):
    """打开/新建 .blend 后，按新文件的配置切换面板页签与标题。"""
    try:
        _sync_panel_identity()
    except Exception as exc:
        print("[pmx_outfit] load_post 同步失败:", repr(exc))
    try:
        bpy.app.timers.register(_deferred_sync, first_interval=0.2)
    except Exception:
        pass  # 定时器已存在或在后台模式下不可用，直接同步已足够


def _remove_load_handler():
    for h in list(bpy.app.handlers.load_post):
        if getattr(h, "__name__", "") == "_on_load_post":
            try:
                bpy.app.handlers.load_post.remove(h)
            except Exception:
                pass


def _existing_registered(cls):
    """返回已由其它模块（例如常驻插件）注册的同名类；没有则返回 None。"""
    existing = getattr(bpy.types, cls.__name__, None)
    if existing is not None and existing is not cls:
        return existing
    return None


def register():
    # 脚本直载时 .blend 已加载，可按配置定制页签；常驻插件启动时通常无配置，走默认值，
    # 之后由 load_post 处理器在打开文件时同步。
    try:
        cfg = load_config()
    except Exception:
        cfg = None
    cat, title = _desired_identity(cfg)
    PMXOUTFIT_PT_panel.bl_category = cat
    PMXOUTFIT_PT_panel.bl_label = title
    for cls in CLASSES:
        other = _existing_registered(cls)
        if other is not None:  # 已有常驻插件或上一次脚本注册：先让位，避免重复注册冲突
            try:
                bpy.utils.unregister_class(other)
            except Exception:
                pass
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    _remove_load_handler()
    bpy.app.handlers.load_post.append(_on_load_post)


def unregister():
    _remove_load_handler()
    try:
        if bpy.app.timers.is_registered(_deferred_sync):
            bpy.app.timers.unregister(_deferred_sync)
    except Exception:
        pass
    for cls in reversed(CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass


if __name__ == "__main__":
    register()
