# SPDX-License-Identifier: GPL-3.0-or-later
"""The bars and strips: main menu bar, viewport menu bar and tabs, timeline transport row, document tabs, command
palette, modes column and create column. Header draws are replaced only while Blenda mode is on (switch.py puts
Blender's back)."""
import math

import bpy

from . import icons, menus, roles


def tool_icon(name):
    """icon_value of one of Blender's large tool icons ("ops.transform.translate")."""
    try:
        from bl_ui.space_toolsystem_common import ToolSelectPanelHelper
        return ToolSelectPanelHelper._icon_value_from_icon_handle(name)
    except Exception:
        return 0


def active_tool(context):
    try:
        idname = context.workspace.tools.from_space_view3d_mode(context.mode, create=False).idname
    except Exception:
        return ""
    if context.mode == "PAINT_GREASE_PENCIL" and idname == "builtin.brush":
        return "builtin.annotate"                 # drawing on an Annotation object: the Annotate button stays lit
    return idname


# --- operators the bars use ---------------------------------------------------------------------------------------
class BLENDA4D_OT_set_mode(bpy.types.Operator):
    bl_idname = "blenda4d.set_mode"
    bl_label = "Mode"
    bl_description = "Work on whole objects, or on their points, edges or polygons"
    bl_options = {"REGISTER", "UNDO"}
    mode: bpy.props.EnumProperty(items=[("MODEL", "Model", ""), ("POINTS", "Points", ""), ("EDGES", "Edges", ""), ("POLYGONS", "Polygons", "")])

    @classmethod
    def description(cls, context, properties):
        return {"MODEL": "Model: move, rotate and scale whole objects (Blender: Object Mode)",
                "POINTS": "Points: edit the points of the selected object (Blender: Edit Mode, Vertex)",
                "EDGES": "Edges: edit the edges of the selected object (Blender: Edit Mode, Edge)",
                "POLYGONS": "Polygons: edit the polygons of the selected object (Blender: Edit Mode, Face)"}.get(
            properties.mode, cls.bl_description)

    def execute(self, context):
        ob = context.active_object
        if self.mode == "MODEL":
            if context.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            return {"FINISHED"}
        if ob is None or ob.type not in ("MESH", "CURVE", "LATTICE", "SURFACE"):
            self.report({"INFO"}, "Select a mesh, spline or lattice first")
            return {"CANCELLED"}
        if ob.mode != "EDIT":                              # from whole objects, or from sculpting
            bpy.ops.object.mode_set(mode="EDIT")
        if ob.type == "MESH":
            bpy.ops.mesh.select_mode(type={"POINTS": "VERT", "EDGES": "EDGE", "POLYGONS": "FACE"}[self.mode])
        return {"FINISHED"}


class BLENDA4D_OT_shading(bpy.types.Operator):
    bl_idname = "blenda4d.shading"
    bl_label = "Display"
    bl_description = "How the viewport draws the scene"
    mode: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        return {"WIREFRAME": "Wireframe: show only the edges",
                "SOLID": "Solid: plain surfaces in the viewport's colours",
                "MATERIAL": "Material Preview: the materials, lit by a preview light",
                "RENDERED": "Rendered: the scene as the renderer draws it"}.get(properties.mode, cls.bl_description)

    def execute(self, context):
        sp = context.space_data if context.space_data and context.space_data.type == "VIEW_3D" else None
        if sp is None:
            area = next((a for a in context.screen.areas if a.type == "VIEW_3D"), None)
            sp = area.spaces.active if area else None
        if sp:
            set_shading(sp, self.mode)
        return {"FINISHED"}


def set_shading(sp, mode):
    """A viewport's display mode, with Octane's copy of every viewport's mode put right first (octane_live)."""
    try:
        from . import octane_live
        if octane_live.installed():
            octane_live.sync_shading(sp, mode)
    except (ImportError, AttributeError):
        pass
    sp.shading.type = mode
    if mode in ("WIREFRAME", "SOLID"):              # wireframe: each object's lines in its Display Color; lines over
        sp.shading.wireframe_color_type = "OBJECT" if mode == "WIREFRAME" else "THEME"   # shaded objects stay dark
    from . import display_modes
    display_modes.keep_lines(sp, mode)


class BLENDA4D_OT_overlay(bpy.types.Operator):
    bl_idname = "blenda4d.overlay"
    bl_label = "Viewport Option"
    bl_description = "Show or hide this in the viewport"
    what: bpy.props.StringProperty()

    def execute(self, context):
        for area in context.screen.areas:
            if area.type == "VIEW_3D":
                ov = area.spaces.active.overlay
                if hasattr(ov, self.what):
                    setattr(ov, self.what, not getattr(ov, self.what))
                area.tag_redraw()
        return {"FINISHED"}


# --- tool buttons outside the 3D view ------------------------------------------------------------------------------
# Blender's tool buttons (wm.tool_set_by_id) look the tool up in the editor they sit in. Blenda's tools column and
# command bar are Properties areas and its menus sit in the top bar, which have no tools of their own, so a button
# naming the 3D view as its space read "Unsupported context" (interface_region_tooltip.cc) and one naming none found
# nothing. While Blenda 4D is on, Blender's lookup treats those places as the 3D view: the buttons stay Blender's own
# (drawn as tool buttons) and their tooltips show the tool's own name and description.
_tool_fns = {}


def _as_view3d(context, space_type):
    if space_type == "TOPBAR":
        return "VIEW_3D"
    if space_type == "PROPERTIES" and roles.role(getattr(context, "area", None)) is not None:
        return "VIEW_3D"
    return space_type


def _find_any_mode(space_type, idname):
    """The tool with this id in any of the editor's modes (Blender's own lookups only search the current mode)."""
    import bl_ui.space_toolsystem_common as tsc
    T = tsc.ToolSelectPanelHelper
    cls = T._tool_class_from_space_type(space_type)
    if cls is None:
        return None
    for _mode, tools in cls.tools_all():
        for item in T._tools_flatten_with_dynamic(tools, context=None):
            if item is not None and getattr(item, "idname", None) == idname:
                return item
    return None


def _item_any_mode(context, space_type, idname):
    return _find_any_mode(space_type, idname)


def _description_any_mode(context, space_type, idname):
    item = _find_any_mode(space_type, idname)
    if item is None:
        return False
    desc = item.description
    if callable(desc):
        try:
            return desc(context, item, None) or ""
        except Exception:
            desc = None
    if isinstance(desc, str):
        return desc
    operator = item.operator
    if operator is None and item.keymap:                     # a tool run through its own key map (Inset, Bevel ...)
        for kc in (context.window_manager.keyconfigs.active, context.window_manager.keyconfigs.default):
            km = kc.keymaps.get(item.keymap[0]) if kc else None
            kmi = next((k for k in km.keymap_items if k.active), None) if km else None
            if kmi is not None:
                operator = kmi.idname
                break
    if operator:
        try:
            import _bpy
            return _bpy.ops.get_rna_type(operator).description
        except Exception:
            pass
    return ""


def _group_any_mode(context, space_type, idname, **_kw):
    item = _find_any_mode(space_type, idname)
    return (item,) if item is not None else ()


def _tool_lookup_patch(on):
    import bl_ui.space_toolsystem_common as tsc
    T = tsc.ToolSelectPanelHelper
    if on:
        if _tool_fns:
            return
        # the one lookup everything uses (tooltip title and description, shortcut, keymaps)
        orig_cls = T._tool_class_from_space_type
        _tool_fns["_tool_class_from_space_type"] = orig_cls
        T._tool_class_from_space_type = staticmethod(lambda space_type: orig_cls(_as_view3d(bpy.context, space_type)))
        # tooltips: a tool of another mode (Extrude while modelling objects) is found there, not "Internal error!"
        for n, fallback in (("item_from_id", _item_any_mode), ("description_from_id", _description_any_mode),
                            ("item_group_from_id", _group_any_mode)):
            orig = getattr(tsc, n)

            def tip(context, space_type, idname, *args, _orig=orig, _fallback=fallback, _n=n, **kw):
                found = _orig(context, space_type, idname, *args, **kw)
                if found in (None, False) or (_n == "item_group_from_id" and not found):
                    return _fallback(context, space_type, idname)
                return found
            _tool_fns[n] = orig
            setattr(tsc, n, tip)
        # activating: the viewport's tool is set, not one for this editor
        for n in ("activate_by_id", "activate_by_id_or_cycle"):
            orig = getattr(tsc, n)

            def wrapped(context, space_type, *args, _orig=orig, **kw):
                space_type = _as_view3d(context, space_type)
                if space_type == "VIEW_3D" and args and args[0] in CURVE_TOOLS:
                    _ready_for_curve_tool(context)
                if space_type == "VIEW_3D" and args and args[0] == ANNOTATE:
                    if _ready_for_annotation(context):
                        args = (SKETCH_TOOL,) + args[1:]
                elif (space_type == "VIEW_3D" and args and context.mode == "PAINT_GREASE_PENCIL"
                      and args[0] not in _drawing_tools()):
                    _leave_annotation(context)    # a tool from outside drawing: back to the mode it works in
                return _orig(context, space_type, *args, **kw)
            _tool_fns[n] = orig
            setattr(tsc, n, wrapped)
    else:
        for n, orig in _tool_fns.items():
            if n == "_tool_class_from_space_type":
                T._tool_class_from_space_type = staticmethod(orig)
            else:
                setattr(tsc, n, orig)
        _tool_fns.clear()


# Pen and Sketch are Blender's curve tools: they only exist while a curve is being edited, so from Model mode or a
# mesh's edit mode the button did nothing. As in C4D, choosing one gets you there: the selected spline is opened for
# editing, or a new empty spline is made to draw into.
CURVE_TOOLS = ("builtin.pen", "builtin.draw")


def _ready_for_curve_tool(context):
    if context.mode == "EDIT_CURVE":
        return
    view_layer = context.view_layer
    ob = view_layer.objects.active
    try:
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        if ob is None or ob.type != "CURVE" or not ob.select_get() or ob.library is not None:
            cu = bpy.data.curves.new("Spline", "CURVE")
            cu.dimensions = "3D"
            ob = bpy.data.objects.new("Spline", cu)
            view_layer.active_layer_collection.collection.objects.link(ob)
            ob.location = context.scene.cursor.location
            for o in view_layer.objects:
                if o.select_get():
                    o.select_set(False)
            ob.select_set(True)
            view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.ed.undo_push(message="Spline Pen")
    except RuntimeError as ex:
        print("Blenda 4D: spline tool", ex)


# Annotate: Blender's own annotations are not objects, so they never showed in the Object Manager and could not be
# picked or deleted there. Choosing Annotate now draws into an Annotation object (a Grease Pencil object) at the 3D
# cursor: a normal Object Manager row to select, hide, move or delete (Joseph, 3 December 2026). A selected Annotation
# object is drawn into again; anything else selected gets a new one.
ANNOTATE = "builtin.annotate"
SKETCH_TOOL = "builtin.brush"                 # Blender's draw tool while drawing on a Grease Pencil object


def _is_annotation(ob):
    return ob is not None and ob.type == "GREASEPENCIL" and ob.library is None


def _ready_for_annotation(context):
    """Get into drawing on an Annotation object. True when drawing can start."""
    view_layer = context.view_layer
    ob = view_layer.objects.active
    if context.mode == "PAINT_GREASE_PENCIL" and _is_annotation(ob):
        return True
    try:
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        if not (_is_annotation(ob) and ob.select_get()):
            gp = bpy.data.grease_pencils.new("Annotation")
            layer = gp.layers.new("Note")
            gp.layers.active = layer
            layer.frames.new(min(context.scene.frame_start, context.scene.frame_current))   # strokes need a drawing
            mat = bpy.data.materials.new("Annotation")
            bpy.data.materials.create_gpencil_data(mat)
            col = context.preferences.edit.grease_pencil_default_color      # the colour annotations are drawn in
            mat.grease_pencil.color = (col[0], col[1], col[2], 1.0)
            gp.materials.append(mat)
            ob = bpy.data.objects.new("Annotation", gp)
            view_layer.active_layer_collection.collection.objects.link(ob)
            ob.location = context.scene.cursor.location
            for o in view_layer.objects:
                if o.select_get():
                    o.select_set(False)
            ob.select_set(True)
            view_layer.objects.active = ob
        win = context.window                      # Blender's drawing mode needs a 3D view to switch in
        view = max((a for a in win.screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width * a.height, default=None) if win else None
        if view is not None:
            with context.temp_override(window=win, area=view, region=next(r for r in view.regions if r.type == "WINDOW")):
                bpy.ops.object.mode_set(mode="PAINT_GREASE_PENCIL")
        else:
            bpy.ops.object.mode_set(mode="PAINT_GREASE_PENCIL")
        bpy.ops.ed.undo_push(message="Annotate")
        return bpy.context.mode == "PAINT_GREASE_PENCIL"
    except RuntimeError as ex:
        print("Blenda 4D: annotate", ex)
        return False


_drawing = []


def _drawing_tools():
    """Blender's own tools while drawing (it picks its draw tool itself when the mode starts: that must not leave it)."""
    if not _drawing:
        import bl_ui.space_toolsystem_common as tsc
        T = tsc.ToolSelectPanelHelper
        cls = (_tool_fns.get("_tool_class_from_space_type") or T._tool_class_from_space_type)("VIEW_3D")
        for mode, tools in cls.tools_all():
            if mode == "PAINT_GREASE_PENCIL":
                _drawing.extend(getattr(i, "idname", None) for i in T._tools_flatten_with_dynamic(tools, context=None) if i)
        _drawing.append(ANNOTATE)
    return _drawing


def _leave_annotation(context):
    ob = context.view_layer.objects.active
    if _is_annotation(ob):
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except RuntimeError as ex:
            print("Blenda 4D: annotate", ex)


class BLENDA4D_OT_axis_lock(bpy.types.Operator):
    bl_idname = "blenda4d.axis_lock"
    bl_label = "Axis"
    bl_description = "Lock or unlock moving, scaling and rotating along this axis"
    axis: bpy.props.IntProperty()

    @classmethod
    def description(cls, context, properties):
        a = "XYZ"[properties.axis] if 0 <= properties.axis < 3 else ""
        return f"{a} Axis: lock or unlock moving, scaling and rotating along {a}" if a else cls.bl_description

    def execute(self, context):
        locks = context.window_manager.b4d_axis
        locks[self.axis] = not locks[self.axis]
        return {"FINISHED"}


def _column_on(screen, name):
    """Is this manager shown: in the layout, or floating in a window of its own (floating.py)?"""
    from . import floating
    return bool(roles.areas(screen, name)) or floating.window_of(name) is not None


class BLENDA4D_OT_toggle_column(bpy.types.Operator):
    bl_idname = "blenda4d.toggle_column"
    bl_label = "Show / Hide"
    bl_description = "Show or hide this manager"
    name: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        return {"MATERIALS": "Show or hide the Material Manager",
                "ASSETS": "Show or hide the Asset Browser",
                "COORDS": "Show or hide the Coordinate Manager"}.get(properties.name, cls.bl_description)

    def execute(self, context):
        from . import build, floating
        if floating.window_of(self.name) is not None:     # floating in a window of its own: that closes it
            floating.close(self.name)
            return {"FINISHED"}
        shown = bool(roles.areas(context.window.screen, self.name))
        build.toggle(context.window, self.name, not shown)
        return {"FINISHED"}


# --- header draws --------------------------------------------------------------------------------------------------
def topbar_left(self, context):
    layout = self.layout
    lv = icons.logo()                                    # the Blenda 4D mark where Blender shows its logo, opening the
    if lv:                                               # same app menu (splash, about, install application templates)
        layout.menu("TOPBAR_MT_blender", text="", icon_value=lv)
    row = layout.row(align=True)
    row.operator("ed.undo", text="", icon="LOOP_BACK", emboss=False)
    row.operator("ed.redo", text="", icon="LOOP_FORWARDS", emboss=False)
    layout.separator(factor=0.5)
    u = 20 * context.preferences.system.ui_scale       # the logo, undo, redo and the gaps beside them: 5 units
    menus.menu_bar(layout, menus.MAIN_CLASSES, avail=max(u, context.region.width - 5 * u))   # never cut mid-word


def topbar_right(self, context):
    layout = self.layout
    from . import updates
    updates.draw(layout)                                 # "Update to x.y.z" when the update list has a newer one
    sw = layout.row(align=True)
    sw.operator("blenda4d.switch", text="Blenda 4D", depress=True).on = True
    sw.operator("blenda4d.switch", text="Blender").on = False


def view_header(self, context):
    layout = self.layout
    layout.label(text="", icon="COLLAPSEMENU")
    u = 20 * context.preferences.system.ui_scale       # the display and navigation icons on the right: 17 units
    menus.menu_bar(layout, menus.VIEW_CLASSES, avail=max(u, context.region.width - 19 * u))
    layout.separator_spacer()
    from . import display_modes
    display_modes.draw_strip(layout, context)
    layout.separator(factor=1.0)
    row = layout.row(align=True)
    for icon in NAV_ICONS:                               # press on one and drag (BLENDA4D_OT_view_nav): a button would
        row.label(text="", icon=icon)                    # only act when the mouse is let go over it
    row.operator("blenda4d.quad_view", text="", icon="FULLSCREEN_EXIT" if sum(a.type == "VIEW_3D" for a in context.screen.areas) > 1 else "FULLSCREEN_ENTER", emboss=False)


def view_row(self, context):
    """The viewport's first row: the tabs. Four views have one row of tabs above them all, and each its menu bar here."""
    if roles.areas(context.screen, "VIEW_TABS") or not roles.areas(context.screen, "OBJECTS"):   # or a view window
        from . import viewtabs                             # the view that had the one viewport's tabs no longer does:
        viewtabs.forget(context.region)                    # else they were painted over its icons (Joseph)
        return view_header(self, context)
    return view_tabs(self, context)


def view_tabs(self, context):
    """The viewport's tab row: View | Render Settings | Render Viewer. Modern paints it as folder tabs (viewtabs.py)."""
    layout = self.layout
    from . import viewtabs
    if viewtabs.draw(layout, context):
        return
    viewtabs.forget(context.region)
    row = layout.row(align=True)
    row.alignment = "LEFT"
    from . import render_queue, tabs
    docked = bool(roles.areas(context.screen, "RENDER"))
    viewer = bool(roles.areas(context.screen, "PV_TOP"))
    queue = render_queue.docked(context.screen) is not None
    row.operator("blenda4d.view_tab", text="View", depress=not docked and not viewer and not queue)
    row.operator("blenda4d.render_settings", text="Render Settings", depress=docked)
    row.operator("blenda4d.render_viewer", text="Render Viewer", depress=viewer)
    if "RENDER_QUEUE" in tabs.view_tabs(context.window):  # made a tab here (its grip's Make Tab)
        row.operator("blenda4d.rq_tab", text="Render Queue", depress=queue)


def properties_header(self, context):
    """Render Settings shown in the viewport's place keeps the viewport's tab row in its header."""
    from . import render_queue
    if roles.role(context.area) == "RENDER" or (context.area is not None and render_queue.docked(context.screen) == context.area):
        if roles.areas(context.screen, "VIEW_TABS"):      # four views: their one row of tabs is above all of them
            self.layout.operator("blenda4d.title", text="Render Settings", depress=True).what = "Render Settings"
            return None
        return view_tabs(self, context)
    from . import footers
    name = footers.footed(context.area)
    if name is not None:                                  # Modern: a manager's bottom strip, with its size slider
        return footers.draw_header(self.layout, context, name)
    return _saved["PROPERTIES_HT_header"](self, context)


_saved = {}
OVERRIDES = (("PROPERTIES_HT_header", "draw", properties_header), ("TOPBAR_HT_upper_bar", "draw_left", topbar_left), ("TOPBAR_HT_upper_bar", "draw_right", topbar_right),
             ("VIEW3D_HT_header", "draw", view_row), ("VIEW3D_HT_tool_header", "draw", view_header))


def override():
    from . import own_draw
    _tool_lookup_patch(True)
    for cls_name, attr, fn in OVERRIDES:
        cls = getattr(bpy.types, cls_name)
        key = f"{cls_name}.{attr}" if attr != "draw" else cls_name
        if attr == "draw":                     # only Blender's own entry: other add-ons' header items keep drawing
            _saved[key] = own_draw.swap(cls_name, fn)
            continue
        if key not in _saved:
            _saved[key] = getattr(cls, attr)
        setattr(cls, attr, fn)


def restore():
    from . import own_draw
    _tool_lookup_patch(False)
    for cls_name, attr, fn in OVERRIDES:
        cls = getattr(bpy.types, cls_name)
        key = f"{cls_name}.{attr}" if attr != "draw" else cls_name
        if attr == "draw":
            own_draw.restore(cls_name, fn)
            _saved.pop(key, None)
            continue
        if key in _saved:
            setattr(cls, attr, _saved.pop(key))


# --- strips: document tabs, command palette, modes column, create column ----------------------------------------
class BLENDA4D_PT_doc_tabs(roles.RolePanel, bpy.types.Panel):
    bl_label = "Documents"
    role = "DOC_TABS"

    def draw(self, context):
        from . import fitzoom, layouts
        whole = self.layout.row(align=False)
        row = whole.row(align=True)
        row.alignment = "LEFT"
        name = bpy.path.basename(bpy.data.filepath) or "Untitled"
        b = row.row(align=True)
        b.ui_units_x = 16
        b.operator("blenda4d.title", text=name, depress=True).what = (
            f"The open file: {bpy.data.filepath}" if bpy.data.filepath else "This scene has not been saved yet")
        row.operator("wm.read_homefile", text="", icon="ADD", emboss=False)
        s = context.preferences.system.ui_scale
        free = context.region.width / max(0.1, fitzoom.zoom_of(context.region)) / s - 2 * PANEL_MARGIN
        layouts.draw_tabs(whole, context, free / 20.0 - 18.0)      # 18: the file tab, the + and the space after them


PALETTE_GAP = 1.3            # between the command bar groups: about a third of a button, as in the private version


def _palette_button(row, op, icon=None, icon_value=0, depress=False, pic=None, **props):
    """One command bar button. `pic`: its name in icon_map.COMMAND, Modern's picture when the set has it."""
    from . import icon_map, style
    pv = style.pic(icon_map.COMMAND.get(pic)) if pic else None
    kw = {"icon_value": pv} if pv else ({"icon_value": icon_value} if icon_value else {"icon": icon})
    o = row.operator(op, text="", depress=depress, **kw)
    for k, v in props.items():
        setattr(o, k, v)
    return o


PALETTE_SCALE = [1.2]        # the command bar's button scale (style.py sets it: Classic zooms less, so its icons
                             # match the tools column's, and scales its buttons more, so they keep their size)


def palette_scale():
    return PALETTE_SCALE[0]


def button():
    return 20.0 * palette_scale()


BUTTON = 24.0                # a command bar button's width in layout pixels (Blender's 20 x the bar's scale), see button()
DROPDOWN = 1.6               # the axis-space dropdown's width in buttons
PANEL_MARGIN = 10.0          # Blender's inset at each side of a panel


def engines_shown():
    """The Cycles and Octane buttons are in the command bar: Modern, with the Octane add-on."""
    from . import octane_live, style
    try:
        return style.is_modern() and octane_live.installed()
    except (AttributeError, KeyError):
        return False


COMMAND_INFO = {             # the command bar's buttons by id: (name, picture in icon_map.COMMAND, Blender icon)
    "undo": ("Undo", "undo", "LOOP_BACK"), "redo": ("Redo", "redo", "LOOP_FORWARDS"),
    "assets": ("Asset Browser", "assets", "ASSET_MANAGER"), "select": ("Selection", "select", "RESTRICT_SELECT_OFF"),
    "lock_x": ("Lock X", "lock_x", "EVENT_X"), "lock_y": ("Lock Y", "lock_y", "EVENT_Y"), "lock_z": ("Lock Z", "lock_z", "EVENT_Z"),
    "orientation": ("Orientation", None, "ORIENTATION_GLOBAL"),
    "points": ("Points", "points", "VERTEXSEL"), "edges": ("Edges", "edges", "EDGESEL"),
    "polygons": ("Polygons", "polygons", "FACESEL"), "model": ("Model", "model", "OBJECT_DATAMODE"),
    "axis": ("Axis", "axis", "EMPTY_ARROWS"), "snap": ("Snapping", "snap", "SNAP_ON"), "workplane": ("Workplane", "workplane", "GRID"),
    "soft": ("Soft Selection", "soft", "PROP_ON"), "symmetry": ("Symmetry", "symmetry", "MOD_MIRROR"),
    "solo": ("Solo", "solo", "SELECT_INTERSECT"), "render_view": ("Render View", "render_view", "SHADING_RENDERED"),
    "render": ("Render", "render", "RENDER_STILL"), "render_settings": ("Render Settings", "render_settings", "SCENE"),
    "renderer": ("Renderer", "renderer", "RESTRICT_RENDER_OFF"),
    "cycles": ("Cycles", None, "EVENT_C"), "octane": ("Octane", None, "EVENT_O"),
    "materials": ("Material Manager", "materials", "MATERIAL"), "preferences": ("Preferences", "preferences", "PREFERENCES"),
}
TOPBAR_IDS = (("axis",), ("snap",), ("workplane",), ("soft",), ("symmetry",), ("solo",), ("render_view", "render", "render_settings"), ("renderer",))


def palette_groups(context):
    """The command bar, left to right: groups of (width in buttons, draw(row)). The last group sits at the right.
    Modern: a gripper first, and the buttons as you arranged them (palettes.py)."""
    groups = _command_groups(context)
    from . import catalog, palettes, style
    flat = []
    for g in groups:
        if flat:
            flat.append(None)
        flat += g
    palettes.note_defaults("COMMANDS", flat, lambda it: it[2])
    flat = palettes.arrange(context.window, "COMMANDS", flat, lambda it: it[2],
                            extra=lambda i: (lambda d: (1, d, i) if d else None)(catalog.command_draw(i)))
    out, cur = [], []
    for it in flat:
        if it is None:
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append((it[0], it[1]))
    if cur:
        out.append(cur)
    if style.is_modern():
        out.insert(0, [(GRIP_W, _command_grip)])
    return out


GRIP_W = 1                   # the command bar's gripper, in buttons


def _command_grip(g):
    """The command bar's gripper. Just after a switch to Modern its operator can still be unregistered: Blender then
    hands back no button properties, and the bar is drawn without the gripper for that one frame."""
    from . import palettes, style
    props = g.operator("blenda4d.palette_menu", text="", depress=palettes.editing("COMMANDS"), **style.pic_kw("grip", icon="GRIP"))
    if props is not None:
        props.palette = "COMMANDS"


def _command_groups(context):
    """The command bar's own buttons: groups of (width in buttons, draw(row), id)."""
    screen = context.window.screen
    mode = context.mode
    sel = context.tool_settings.mesh_select_mode if mode == "EDIT_MESH" else (
        (True, False, False) if mode in ("EDIT_LATTICE", "EDIT_CURVE", "EDIT_SURFACE") else (False, False, False))
    tool = active_tool(context)
    locks = context.window_manager.b4d_axis
    # a picture icon, which fits its button exactly (Blender's large tool icon spilled past the highlight here)
    sel_iv = icons.icon("ops.generic.select_box", "palette") or tool_icon("ops.generic.select_box")

    def axis(i, letter):
        def draw(g):
            from . import icon_map
            iv = (style.pic(icon_map.COMMAND["lock_" + letter.lower() + ("" if locks[i] else "_off")])
                  or icons.icon("axis_" + letter.lower(), "axis"))    # the letter with its axis colour under it
            g.operator("blenda4d.axis_lock", text="" if iv else letter, depress=locks[i], **({"icon_value": iv} if iv else {})).axis = i
        return draw
    from . import style
    # the Asset Browser button comes first, before Undo and Redo (Joseph, Dec 8)
    out = [[(1, lambda g: _palette_button(g, "blenda4d.toggle_column", "ASSET_MANAGER", pic="assets", depress=_column_on(screen, "ASSETS"), name="ASSETS"), "assets")]]
    if style.is_modern():           # Modern: Undo and Redo next, as in the mock-up (Joseph, 2 December 2026)
        out.append([(1, lambda g: _palette_button(g, "ed.undo", pic="undo", **style.icon_kw("LOOP_BACK")), "undo"),
                    (1, lambda g: _palette_button(g, "ed.redo", pic="redo", **style.icon_kw("LOOP_FORWARDS")), "redo")])
    out += [
        [(1, lambda g: _palette_button(g, "wm.tool_set_by_id", icon_value=sel_iv, pic="select", depress=tool.startswith("builtin.select"), name="builtin.select_box"), "select")],
        [(1, axis(i, c), "lock_" + c.lower()) for i, c in enumerate("XYZ")] +
        [(DROPDOWN, lambda g: g.prop(context.scene.transform_orientation_slots[0], "type", text="", icon_only=True), "orientation")],
        # left to right: Points, Edges, Polygons, Model (Joseph, Nov 20: Model rightmost, then Polygon, Edge, Point)
        [(1, lambda g: _palette_button(g, "blenda4d.set_mode", "VERTEXSEL", pic="points", depress=sel[0], mode="POINTS"), "points"),
         (1, lambda g: _palette_button(g, "blenda4d.set_mode", "EDGESEL", pic="edges", depress=sel[1], mode="EDGES"), "edges"),
         (1, lambda g: _palette_button(g, "blenda4d.set_mode", "FACESEL", pic="polygons", depress=sel[2], mode="POLYGONS"), "polygons"),
         (1, lambda g: _palette_button(g, "blenda4d.set_mode", "OBJECT_DATAMODE", pic="model", depress=(mode == "OBJECT"), mode="MODEL"), "model")],
    ]
    from . import topbar
    if topbar.registered():          # Axis, Snapping, Workplane, Soft Selection, Symmetry, Solo, Render (topbar.py)
        out += [[(w, d, i) for (w, d), i in zip(g, ids)] for g, ids in zip(topbar.groups(context), TOPBAR_IDS)]
    if engines_shown():              # Modern with Octane: Cycles and Octane, at the right before the last group
        from . import octane_live
        engine = context.scene.render.engine
        def pic(name, letter):      # the designer's picture (engine_cycles.png...), until then a C and an O
            iv = style.modern_icon(name)
            return {"icon_value": iv} if iv else {"icon": letter}
        out.append([(1, lambda g: _palette_button(g, "blenda4d.render_engine", depress=engine == "CYCLES",
                                                  engine="CYCLES", **pic("engine_cycles", "EVENT_C")), "cycles"),
                    (1, lambda g: _palette_button(g, "blenda4d.render_engine", depress=engine == octane_live.NAME,
                                                  engine=octane_live.NAME, **pic("engine_octane", "EVENT_O")), "octane")])
    out.append([(1, lambda g: _palette_button(g, "blenda4d.toggle_column", "MATERIAL", pic="materials", depress=_column_on(screen, "MATERIALS"), name="MATERIALS"), "materials"),
                (1, lambda g: _palette_button(g, "screen.userpref_show", "PREFERENCES", pic="preferences"), "preferences")])
    return out


def palette_fit(context, groups):
    """(groups that fit, buttons left over): every button keeps its size. As the bar gets narrower the empty space goes
    first, then whole buttons from the right end, which move into the > menu; none is ever squeezed or overlapped."""
    from . import fitzoom
    s = context.preferences.system.ui_scale
    region = context.region
    free = region.width / max(0.1, fitzoom.zoom_of(region)) / s - 2 * PANEL_MARGIN      # in layout pixels at scale 1
    gap = PALETTE_GAP * 5.0 * palette_scale()

    def total(gs):
        return sum(w for g in gs for w, _d in g) * button() + gap * max(0, len(gs) - 1)
    if total(groups) <= free:
        return groups, []
    keep, used, rest = [], button() + gap, []                # room for the > button
    for n, g in enumerate(groups):
        here = []
        for w, draw in g:
            need = w * button() + (gap if n and not here else 0)
            if not rest and used + need <= free:
                here.append((w, draw))
                used += need
            else:
                rest.append((w, draw))
        if here:
            keep.append(here)
    return keep, rest


def _palette_region(window):
    area = next(iter(roles.areas(window.screen, "PALETTE")), None)
    region = next((r for r in area.regions if r.type == "WINDOW"), None) if area else None
    return area, region


def _palette_units(region):
    """Region pixels per layout pixel in the command bar."""
    from . import fitzoom
    return max(0.1, fitzoom.zoom_of(region)) * bpy.context.preferences.system.ui_scale


def palette_cells(window):
    """While the command bar is edited (every button drawn from the left): (area, region, [(x0, y0, x1, y1, id)])
    in region pixels, or None."""
    from . import palettes
    area, region = _palette_region(window)
    if region is None:
        return None
    u = _palette_units(region)
    order = palettes.current(window, "COMMANDS")
    widths = {"orientation": DROPDOWN}
    x = (PANEL_MARGIN + GRIP_W * button() + PALETTE_GAP * 5.0 * palette_scale()) * u
    y0, y1 = region.height * 0.12, region.height * 0.88
    out, gap = [], False
    for i in order:
        if i == "":
            gap = bool(out)                              # as arrange() draws it: no gap first, never two together
            continue
        if i == palettes._edit.get("drag"):
            continue
        if gap:
            x += PALETTE_GAP * 5.0 * palette_scale() * u
            gap = False
        w = widths.get(i, 1) * button() * u
        out.append((x, y0, x + w, y1, i))
        x += w
    return area, region, out


def palette_grip(window):
    """(region, (x0, y0, x1, y1)) of the command bar's gripper, or None."""
    from . import style
    area, region = _palette_region(window)
    if region is None or not style.is_modern():
        return None
    u = _palette_units(region)
    return region, (PANEL_MARGIN * u, 0, (PANEL_MARGIN + GRIP_W * button()) * u, region.height)


class BLENDA4D_OT_palette_more(bpy.types.Operator):
    bl_idname = "blenda4d.palette_more"
    bl_label = "More"
    bl_description = "The command bar buttons that do not fit in this window"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        bpy.ops.wm.call_panel(name="BLENDA4D_PT_palette_more", keep_open=False)
        return {"FINISHED"}


class BLENDA4D_PT_palette_more(bpy.types.Panel):
    bl_label = "More"
    bl_description = "Command bar buttons that do not fit in this window"
    bl_space_type = "TOPBAR"                                # only opened from the bar's > button
    bl_region_type = "HEADER"
    bl_options = {"INSTANCED"}

    def draw(self, context):
        area = next(iter(roles.areas(context.window.screen, "PALETTE")), None)
        region = next((r for r in area.regions if r.type == "WINDOW"), None) if area else None
        if region is None:
            return
        groups = palette_groups(context)
        with context.temp_override(area=area, region=region):
            rest = palette_fit(bpy.context, groups)[1]
        grid = self.layout.grid_flow(row_major=True, columns=min(6, max(1, len(rest))), even_columns=True, align=True)
        for _w, draw in rest:
            draw(grid)


class BLENDA4D_PT_palette(roles.RolePanel, bpy.types.Panel):
    bl_label = "Command Palette"
    role = "PALETTE"

    def draw(self, context):
        groups = palette_groups(context)
        from . import palettes
        if palettes.editing("COMMANDS"):                # every button, left to right, where palette_cells says
            keep, rest, n_right = groups, [], 0
        else:
            keep, rest = palette_fit(context, groups)
            n_right = None
        whole = self.layout.row(align=False)
        top = whole.row(align=True)                      # joined: only the separators below space the groups
        top.alignment = "LEFT"
        top.scale_y = top.scale_x = palette_scale()
        if n_right is None:
            n_right = 2 if engines_shown() else 1        # Cycles and Octane sit at the right too, before the last group
        left, right = (keep, []) if rest or not n_right else (keep[:-n_right], keep[-n_right:])
        for n, g in enumerate(left):
            if n:
                top.separator(factor=PALETTE_GAP)
            row = top.row(align=True)
            for _w, draw in g:
                draw(row)
        if rest:
            top.separator(factor=PALETTE_GAP)
            top.operator("blenda4d.palette_more", text="", icon="RIGHTARROW_THIN")
        if right:
            end = whole.row(align=True)
            end.alignment = "RIGHT"
            end.scale_y = end.scale_x = palette_scale()     # the same size as the buttons on the left
            for n, g in enumerate(right):
                if n:
                    end.separator(factor=PALETTE_GAP)
                row = end.row(align=True)
                for _w, draw in g:
                    draw(row)


MODES_TOOLS = ("builtin.select_box", "builtin.move", "builtin.rotate", "builtin.scale", None, "builtin.extrude_region",
               "builtin.inset_faces", "builtin.bevel", None, "builtin.pen", "builtin.draw", "builtin.knife", None,
               "builtin.annotate", "builtin.measure", "builtin.cursor")
TOOL_ICONS = {"builtin.select_box": "ops.generic.select_box", "builtin.move": "ops.transform.translate",
              "builtin.rotate": "ops.transform.rotate", "builtin.scale": "ops.transform.resize",
              "builtin.extrude_region": "ops.mesh.extrude_region_move", "builtin.inset_faces": "ops.mesh.inset",
              "builtin.bevel": "ops.mesh.bevel", "builtin.pen": "ops.curve.pen", "builtin.draw": "ops.curve.draw",
              "builtin.knife": "ops.mesh.knife_tool", "builtin.annotate": "ops.gpencil.draw",
              "builtin.measure": "ops.view3d.ruler", "builtin.cursor": "ops.generic.cursor"}


CREATE_SCALE = 1.35          # Blender's 16 px icons: shorter buttons, more zoom (build.TOOL_ZOOM) = larger icons


def _column(layout, scale=1.9):
    col = layout.column(align=True)
    col.scale_y = scale
    col.scale_x = scale
    return col


class BLENDA4D_PT_view_tabs(roles.RolePanel, bpy.types.Panel):
    bl_label = "Views"
    role = "VIEW_TABS"

    def draw(self, context):
        view_tabs(self, context)


class BLENDA4D_PT_view_tools(bpy.types.Panel):
    """The create column inside the viewport's own toolbar strip, which Blender keeps at a fixed width when the
    window is resized or a neighbouring edge is dragged (a separate area would stretch). The strip sits on the
    viewport's right edge (build.dress_view), beside the managers, where the create column belongs."""
    bl_space_type = "VIEW_3D"
    bl_region_type = "TOOLS"
    bl_label = "Blenda 4D Create"
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        from . import switch
        return switch.is_on()

    def draw(self, context):
        col = self.layout.column(align=True)           # joined buttons, a clear gap between groups
        col.scale_y = STRIP_SCALE_Y
        draw_create(col, group_gap=STRIP_GROUP_GAP, strip=True)


STRIP_SCALE_Y = 2.0          # square buttons in the strip, as tall as they are wide
STRIP_GROUP_GAP = 0.8


def _hide_blender_tools():
    """While Blenda 4D is on, Blender's own tool list leaves the toolbar strip to the tools column."""
    cls = getattr(bpy.types, "VIEW3D_PT_tools_active", None)
    if cls is None or "poll" in _saved_poll:
        return
    _saved_poll["poll"] = cls.__dict__.get("poll")

    def poll(c, context):
        from . import switch
        if switch.is_on():
            return False
        orig = _saved_poll.get("poll")
        return orig.__func__(c, context) if orig is not None else True
    cls.poll = classmethod(poll)
    _reregister(cls)                     # Blender reads a panel's poll when the class is registered


def _show_blender_tools():
    cls = getattr(bpy.types, "VIEW3D_PT_tools_active", None)
    if cls is None or "poll" not in _saved_poll:
        return
    orig = _saved_poll.pop("poll")
    if orig is None:
        del cls.poll
    else:
        cls.poll = orig
    _reregister(cls)


def _reregister(cls):
    try:
        bpy.utils.unregister_class(cls)
        bpy.utils.register_class(cls)
    except RuntimeError as ex:
        print("Blenda 4D: toolbar panel", ex)


_saved_poll = {}


def _p(label, icon, kind):
    return (label, icon, "blenda4d.add_primitive", {"kind": kind})


# The create column: each entry is one button; a group's button runs its current member on a click and opens the
# whole group on press-and-hold (Blender's hold-menu button, with its corner triangle). Members with no operator yet
# are listed greyed. Picking a member from the menu makes it the group's button.
CREATE_GROUPS = (
    ("null", [("Null", "EMPTY_AXIS", "object.empty_add", {"type": "PLAIN_AXES"})]),
    ("splines", [("Bezier Curve", "CURVE_BEZCURVE", "curve.primitive_bezier_curve_add", {}),
                 ("Circle", "CURVE_BEZCIRCLE", "curve.primitive_bezier_circle_add", {}),
                 ("NURBS Curve", "CURVE_NCURVE", "curve.primitive_nurbs_curve_add", {}),
                 ("NURBS Circle", "CURVE_NCIRCLE", "curve.primitive_nurbs_circle_add", {}),
                 ("Path", "CURVE_PATH", "curve.primitive_nurbs_path_add", {})]),
    ("shapes", [_p("Cube", "MESH_CUBE", "cube"), _p("Cylinder", "MESH_CYLINDER", "cylinder"), _p("Plane", "MESH_PLANE", "plane"),
                _p("Cyc Wall", "MESH_GRID", "cyc"), _p("Disc", "MESH_CIRCLE", "disc"), _p("Sphere", "MESH_UVSPHERE", "sphere"),
                _p("Capsule", "MESH_CAPSULE", "capsule"), _p("Cone", "MESH_CONE", "cone"), _p("Figure", "ARMATURE_DATA", "figure"),
                _p("Landscape", "RNDCURVE", "landscape"), _p("Oil Tank", "MESH_CAPSULE", "oiltank"), _p("Pyramid", "MESH_CONE", "pyramid"),
                _p("Platonic", "MESH_ICOSPHERE", "platonic"), _p("Tube", "MESH_CYLINDER", "tube"), _p("Torus", "MESH_TORUS", "torus"),
                _p("Bezier Patch", "SURFACE_NSURFACE", "bezier"), _p("Relief", "IMAGE_DATA", "relief"),
                _p("Teapot", "MESH_MONKEY", "teapot")]),
    ("text", [("Text", "OUTLINER_OB_FONT", "object.text_add", {}), ("MoText", "OUTLINER_OB_FONT", "blenda4d.add_kind", {"kind": "motext"})]),
    None,
    ("generators", [(n, i, None, {}) for n, i in (("Subdivision Surface", "MOD_SUBSURF"), ("Extrude", "MOD_SOLIDIFY"),
                    ("Lathe", "MOD_SCREW"), ("Loft", "MOD_SKIN"), ("Sweep", "MOD_CURVE"), ("Boolean", "MOD_BOOLEAN"),
                    ("Connect", "AUTOMERGE_OFF"), ("Symmetry", "MOD_MIRROR"), ("Instance", "OUTLINER_OB_GROUP_INSTANCE"),
                    ("Array", "MOD_ARRAY"), ("Remesh", "MOD_REMESH"), ("Reduce Polygons", "MOD_DECIM"),
                    ("Metaball", "META_BALL"))]),
    ("volume", [(n, i, None, {}) for n, i in (("Mesh to Volume", "VOLUME_DATA"), ("Volume to Mesh", "MOD_VOLUME_TO_MESH"))]),
    ("moclone", [(n, i, None, {}) for n, i in (("Cloner", "MOD_ARRAY"), ("Matrix", "LIGHTPROBE_VOLUME"), ("Fracture", "MOD_EXPLODE"),
                 ("Voronoi Fracture", "MOD_EXPLODE"), ("Tracer", "CURVE_PATH"))]),
    None,
    ("deformers", [(n, i, None, {}) for n, i in (("Bend", "MOD_SIMPLEDEFORM"), ("Bulge", "MOD_CAST"), ("Shear", "MOD_SIMPLEDEFORM"),
                   ("Taper", "MOD_SIMPLEDEFORM"), ("Twist", "MOD_SIMPLEDEFORM"), ("Lattice", "MOD_LATTICE"),
                   ("Shrinkwrap", "MOD_SHRINKWRAP"), ("Smooth", "MOD_SMOOTH"), ("Displace", "MOD_DISPLACE"), ("Wave", "MOD_WAVE"),
                   ("Bevel", "MOD_BEVEL"))]),
    ("effectors", [(n, i, None, {}) for n, i in (("Random Effector", "FORCE_TURBULENCE"), ("Delay Effector", "TIME"),
                   ("Step Effector", "IPO_CONSTANT"), ("Target Effector", "TRACKER"), ("Time Effector", "TIME"))]),
    None,
    ("fields", [(n, i, None, {}) for n, i in (("Linear Field", "FORCE_FORCE"), ("Spherical Field", "FORCE_FORCE"),
                ("Box Field", "FORCE_FORCE"), ("Random Field", "FORCE_TURBULENCE"))]),
    None,
    ("particles", [(n, i, None, {}) for n, i in (("Basic Emitter", "PARTICLES"), ("Mesh Emitter", "MOD_PARTICLES"), ("Spline Emitter", "PARTICLE_PATH"),
                   ("Particle Group", "PARTICLE_POINT"),
                   ("Gravity", "FORCE_FORCE"), ("Wind", "FORCE_WIND"), ("Turbulence", "FORCE_TURBULENCE"), ("Rotation", "FORCE_VORTEX"),
                   ("Attractor", "FORCE_MAGNETIC"), ("Field Force", "FORCE_HARMONIC"), ("Friction", "FORCE_DRAG"),
                   ("Color Mapper", "COLOR"), ("Data Mapper", "FCURVE"), ("Spin", "DRIVER_ROTATIONAL_DIFFERENCE"),
                   ("Kill", "X"), ("Collide", "MOD_PHYSICS"), ("Time Condition", "TIME"), ("Field Condition", "MOD_MASK"))]),
    None,
    ("environment", [(n, i, None, {}) for n, i in (("Sky", "WORLD"), ("Floor", "MESH_PLANE"), ("Background", "IMAGE_BACKGROUND"))]),
    ("camera", [("Camera", "OUTLINER_OB_CAMERA", "object.camera_add", {})]),
    ("lights", [("Area Light", "LIGHT_AREA", "object.light_add", {"type": "AREA"}),
                ("Point Light", "LIGHT_POINT", "object.light_add", {"type": "POINT"}),
                ("Spot Light", "LIGHT_SPOT", "object.light_add", {"type": "SPOT"}),
                ("Sun Light", "LIGHT_SUN", "object.light_add", {"type": "SUN"})]),
)
GROUPS = {g[0]: g[1] for g in CREATE_GROUPS if g}
_head = {}                                   # group -> index of the member last picked (shown as the button)


def _run(op, props):
    mod, fn = op.split(".")
    getattr(getattr(bpy.ops, mod), fn)("INVOKE_DEFAULT", **props)


class BLENDA4D_OT_create(bpy.types.Operator):
    bl_idname = "blenda4d.create"
    bl_label = "Create"
    bl_options = {"REGISTER", "UNDO"}
    group: bpy.props.StringProperty(options={"SKIP_SAVE"})
    index: bpy.props.IntProperty(default=-1, options={"SKIP_SAVE"})
    single: bpy.props.BoolProperty(options={"SKIP_SAVE"})     # a button of its own: the group's button stays as it is

    @classmethod
    def description(cls, context, props):
        members = GROUPS.get(props.group, [])
        i = props.index if props.index >= 0 else _head.get(props.group, 0)
        if not members:
            return ""
        tip = members[min(i, len(members) - 1)][0]
        return tip + ("\nPress and hold for more" if len(members) > 1 and props.index < 0 else "")

    def execute(self, context):
        members = GROUPS.get(self.group)
        if not members:
            return {"CANCELLED"}
        i = self.index if self.index >= 0 else _head.get(self.group, 0)
        label, icon, op, props = members[min(i, len(members) - 1)]
        if op is None:
            self.report({"INFO"}, label + ": not available yet")
            return {"CANCELLED"}
        if self.index >= 0 and not self.single:
            _head[self.group] = self.index
        _run(op, props)
        return {"FINISHED"}


GROUP_TIPS = {"null": "Empty objects that hold and move other objects", "splines": "Lines and curves to draw with",
              "shapes": "Ready-made spline shapes", "text": "Text objects: a text spline, or MoText", "generators": "Objects that build geometry from their children",
              "volume": "Volume objects", "moclone": "Clone objects in arrays, grids and patterns",
              "deformers": "Objects that bend, twist and shape their parent", "effectors": "Objects that move clones",
              "fields": "Areas that limit where an effect works",
              "particles": "Particles: emitters, groups, forces and mappers", "environment": "Floor, sky and background",
              "camera": "Cameras", "lights": "Lights"}


def _entry_kw(label, props, icon, group):
    """A create entry's icon: Modern's picture (icon_map.py) when it has one, else the group-tinted icon."""
    from . import icon_map, style
    return style.pic_kw(icon_map.for_entry(label, props), **icons.kw(icon, group))


def _group_menu(group):
    idname = "BLENDA4D_MT_create_" + group

    def draw(self, context):
        for i, (label, icon, op, props) in enumerate(GROUPS[group]):
            row = self.layout.row()
            row.enabled = op is not None
            o = row.operator("blenda4d.create", text=label, **_entry_kw(label, props, icon, group))
            o.group, o.index = group, i
    return type(idname, (bpy.types.Menu,), {"bl_idname": idname, "bl_label": group.title(), "draw": draw,
                                            "bl_description": GROUP_TIPS.get(group, f"Create {group}")})


GROUP_MENUS = [_group_menu(g) for g in GROUPS]


def draw_create(col, group_gap=0.8, strip=False):
    """The create column: one button per group (press and hold for the whole group)."""
    for g in CREATE_GROUPS:
        if g is None:
            col.separator(factor=group_gap)
            continue
        name, members = g
        label, icon, op, props = members[min(_head.get(name, 0), len(members) - 1)]
        ekw = _entry_kw(label, props, icon, name)
        cell = col.column(align=True) if strip else col.row(align=True)   # a column fills the strip's width
        cell.active = op is not None                   # nothing behind it yet: shown dimmed, menu still opens
        if len(members) > 1:
            o = cell.operator_menu_hold("blenda4d.create", text="", menu="BLENDA4D_MT_create_" + name, **ekw)
        else:
            o = cell.operator("blenda4d.create", text="", **ekw)
        o.group = name


NAV_ICONS = ("VIEW_PAN", "VIEW_ZOOM", "ORIENTATION_GIMBAL")     # Move, Zoom, Rotate; then the four-views button


def _nav_at(context, event):
    """Which navigation icon is under the mouse in a viewport's icon row: "PAN", "ZOOM", "ORBIT" or None. The icons sit
    at the right end of the row, one unit each, in front of the four-views button."""
    area = context.area
    if area is None or area.type != "VIEW_3D":
        return None
    x, y = event.mouse_x, event.mouse_y
    quad = bool(roles.areas(context.screen, "VIEW_TABS"))
    for r in area.regions:
        if r.type not in {"HEADER", "TOOL_HEADER"} or r.width < 2 or r.height < 2 or not (r.y <= y < r.y + r.height):
            continue
        if r.type == "HEADER" and not quad:                  # the tab row
            return None
        pr = context.preferences.system
        unit = 20 * pr.ui_scale * pr.pixel_size
        k = int((r.x + r.width - x - 8 * pr.ui_scale * pr.pixel_size) // unit)
        return {3: "PAN", 2: "ZOOM", 1: "ORBIT"}.get(k)
    return None


class BLENDA4D_OT_view_nav(bpy.types.Operator):
    """The viewport's Move, Zoom and Rotate icons: press on the icon and drag to move the view."""
    bl_idname = "blenda4d.view_nav"
    bl_label = "Navigate"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        how = _nav_at(context, event)
        area = context.area
        region = next((r for r in area.regions if r.type == "WINDOW"), None) if how else None
        if region is None:
            return {"PASS_THROUGH"}
        if how == "ZOOM":                                # Blender's own zoom jumps when the drag starts outside the view
            self.area, self.region, self.r3d = area, region, area.spaces.active.region_3d
            self.x0, self.y0, self.dist, self.steps = event.mouse_x, event.mouse_y, self.r3d.view_distance, 0
            context.window.cursor_modal_set("ZOOM_IN")
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        op = {"PAN": bpy.ops.view3d.move, "ORBIT": bpy.ops.view3d.rotate}[how]
        with context.temp_override(area=area, region=region, space_data=area.spaces.active):
            op("INVOKE_DEFAULT")
        return {"FINISHED"}

    def modal(self, context, event):
        """Zoom: drag right or up to zoom in, left or down to zoom out."""
        if event.type == "MOUSEMOVE":
            d = (event.mouse_x - self.x0) + (event.mouse_y - self.y0)
            try:
                if self.r3d.view_perspective == "CAMERA":        # through a camera: Blender's steps move the camera
                    want = int(d / 15)
                    with context.temp_override(area=self.area, region=self.region, space_data=self.area.spaces.active):
                        while self.steps != want:
                            step = 1 if want > self.steps else -1
                            bpy.ops.view3d.zoom(delta=step)
                            self.steps += step
                else:
                    self.r3d.view_distance = max(1e-4, self.dist * math.exp(-d * 0.006))
                self.area.tag_redraw()
            except ReferenceError:
                context.window.cursor_modal_restore()
                return {"CANCELLED"}
            return {"RUNNING_MODAL"}
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            if self.r3d.view_perspective != "CAMERA":
                self.r3d.view_distance = self.dist
            context.window.cursor_modal_restore()
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            context.window.cursor_modal_restore()
            return {"FINISHED"}
        return {"RUNNING_MODAL"}


_nav_keymaps = []


classes = (BLENDA4D_OT_view_nav, BLENDA4D_OT_set_mode, BLENDA4D_OT_shading, BLENDA4D_OT_overlay, BLENDA4D_OT_axis_lock, BLENDA4D_OT_toggle_column,
           BLENDA4D_OT_create, *GROUP_MENUS, BLENDA4D_PT_doc_tabs, BLENDA4D_PT_view_tabs, BLENDA4D_PT_palette, BLENDA4D_PT_palette_more, BLENDA4D_OT_palette_more)


# --- the two Select buttons (palette and tools column) light up together (GH #6) -------------------------------------
_last_tool = {}


def _tool_watch():
    """A tool picked anywhere (a button, a key) redraws every bar at once, so both Select buttons show it; before,
    the other bar only caught up once the mouse passed over it."""
    try:
        wm = bpy.context.window_manager
        for w in wm.windows:
            try:                                         # every mode's tool in this workspace: any change counts
                now = "|".join(f"{t.mode}:{t.idname}" for t in w.workspace.tools)
            except Exception:
                now = ""
            key = w.as_pointer()
            if _last_tool.get(key) != now:
                _last_tool[key] = now
                for a in w.screen.areas:
                    a.tag_redraw()
    except Exception:
        pass
    return 0.15


def register():
    icons.register()
    if not bpy.app.timers.is_registered(_tool_watch):
        bpy.app.timers.register(_tool_watch, first_interval=1.0, persistent=True)
    for c in classes:
        bpy.utils.register_class(c)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:                                               # area level: the icon row's own clicks reach it
        km = kc.keymaps.new(name="Screen Editing", space_type="EMPTY", region_type="WINDOW")
        _nav_keymaps.append((km, km.keymap_items.new(BLENDA4D_OT_view_nav.bl_idname, "LEFTMOUSE", "PRESS", head=True)))
    bpy.types.WindowManager.b4d_axis = bpy.props.BoolVectorProperty(description='Which axes moving, rotating and scaling may use: X, Y, Z', size=3, default=(True, True, True))
    override()
    _hide_blender_tools()
    from . import strip                                  # the create column, drawn into the viewport's toolbar strip
    strip.register()
    from . import fitzoom, toolcol
    toolcol.register()
    fitzoom.register()


def unregister():
    if bpy.app.timers.is_registered(_tool_watch):
        bpy.app.timers.unregister(_tool_watch)
    while _nav_keymaps:
        km, kmi = _nav_keymaps.pop()
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    from . import strip
    from . import fitzoom, toolcol
    fitzoom.unregister()
    toolcol.unregister()
    strip.unregister()
    _show_blender_tools()
    restore()
    del bpy.types.WindowManager.b4d_axis
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    icons.unregister()
