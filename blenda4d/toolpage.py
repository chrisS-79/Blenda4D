# SPDX-License-Identifier: GPL-3.0-or-later
"""The picked tool's settings in the Attribute Manager (GH #3, GH #117).

Picking a tool in the tools column, a menu, the command bar or with the modelling keys (M, then a letter) makes
the Attribute Manager show that tool's settings, as C4D shows a tool's attributes there: the same rows Blender's
own Tool tab draws for the tool (its draw_settings), and for the few tools Blender draws no rows for, the
settings of the action the tool runs. Every tool is covered — Move and the selection tools included. Clicking an
object in the Object Manager brings the object's pages back, as it does after a tag or a material; picking a tool
without settings (Measure) leaves the object's pages up. Right after an action, the action's own page (lastop.py)
wins, as before, and Sculpt mode keeps its brush pages (sculpttools.py). The subject is "TOOL:<tool idname>" on
the window manager, the same mechanism the tag and material pages use."""
import bpy

SUBJECT = "TOOL"                  # wm.b4d_am_subject = "TOOL:<tool idname>" while a tool's page is shown
_told = set()                     # error texts already printed: a redraw must not spam the console


def _entries():
    """{tool idname: the Modeling column's entry for it} (modeltools.py): Blenda's name and the action it runs."""
    from . import modeltools
    return {e[1]: e for e in modeltools.all_entries() if e[0] == "tool"}


def _item(context, idname):
    """Blender's own definition of this tool in this mode; its draw_settings draw the Tool tab's rows."""
    from bl_ui.space_toolsystem_common import ToolSelectPanelHelper as T
    cls = T._tool_class_from_space_type("VIEW_3D")
    if cls is None:
        return None
    tools = (*cls._tools.get(None, ()), *cls._tools.get(context.mode, ()))
    return next((i for i in T._tools_flatten_with_dynamic(tools, context=context)
                 if getattr(i, "idname", "") == idname), None)


def _tool(context):
    try:
        return context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
    except Exception:
        return None


def _op_props(tool, idname):
    """The settings of the action this tool runs, for the tools Blender draws no rows for."""
    e = _entries().get(idname)
    if tool is None or e is None or not e[2].startswith("ops."):
        return None
    try:
        return tool.operator_properties(e[2][4:])
    except Exception:
        return None


def _fields(props):
    """(owner, property) for each setting worth a row: the action's own, and a macro step's (a move step: only
    how far it goes, as lastop.py shows)."""
    for p in props.bl_rna.properties:
        if p.identifier == "rna_type" or p.is_hidden:
            continue
        if p.type == "POINTER" and p.fixed_type is not None:
            sub = getattr(props, p.identifier, None)
            if sub is None:
                continue
            for q in p.fixed_type.properties:
                if q.identifier == "rna_type" or q.is_hidden:
                    continue
                if p.identifier.startswith("TRANSFORM_OT_") and q.identifier != "value":
                    continue
                yield sub, q
        elif p.type in {"BOOLEAN", "INT", "FLOAT", "ENUM", "STRING"}:
            yield props, p


def _has_page(context, idname):
    item = _item(context, idname)
    if item is not None and getattr(item, "draw_settings", None) is not None:
        return True
    props = _op_props(_tool(context), idname)
    return props is not None and any(True for _ in _fields(props))


def note(context, idname):
    """A tool was picked: the Attribute Manager shows its page, or the object's again for a tool without one.
    Sculpt mode is left to its brush pages (sculpttools.py)."""
    wm = context.window_manager
    if context.mode != "SCULPT" and _has_page(context, idname):
        wm.b4d_am_subject = f"{SUBJECT}:{idname}"
    elif getattr(wm, "b4d_am_subject", "").startswith(SUBJECT + ":"):
        wm.b4d_am_subject = ""
    window = context.window
    if window is not None:
        for a in window.screen.areas:
            a.tag_redraw()


def _clear_stale():
    """The subject's tool is not the active one in any window any more (another tool was picked by a key, the mode
    changed): the object's pages stay up, and the page does not come back on its own later. A draw may not write,
    so this runs as a timer."""
    wm = bpy.context.window_manager
    s = getattr(wm, "b4d_am_subject", "")
    if not s.startswith(SUBJECT + ":"):
        return None
    idname = s[len(SUBJECT) + 1:]
    from . import bars
    for w in wm.windows:
        with bpy.context.temp_override(window=w):
            if bars.active_tool(bpy.context) == idname:
                return None
    wm.b4d_am_subject = ""
    for w in wm.windows:
        for a in w.screen.areas:
            a.tag_redraw()
    return None


def _extra_rows(col, context, idname):
    """Blenda's own rows under Blender's for a tool (selecttools.py: the selection tools' option)."""
    from . import selecttools
    if idname in selecttools.TOOL_IDS:
        col.prop(context.scene, "b4d_only_visible")


def draw_subject(layout, context, ob):
    """The Attribute Manager's page while a picked tool is its subject. False when that tool is not active any
    more or has no settings to show."""
    s = getattr(context.window_manager, "b4d_am_subject", "")
    if not s.startswith(SUBJECT + ":"):
        return False
    if context.mode == "SCULPT":
        return False                                   # sculpt mode keeps its brush pages (sculpttools.py)
    idname = s[len(SUBJECT) + 1:]
    from . import bars
    if bars.active_tool(context) != idname:
        if not bpy.app.timers.is_registered(_clear_stale):
            bpy.app.timers.register(_clear_stale, first_interval=0.0)
        return False
    tool, item = _tool(context), _item(context, idname)
    if tool is None or item is None:
        return False
    draw = getattr(item, "draw_settings", None)
    props = _op_props(tool, idname) if draw is None else None
    if draw is None and (props is None or not any(True for _ in _fields(props))):
        return False
    e = _entries().get(idname)
    label = e[3] if e else idname.rpartition(".")[2].replace("_", " ").title()
    layout.label(text=f"Tool [{label}]", icon="TOOL_SETTINGS")
    layout.label(text="Options")
    col = layout.column()
    col.use_property_split = True
    col.use_property_decorate = False
    if draw is not None:
        try:
            draw(context, col, tool)
            _extra_rows(col, context, idname)
            return True
        except Exception as ex:
            if str(ex) not in _told:
                _told.add(str(ex))
                print("Blenda 4D: tool page", idname, ex)
            props = _op_props(tool, idname)
    drawn = 0
    if props is not None:
        for owner, p in _fields(props):
            try:
                col.prop(owner, p.identifier)
                drawn += 1
            except Exception:
                pass
    if not drawn:
        col.label(text="No settings for this tool")
    _extra_rows(col, context, idname)
    return True


def register():
    from . import managers
    managers.AM_SUBJECTS[SUBJECT] = draw_subject


def unregister():
    from . import managers
    managers.AM_SUBJECTS.pop(SUBJECT, None)
