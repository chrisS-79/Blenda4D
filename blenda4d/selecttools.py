# SPDX-License-Identifier: GPL-3.0-or-later
"""Selection through geometry: Blenda's Rectangle, Live and Lasso Selection pick elements behind other
geometry too, as a motion-design layout expects, and an "Only Select Visible Elements" row on the tool's
page (Attribute Manager) restricts them to what you can see.

Blender's own selection tools only pick the front-most elements unless the viewport's X-Ray is on, and X-Ray
changes how the whole viewport looks. Blenda keeps the picture as it is: while Blenda mode is on, the three
tools' key maps answer with Blenda's own operators, which draw the rubber band, circle or lasso themselves
and then let Blender's own selection operator do the picking with the X-Ray flag turned on for that one
call only (turned off when "Only Select Visible Elements" is on). The flag is put back before the next
redraw, so nothing on screen changes. Hidden elements (H) stay unpickable, as in Blender.

With whole objects, Blender's own pick already takes objects behind others (its bounding-box rule), and hidden
objects cannot be selected at all in current Blender, so they stay unpickable here too. With "Only Select
Visible Elements" on, that pick cannot depth-test, so Blenda picks the visible objects itself: a ray from the
view through sample points of an object's projected box must meet the object itself first.

Everything Blenda changes here is put back when Blenda mode goes off: the key maps get their original
operators again. In modes Blenda does not handle (sculpting, painting, ...), the operators hand the gesture
straight back to Blender's own.

handles.py answers the rectangle drag with its own watch (it adds the drawn shapes a frame crosses, such as a
field's outline); while this module answers the drag that watch is muted, and the box operator keeps its
behavior: the drawn shapes are still taken, shift and ctrl still add and subtract, and the gesture is one undo
step."""
import bpy
from mathutils import Vector

# the tool -> (Blender's selection operator, Blenda's operator)
TOOLS = {
    "builtin.select_box": ("view3d.select_box", "blenda4d.select_box"),
    "builtin.select_circle": ("view3d.select_circle", "blenda4d.select_circle"),
    "builtin.select_lasso": ("view3d.select_lasso", "blenda4d.select_lasso"),
}
TOOL_IDS = tuple(TOOLS)
FORWARD = {op: mine for op, mine in TOOLS.values()}     # Blender's operator -> Blenda's
BACK = {mine: op for op, mine in FORWARD.items()}
PREFIX = "3D View Tool: Select"          # the key maps of the three tools, and their "(fallback)" twins

_swapped = {}                            # keyconfig name -> True while its items point at Blenda
_last_kc = [""]
_live = [False]                          # False once unregistered: running modals step out of the way


def _handled(context):
    """Modes Blenda's operators take over: whole objects and every kind of element editing."""
    return context.mode == "OBJECT" or context.mode.startswith("EDIT")


def _tool_props(context, op):
    """The active tool's own settings for the selection operator (its Mode row, the circle's radius)."""
    try:
        tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
        if tool is None or tool.idname not in TOOLS:
            return None
        return tool.operator_properties(op)
    except Exception:
        return None


def _xray(context, area):
    """(shading, attribute, wanted value): the flag that makes picking see through geometry, forced per
    the option. Wireframe shading has its own flag."""
    sh = area.spaces.active.shading
    attr = "show_xray_wireframe" if sh.type == "WIREFRAME" else "show_xray"
    return sh, attr, not getattr(context.scene, "b4d_only_visible", False)


def _run(context, win, area, region, fn):
    """Run fn() (a call of Blender's selection operator) with the X-Ray flag forced for that one call,
    then put the flag back before anything redraws."""
    sh, attr, want = _xray(context, area)
    old = getattr(sh, attr)
    if old != want:
        setattr(sh, attr, want)
    try:
        with bpy.context.temp_override(window=win, area=area, region=region):
            fn()
    finally:
        if old != want:
            setattr(sh, attr, old)


# --- whole objects: what the gesture covers, and what is not hidden behind something else ----------------------
def _projected(ob, region, rv3d):
    """The object's bounding box corners in region pixels (None when behind the view)."""
    from bpy_extras import view3d_utils
    pts = []
    for corner in ob.bound_box:
        p = view3d_utils.location_3d_to_region_2d(region, rv3d, ob.matrix_world @ Vector(corner))
        if p is not None:
            pts.append((p.x, p.y))
    return pts


def _inside_box(pts, rect):
    x0, y0, x1, y1 = rect
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return bool(pts) and min(xs) <= x1 and max(xs) >= x0 and min(ys) <= y1 and max(ys) >= y0


def _inside_circle(pts, cx, cy, radius):
    if not pts:
        return False
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    dx = max(min(xs) - cx, 0, cx - max(xs))
    dy = max(min(ys) - cy, 0, cy - max(ys))
    return dx * dx + dy * dy <= radius * radius


def _inside_poly(pts, poly):
    """Any corner inside the lasso, or the lasso's middle inside the projected box."""
    if not pts:
        return False
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    bx = (min(xs), min(ys), max(xs), max(ys))

    def in_poly(x, y):
        inside = False
        j = len(poly) - 1
        for i in range(len(poly)):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
        return inside

    if any(in_poly(x, y) for x, y in pts):
        return True
    cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
    return in_poly(cx, cy)


def _seen(context, deps, region, rv3d, ob, pts):
    """True when the object is not hidden behind something else: a ray from the view through a sample point of
    its projected box meets the object itself first, or meets nothing at all (nothing stands in front of it)."""
    from bpy_extras import view3d_utils
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    samples = [(cx, cy)] + [((cx + x) / 2, (cy + y) / 2)
                            for x, y in ((min(xs), min(ys)), (max(xs), min(ys)),
                                         (min(xs), max(ys)), (max(xs), max(ys)))]
    other = False
    for x, y in samples:
        origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, (x, y))
        direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, (x, y))
        for _ in range(4):                       # through an eye-hidden object: it cannot occlude what is picked
            hit, loc, _nor, _idx, hob, _mat = context.scene.ray_cast(deps, origin, direction)
            if not hit:
                break
            if hob is not None and hob.original == ob:
                return True
            if hob is None or not (hob.original.hide_get() or hob.original.hide_viewport):
                other = True
                break
            origin = loc + direction * 1e-4
    return not other


def _visible_objects(context, region, area, test):
    """The objects the gesture's test accepts that are not occluded. Hidden objects are left out (Blender
    refuses to select them at all); an object behind another is left out too, which Blender's own object pick
    cannot do."""
    deps = context.evaluated_depsgraph_get()
    rv3d = area.spaces.active.region_3d
    out = []
    for ob in context.view_layer.objects:
        if ob.hide_get() or ob.hide_viewport:
            continue
        pts = _projected(ob, region, rv3d)
        if pts and test(pts) and _seen(context, deps, region, rv3d, ob, pts):
            out.append(ob)
    return out


def _apply_objects(context, objs, mode):
    """Select exactly these objects, per the gesture's mode (used when only visible elements are picked:
    Blender's own object pick cannot depth-test). Hidden objects are skipped: they hold no selection."""
    for ob in context.view_layer.objects:
        if ob.hide_get() or ob.hide_viewport:
            continue
        if mode == "SET":
            ob.select_set(ob in objs)
        elif mode == "ADD":
            if ob in objs:
                ob.select_set(True)
        elif mode == "SUB":
            if ob in objs:
                ob.select_set(False)
        elif mode == "AND" and ob not in objs:
            ob.select_set(False)


def _catch_shapes(context, region, area, rect, mode):
    """The drawn shapes (a field's outline, ...) a rectangle crosses are taken too, as handles.py's own
    Rectangle Selection watch did before this module answered the drag. Returns True when one was taken."""
    from . import handles
    if context.mode != "OBJECT" or not handles.OUTLINES:
        return False
    x0, y0, x1, y1 = (int(round(v)) for v in rect)
    try:
        hits = handles._box_hits(context, region, area.spaces.active.region_3d,
                                 min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    except Exception:
        return False
    if hits and mode != "AND":
        handles._select(hits, "SUB" if mode == "SUB" else "ADD", context.view_layer)
        return True
    return False


# --- the operators ---------------------------------------------------------------------------------------------
class _Select:
    # UNDO (not a hand-rolled undo_push from the modal): Blender pushes one step per gesture through its
    # regular path when the operator finishes, in every mode, which is what Blender's own select tools do.
    bl_options = {"INTERNAL", "UNDO"}
    op = ""                                 # Blender's selection operator, set by each subclass
    tool = ""                               # the built-in tool whose key map this answers

    def _props(self, context):
        return _tool_props(context, self.op)

    def _read_mode(self, context):
        props = self._props(context)
        return getattr(props, "mode", "SET") if props else "SET"

    def _gesture_mode(self, context, event):
        """The mode this gesture picks with: the tool's own Mode row by default."""
        return self._read_mode(context)

    def invoke(self, context, event):
        if not _live[0]:
            return {"CANCELLED"}
        if not _handled(context):
            # sculpting, painting, posing, ...: hand the gesture straight back to Blender's own operator, which
            # keeps it (we step out of the way so our modal never runs half-initialized). CANCELLED, not
            # FINISHED: the gesture is Blender's own and pushes its own undo step; ours must not add one.
            mod, name = self.op.split(".")
            try:
                getattr(getattr(bpy.ops, mod), name)("INVOKE_DEFAULT")
            except Exception:
                pass
            return {"CANCELLED"}
        self._win = context.window
        self._area = context.area
        self._region = context.region
        self._handle = None
        self._mode = self._gesture_mode(context, event)
        self._begin(context, event)
        self._handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), "WINDOW", "POST_PIXEL")
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _end(self, context):
        if self._handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self._handle, "WINDOW")
            self._handle = None
            self._area.tag_redraw()

    def cancel(self, context):
        self._end(context)

    def _finish(self, context, event):
        pass                                      # box and lasso pick on the release; the circle has nothing to do

    def modal(self, context, event):
        if not _live[0]:                          # Blenda mode went off mid-drag: leave no zombie modal behind
            self._end(context)
            return {"CANCELLED"}
        if event.type == "MOUSEMOVE":
            try:
                self._move(context, event)
            except ReferenceError:                # the area is gone (workspace switch): drop the gesture
                self._end(context)
                return {"CANCELLED"}
        elif event.type == "LEFTMOUSE" and event.value == "RELEASE":
            try:
                self._finish(context, event)
            except ReferenceError:
                pass
            self._end(context)
            return {"FINISHED"}
        elif event.type == "LEFTMOUSE" and event.value == "PRESS":
            # a new press means the last gesture's release never reached us (focus lost mid-drag): a modal
            # that stays would swallow the UI, so step out of the way instead
            self._end(context)
            return {"CANCELLED"}
        elif event.type in {"ESC", "RIGHTMOUSE"}:
            self._end(context)
            return {"CANCELLED"}
        return {"PASS_THROUGH"}                   # never swallow keys or clicks the gesture does not own

    def _draw(self):
        area, region = bpy.context.area, bpy.context.region
        if area is None or region is None:
            return
        try:                                     # RNA wrappers are not identical objects: compare pointers
            if area.as_pointer() != self._area.as_pointer() or region.as_pointer() != self._region.as_pointer():
                return
        except ReferenceError:
            return
        self._paint()


class BLENDA4D_OT_select_box(_Select, bpy.types.Operator):
    bl_idname = "blenda4d.select_box"
    bl_label = "Rectangle Selection"
    bl_description = ("Drag a rectangle to select elements, through geometry too "
                      "unless 'Only Select Visible Elements' is on")
    op = "view3d.select_box"
    tool = "builtin.select_box"

    def _gesture_mode(self, context, event):
        # as handles.py's own Rectangle Selection watch read them: shift adds, ctrl subtracts, both intersect
        return ("AND" if event.shift and event.ctrl else "ADD" if event.shift
                else "SUB" if event.ctrl else "SET")

    def _begin(self, context, event):
        self._start = (event.mouse_region_x, event.mouse_region_y)
        self._cur = self._start

    def _move(self, context, event):
        self._cur = (event.mouse_region_x, event.mouse_region_y)
        self._area.tag_redraw()

    def _finish(self, context, event):
        x0, y0 = self._start
        x1, y1 = event.mouse_region_x, event.mouse_region_y
        rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        win, area, region = self._win, self._area, self._region
        if context.mode == "OBJECT" and getattr(context.scene, "b4d_only_visible", False):
            # Blender's own object pick cannot depth-test: pick the visible objects ourselves
            objs = _visible_objects(context, region, area, lambda pts: _inside_box(pts, rect))
            _apply_objects(context, objs, self._mode)
        else:
            def run():
                bpy.ops.view3d.select_box(xmin=int(rect[0]), ymin=int(rect[1]),
                                          xmax=int(rect[2]), ymax=int(rect[3]),
                                          mode=self._mode, wait_for_input=False)
            _run(context, win, area, region, run)
        if context.mode == "OBJECT":
            _catch_shapes(context, region, area, rect, self._mode)

    def _paint(self):
        from . import anim
        x0, y0 = self._start
        x1, y1 = self._cur
        rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        anim.rect(rect[0], rect[1], rect[2], rect[3], (1.0, 1.0, 1.0, 0.08))
        anim.lines([(rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3]),
                    (rect[0], rect[1])], (1.0, 1.0, 1.0, 0.9), 1.0)


class BLENDA4D_OT_select_circle(_Select, bpy.types.Operator):
    bl_idname = "blenda4d.select_circle"
    bl_label = "Live Selection"
    bl_description = ("Paint a selection with a circle, through geometry too "
                      "unless 'Only Select Visible Elements' is on")
    op = "view3d.select_circle"
    tool = "builtin.select_circle"

    def _begin(self, context, event):
        props = self._props(context)
        self._radius = getattr(props, "radius", 25) if props else 25
        self._cur = (event.mouse_region_x, event.mouse_region_y)
        self._last = self._cur
        self._apply(context, self._cur, self._mode)

    def _apply(self, context, pos, mode):
        win, area, region = self._win, self._area, self._region
        x, y = int(pos[0]), int(pos[1])
        if context.mode == "OBJECT" and getattr(context.scene, "b4d_only_visible", False):
            objs = _visible_objects(context, region, area,
                                    lambda pts: _inside_circle(pts, x, y, self._radius))
            _apply_objects(context, objs, mode)
            return

        def run():
            bpy.ops.view3d.select_circle(x=x, y=y, radius=int(self._radius), mode=mode, wait_for_input=False)
        _run(context, win, area, region, run)

    def _move(self, context, event):
        self._cur = (event.mouse_region_x, event.mouse_region_y)
        if abs(self._cur[0] - self._last[0]) + abs(self._cur[1] - self._last[1]) < 2:
            return                                       # sub-pixel jitter: not worth a picking round-trip
        self._last = self._cur
        # the first application uses the tool's mode; painting on adds to it (subtract keeps subtracting)
        mode = "ADD" if self._mode in ("SET", "AND") else self._mode
        self._apply(context, self._cur, mode)
        self._area.tag_redraw()

    def _paint(self):
        from . import anim
        import math
        cx, cy = self._cur
        r = self._radius
        pts = [(cx + r * math.cos(2 * math.pi * i / 32), cy + r * math.sin(2 * math.pi * i / 32))
               for i in range(33)]
        anim.polyline(pts, (1.0, 1.0, 1.0, 0.9), 1.0)


class BLENDA4D_OT_select_lasso(_Select, bpy.types.Operator):
    bl_idname = "blenda4d.select_lasso"
    bl_label = "Lasso Selection"
    bl_description = ("Draw a freehand loop to select elements, through geometry too "
                      "unless 'Only Select Visible Elements' is on")
    op = "view3d.select_lasso"
    tool = "builtin.select_lasso"

    def _begin(self, context, event):
        self._path = [(event.mouse_region_x, event.mouse_region_y)]

    def _move(self, context, event):
        self._path.append((event.mouse_region_x, event.mouse_region_y))
        if len(self._path) > 2048:             # a lost release must not grow the drawn path without bound
            self._path = self._path[::2]
        self._area.tag_redraw()

    def _finish(self, context, event):
        self._path.append((event.mouse_region_x, event.mouse_region_y))
        path = [{"name": "", "loc": (int(x), int(y)), "time": i} for i, (x, y) in enumerate(self._path)]
        win, area, region = self._win, self._area, self._region
        if context.mode == "OBJECT" and getattr(context.scene, "b4d_only_visible", False):
            objs = _visible_objects(context, region, area, lambda pts: _inside_poly(pts, self._path))
            _apply_objects(context, objs, self._mode)
        else:
            props = self._props(context)
            extra = {}
            if props is not None:                # the Tool tab's smooth-stroke rows, as Blender would use them
                for name in ("use_smooth_stroke", "smooth_stroke_factor", "smooth_stroke_radius"):
                    if hasattr(props, name):
                        extra[name] = getattr(props, name)

            def run():
                bpy.ops.view3d.select_lasso(path=path, mode=self._mode, **extra)
            _run(context, win, area, region, run)

    def _paint(self):
        from . import anim
        anim.polyline(self._path, (1.0, 1.0, 1.0, 0.9), 1.5)


classes = (BLENDA4D_OT_select_box, BLENDA4D_OT_select_circle, BLENDA4D_OT_select_lasso)


# --- the key maps -----------------------------------------------------------------------------------------------
def _swap(kc, on):
    """Point the three tools' key map items at Blenda's operators (on) or back at Blender's (off)."""
    table = FORWARD if on else BACK
    for km in kc.keymaps:
        if not km.name.startswith(PREFIX):
            continue
        for item in km.keymap_items:
            new = table.get(item.idname)
            if new:
                item.idname = new


def _mute_box_watch(mute):
    """handles.py answers the rectangle drag with its own watch (it adds the drawn shapes a frame crosses);
    while this module's operators answer the drag, that watch is muted, and put back on the way out."""
    from . import handles
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:
        return
    for name in handles._BOX_KEYMAPS:
        km = kc.keymaps.get(name)
        if km is None:
            continue
        for item in km.keymap_items:
            if item.idname == "blenda4d.box_watch":
                try:
                    item.active = not mute
                except ReferenceError:
                    pass


def _watch():
    """Follow the active key configuration: swap it in when it changes, put the old one back."""
    wm = bpy.context.window_manager
    if wm is None or wm.keyconfigs is None:
        return None
    kc = wm.keyconfigs.active
    name = kc.name if kc is not None else ""
    if name != _last_kc[0]:
        old = wm.keyconfigs.get(_last_kc[0]) if _last_kc[0] else None
        if old is not None and _swapped.pop(old.name, None):
            _swap(old, False)
        _last_kc[0] = name
        if kc is not None:
            _swap(kc, True)
            _swapped[kc.name] = True
            _mute_box_watch(True)
    return 0.5


def register():
    _live[0] = True
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.b4d_only_visible = bpy.props.BoolProperty(
        name="Only Select Visible Elements",
        description="Rectangle, Live and Lasso Selection pick elements behind other geometry too. "
                    "On: only the elements you can see are picked",
        default=False)
    wm = bpy.context.window_manager
    if wm is not None and wm.keyconfigs is not None:
        kc = wm.keyconfigs.active
        if kc is not None:
            _swap(kc, True)
            _swapped[kc.name] = True
            _last_kc[0] = kc.name
        _mute_box_watch(True)
        if not bpy.app.timers.is_registered(_watch):
            bpy.app.timers.register(_watch, first_interval=0.5, persistent=True)


def unregister():
    _live[0] = False                           # running modals cancel themselves on their next event
    if bpy.app.timers.is_registered(_watch):
        bpy.app.timers.unregister(_watch)
    _mute_box_watch(False)
    wm = bpy.context.window_manager
    if wm is not None and wm.keyconfigs is not None:
        for name in list(_swapped):
            kc = wm.keyconfigs.get(name)
            if kc is not None:
                _swap(kc, False)
        _swapped.clear()
        _last_kc[0] = ""
    del bpy.types.Scene.b4d_only_visible
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
