# SPDX-License-Identifier: GPL-3.0-or-later
"""Modern: palettes you arrange yourself. The command bar, the tools column and the create column each have a gripper
(the dots at their start). Click it for the palette's menu:

- Edit Palette: drag a button to another place, or off the palette to take it away. Right-click a button for a gap
  before or after it. Esc, Enter or the gripper again when done.
- Add Buttons: every button the palette can hold that it does not show now. Click one and it rides on the pointer;
  click in the palette where it goes (or drag it there and let go).
- Reset Palette: back to Blenda's own arrangement.

What you arrange is kept with the workspace (so in the file, and in a saved layout: layouts.py). Classic always shows
the palettes as Blenda made them and has no gripper.

A palette is a flat list of button ids with "" for a gap between groups. The palettes' own code (bars.palette_groups,
toolcol._items, strip._items) builds its default buttons and passes them through arrange()."""
import json

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import roles

KEY = "b4d_palettes"          # workspace: JSON {palette: {"order": [id or ""], "known": [default ids when saved]}}
TITLES = {"COMMANDS": "Command Bar", "TOOLS": "Tools Column", "TOOLS_MODEL": "Modeling Tools Column",
          "TOOLS_SCULPT": "Sculpt Tools Column", "CREATE": "Create Column"}
GRIP_ID = "_grip"
LINE = (0.55, 0.72, 0.95, 1.0)           # the insertion mark and the outline: Modern's steel blue, a little brighter
OUTLINE = (0.62, 0.58, 1.0, 0.55)
HINT_BG = (0.11, 0.11, 0.11, 0.95)
HINT = (0.88, 0.88, 0.88, 1.0)

_defaults = {}                # palette -> its default ids, as last built
_edit = {}                    # the palette being edited: key, window, drag (id), carry (id), cell (id), mx, my
_menu = {"key": None}         # the palette whose gripper menu is open
_handles = []


def modern():
    from . import style
    return style.is_modern()


def _ws(window):
    return getattr(window, "workspace", None) if window is not None else None


def _all(window):
    ws = _ws(window)
    try:
        got = json.loads(ws.get(KEY, "{}")) if ws is not None else {}
    except (TypeError, ValueError):
        got = {}
    return got if isinstance(got, dict) else {}


def everything(window):
    """All of this workspace's arrangements (for a saved layout)."""
    return _all(window)


def put_everything(window, data):
    ws = _ws(window)
    if ws is not None:
        ws[KEY] = json.dumps(data if isinstance(data, dict) else {})


def saved(window, key):
    entry = _all(window).get(key)
    return entry if isinstance(entry, dict) and isinstance(entry.get("order"), list) else None


def store(window, key, order):
    data = _all(window)
    data[key] = {"order": tidy(order), "known": list(_defaults.get(key, []))}
    put_everything(window, data)
    _redraw(window)


def reset(window, key):
    data = _all(window)
    data.pop(key, None)
    put_everything(window, data)
    _redraw(window)


def tidy(order):
    """No gap at either end, never two gaps together."""
    out = []
    for i in order:
        if i == "" and (not out or out[-1] == ""):
            continue
        out.append(i)
    while out and out[-1] == "":
        out.pop()
    return out


def ids(items, ident):
    return [("" if it is None else ident(it)) for it in items]


def arrange(window, key, items, ident, extra=None):
    """The palette's buttons as you arranged them: `items` is its default list (None for a gap), ident(item) gives a
    button's id and extra(id) builds a button that is not among the defaults (one you added), or None. Classic, or
    nothing arranged: the defaults as they are."""
    _defaults[key] = [i for i in ids(items, ident) if i]
    drag = _edit.get("drag") if _edit.get("key") == key else None
    if not modern():
        return items
    entry = saved(window, key)
    if entry is None:
        return [it for it in items if it is None or ident(it) != drag] if drag else items
    by = {ident(it): it for it in items if it is not None}
    known = set(entry.get("known") or ())
    out = []
    for i in entry["order"]:
        if i == "":
            out.append(None)
        elif i in by:
            out.append(by.pop(i))
        elif extra is not None:
            it = extra(i)
            if it is not None:
                out.append(it)
    for it in items:                                       # buttons Blenda added since you arranged: at the end
        if it is not None and ident(it) in by and ident(it) not in known:
            out.append(it)
    out = [it for it in out if it is None or ident(it) != drag]
    clean = []
    for it in out:
        if it is None and (not clean or clean[-1] is None):
            continue
        clean.append(it)
    while clean and clean[-1] is None:
        clean.pop()
    return clean


def current(window, key):
    """The ids the palette shows now (the dragged button left out)."""
    entry = saved(window, key) if modern() else None
    if entry is not None:
        return list(entry["order"])
    return list(_ordered_defaults.get(key, _defaults.get(key, [])))


_ordered_defaults = {}        # palette -> default ids with "" gaps (set by the palettes as they build)


def note_defaults(key, items, ident):
    _ordered_defaults[key] = ids(items, ident)


# --- which palette, where ---------------------------------------------------------------------------------------------
def tool_key(window=None):
    from . import modeltools, sculpttools
    window = window or bpy.context.window
    if sculpttools.active(window):
        return "TOOLS_SCULPT"
    if modeltools.active(window):
        return "TOOLS_MODEL"
    return "TOOLS"


def cells(window, key):
    """[(area, region, [(x0, y0, x1, y1, id)])] in region pixels: where the palette's buttons are now."""
    out = []
    if key.startswith("TOOLS"):
        from . import toolcol
        boxes = toolcol._layout(window)
        for a, r, _w, _t in toolcol.columns(window):
            here = [(b[0], b[1], b[2], b[3], tool_ident(b[4])) for b in boxes.get(a.as_pointer(), [])]
            if here:
                out.append((a, r, here))
    elif key == "CREATE":
        from . import strip
        ptr = strip._state.get("region")
        for a in window.screen.areas:
            for r in a.regions:
                if r.as_pointer() == ptr:
                    out.append((a, r, [(b[0], b[1], b[2], b[3], b[4]["group"]) for b in strip._state.get("boxes", [])
                                       if "group" in b[4]]))   # the pinned foot button is not a palette cell
    elif key == "COMMANDS":
        from . import bars
        got = bars.palette_cells(window)
        if got:
            out.append(got)
    return out


def tool_ident(it):
    return it.get("tool") or it.get("label")


def grip_hit(window, key, mx, my):
    """Is window position mx, my on this palette's gripper?"""
    for a, r, rect in grips(window, key):
        x, y = mx - r.x, my - r.y
        if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
            return True
    return False


def grips(window, key):
    """[(area, region, (x0, y0, x1, y1))] of the palette's gripper, region pixels (Modern only)."""
    if not modern():
        return []
    s = bpy.context.preferences.system.ui_scale
    out = []
    if key.startswith("TOOLS"):
        from . import toolcol
        for a, r, w, top in toolcol.columns(window):
            y1 = top - toolcol.TOP * s
            out.append((a, r, (0, y1 - toolcol.GRIP * s, w, y1)))
            break
    elif key == "CREATE":
        from . import strip
        for a, r, _c in cells(window, "CREATE"):
            y1 = r.height - strip._inset_of(a, r) - strip.TOP * s + strip._state.get("scroll", 0.0)
            out.append((a, r, (0, y1 - strip.GRIP * s, r.width, y1)))
    return out


def draw_grip(x0, y0, x1, y1, color=(0.45, 0.45, 0.45, 1.0)):
    """Six dots in a row of three pairs, centred in the box: the palette's gripper."""
    s = bpy.context.preferences.system.ui_scale
    d = max(2.0, round(2 * s))
    gap = 4 * s
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    pts = []
    for i in (-1, 0, 1):
        for j in (-0.5, 0.5):
            x, y = cx + i * gap - d / 2, cy + j * gap - d / 2
            pts += [(x, y), (x + d, y), (x + d, y + d), (x, y), (x + d, y + d), (x, y + d)]
    _tris(pts, color)


# --- the editor -------------------------------------------------------------------------------------------------------
def editing(key=None):
    return bool(_edit) and (key is None or _edit.get("key") == key or (key == "TOOLS" and str(_edit.get("key")).startswith("TOOLS")))


def _redraw(window):
    if window is None:
        return
    for a in window.screen.areas:
        a.tag_redraw()


def _slot(window, key, mx, my):
    """(order index to insert at, (region, x0, y0, x1, y1) of the mark) for a drop at window position mx, my, or
    (None, None) off the palette."""
    order = current(window, key)
    drag = _edit.get("drag")
    pos = [n for n, i in enumerate(order) if i and i != drag]  # order index of each shown button, in drawing order
    best = None
    k = 0
    pad = 24 * bpy.context.preferences.system.ui_scale
    for a, r, boxes in cells(window, key):
        x, y = mx - r.x, my - r.y
        if boxes:
            lo_x, hi_x = min(b[0] for b in boxes) - pad, max(b[2] for b in boxes) + pad
            lo_y, hi_y = min(b[1] for b in boxes) - pad, max(b[3] for b in boxes) + pad
            inside = lo_x <= x <= hi_x and lo_y <= y <= hi_y
        else:
            inside = 0 <= x <= r.width and 0 <= y <= r.height
        if not inside:
            k += len(boxes)
            continue
        across = key == "COMMANDS"
        for b in boxes:
            if k >= len(pos):
                break
            n = pos[k]
            if across:
                cands = ((abs(x - b[0]), n, (r, b[0] - 1, b[1], b[0] + 1, b[3])),
                         (abs(x - b[2]), n + 1, (r, b[2] - 1, b[1], b[2] + 1, b[3])))
            else:
                cands = ((abs(y - b[3]), n, (r, b[0], b[3] - 1, b[2], b[3] + 1)),
                         (abs(y - b[1]), n + 1, (r, b[0], b[1] - 1, b[2], b[1] + 1)))
            for c in cands:
                if best is None or c[0] < best[0]:
                    best = c
            k += 1
        if not boxes:
            best = (0, len(order), (r, 0, 0, 0, 0))
    if best is None:
        return None, None
    return best[1], best[2]


def _drop(window, key, idx, bid):
    order = [i for i in current(window, key) if i != bid]
    full = current(window, key)
    # idx counts in the order with the dragged button still in it: shift for its removal
    if bid in full and full.index(bid) < idx:
        idx -= 1
    order.insert(max(0, min(idx, len(order))), bid)
    store(window, key, order)


def _remove(window, key, bid):
    store(window, key, [i for i in current(window, key) if i != bid])


def gap(window, key, bid, where):
    order = current(window, key)
    if bid not in order:
        return
    n = order.index(bid)
    if where == "BEFORE":
        if n and order[n - 1] == "":
            order.pop(n - 1)
        else:
            order.insert(n, "")
    else:
        if n + 1 < len(order) and order[n + 1] == "":
            order.pop(n + 1)
        else:
            order.insert(n + 1, "")
    store(window, key, order)


class BLENDA4D_OT_palette_edit(bpy.types.Operator):
    bl_idname = "blenda4d.palette_edit"
    bl_label = "Edit Palette"
    bl_description = "Drag this palette's buttons to new places, or off it to take them away. Esc or Enter when done"
    bl_options = {"INTERNAL"}
    palette: bpy.props.StringProperty(options={"SKIP_SAVE"})
    carry: bpy.props.StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return modern() and context.window is not None

    def invoke(self, context, event):
        key = self.palette or _menu.get("key")
        if not key:
            return {"CANCELLED"}
        if _edit:
            if _edit.get("key") == key and not self.carry:     # the gripper again: done
                _finish()
                return {"FINISHED"}
            _finish()
        _edit.update(key=key, window=context.window, drag=None, carry=self.carry or None, mx=event.mouse_x,
                     my=event.mouse_y, moved=False, pressed=None, cell=None)
        self._window = context.window
        context.window_manager.modal_handler_add(self)
        _redraw(self._window)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if not _edit or _edit.get("window") != self._window:
            return {"FINISHED"}
        key = _edit["key"]
        if event.type in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            _edit.update(mx=event.mouse_x, my=event.mouse_y)
            p = _edit.get("pressed")
            if p and not _edit.get("drag") and abs(event.mouse_x - p[1]) + abs(event.mouse_y - p[2]) > 6:
                _edit["drag"] = p[0]                      # pressed and moved: the button comes off and follows
            _redraw(self._window)
            return {"RUNNING_MODAL"}
        if event.type in {"ESC", "RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            if _edit.get("carry"):
                _edit["carry"] = None
                _redraw(self._window)
                return {"RUNNING_MODAL"}
            _finish()
            return {"FINISHED"}
        if event.type == "WINDOW_DEACTIVATE":
            _finish()
            return {"FINISHED"}
        if event.type == "LEFTMOUSE":
            mx, my = event.mouse_x, event.mouse_y
            if event.value == "PRESS":
                if grip_hit(self._window, key, mx, my) or (key == "COMMANDS" and _command_grip(self._window, mx, my)):
                    _finish()
                    return {"FINISHED"}
                if _edit.get("carry"):
                    idx, _mark = _slot(self._window, key, mx, my)
                    if idx is not None:
                        _drop(self._window, key, idx, _edit["carry"])
                    _edit["carry"] = None
                    _redraw(self._window)
                    return {"RUNNING_MODAL"}
                bid = _button_at(self._window, key, mx, my)
                if bid is None:
                    return {"PASS_THROUGH"} if not _over(self._window, key, mx, my) else {"RUNNING_MODAL"}
                _edit["pressed"] = (bid, mx, my)
                return {"RUNNING_MODAL"}
            if event.value == "RELEASE":
                drag, _edit["pressed"] = _edit.get("drag"), None
                if drag:
                    idx, _mark = _slot(self._window, key, mx, my)
                    _edit["drag"] = None
                    if idx is None:
                        _remove(self._window, key, drag)  # let go off the palette: it is taken away
                    else:
                        _drop(self._window, key, idx, drag)
                    _redraw(self._window)
                    return {"RUNNING_MODAL"}
                return {"RUNNING_MODAL"} if _over(self._window, key, mx, my) else {"PASS_THROUGH"}
        if event.type == "RIGHTMOUSE" and event.value == "PRESS":
            bid = _button_at(self._window, key, event.mouse_x, event.mouse_y)
            if bid is not None:
                _edit["cell"] = bid
                bpy.ops.wm.call_menu(name="BLENDA4D_MT_palette_cell")
                return {"RUNNING_MODAL"}
        if _over(self._window, key, event.mouse_x, event.mouse_y) and event.type in {
                "LEFTMOUSE", "RIGHTMOUSE", "MIDDLEMOUSE"}:
            return {"RUNNING_MODAL"}                       # the palette's own buttons do not act while it is edited
        return {"PASS_THROUGH"}

    def cancel(self, context):
        _finish()


def _finish():
    window = _edit.get("window")
    _edit.clear()
    _redraw(window)


def _button_at(window, key, mx, my):
    for a, r, boxes in cells(window, key):
        x, y = mx - r.x, my - r.y
        for b in boxes:
            if b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                return b[4]
    return None


def _over(window, key, mx, my):
    for a, r, boxes in cells(window, key):
        if not boxes:
            continue
        x, y = mx - r.x, my - r.y
        if min(b[0] for b in boxes) <= x <= max(b[2] for b in boxes) and min(b[1] for b in boxes) <= y <= max(b[3] for b in boxes):
            return True
    return False


def _command_grip(window, mx, my):
    from . import bars
    g = bars.palette_grip(window)
    if g is None:
        return False
    r, (x0, y0, x1, y1) = g
    return x0 <= mx - r.x <= x1 and y0 <= my - r.y <= y1


# --- the overlay: an outline round the palette, the mark where a button goes, the button on the pointer -------------
def _tris(pts, color):
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    sh.bind()
    sh.uniform_float("color", color)
    batch_for_shader(sh, "TRIS", {"pos": pts}).draw(sh)
    gpu.state.blend_set("NONE")


def _rect(x0, y0, x1, y1, color):
    _tris([(x0, y0), (x1, y0), (x1, y1), (x0, y0), (x1, y1), (x0, y1)], color)


def _frame(x0, y0, x1, y1, w, color):
    _rect(x0, y0, x1, y0 + w, color)
    _rect(x0, y1 - w, x1, y1, color)
    _rect(x0, y0, x0 + w, y1, color)
    _rect(x1 - w, y0, x1, y1, color)


def picture(key, bid):
    """(picture path or None, label) for button `bid` of a palette, for the overlay and the Add Buttons list."""
    from . import catalog
    return catalog.look(key, bid)


def _draw():
    if not _edit:
        return
    context = bpy.context
    region, window = context.region, context.window
    if region is None or window is None or window != _edit.get("window"):
        return
    key = _edit["key"]
    s = context.preferences.system.ui_scale
    w = max(1.0, round(1.5 * s))
    for a, r, boxes in cells(window, key):
        if r.as_pointer() != region.as_pointer() or not boxes:
            continue
        x0, x1 = min(b[0] for b in boxes) - 3 * s, max(b[2] for b in boxes) + 3 * s
        y0, y1 = min(b[1] for b in boxes) - 3 * s, max(b[3] for b in boxes) + 3 * s
        _frame(x0, y0, x1, y1, w, OUTLINE)
    moving = _edit.get("drag") or _edit.get("carry")
    if moving:
        idx, mark = _slot(window, key, _edit["mx"], _edit["my"])
        if mark is not None and mark[0].as_pointer() == region.as_pointer():
            _, mx0, my0, mx1, my1 = mark
            t = max(2.0, round(2 * s))
            if key == "COMMANDS":
                _rect(mx0 - t / 2, my0, mx0 + t / 2, my1, LINE)
            else:
                _rect(mx0, my0 - t / 2, mx1, my0 + t / 2, LINE)
        size = 26 * s                                     # beside the pointer, below right: the mark stays in sight
        x, y = _edit["mx"] - region.x + size * 0.7, _edit["my"] - region.y - size * 0.7
        if -size <= x <= region.width + size and -size <= y <= region.height + size:
            path, label = picture(key, moving)
            _rect(x - size / 2 - 2, y - size / 2 - 2, x + size / 2 + 2, y + size / 2 + 2, (0.24, 0.24, 0.30, 0.9))
            if path:
                from . import strip
                strip._icon(path, x - size / 2, y - size / 2, size)
            else:
                blf.size(0, 11 * s)
                blf.color(0, *HINT)
                t = label[:3]
                tw, th = blf.dimensions(0, t)
                gpu.state.blend_set("ALPHA")
                blf.position(0, x - tw / 2, y - th / 2, 0)
                blf.draw(0, t)
                gpu.state.blend_set("NONE")
    _draw_hint(context, key)


def _draw_hint(context, key):
    """What to do, at the foot of the biggest viewport."""
    area, region = context.area, context.region
    if area is None or area.type != "VIEW_3D" or region.type != "WINDOW":
        return
    views = [a for a in context.window.screen.areas if a.type == "VIEW_3D"]
    if not views or max(views, key=lambda a: a.width * a.height) != area:
        return
    s = context.preferences.system.ui_scale
    if _edit.get("carry"):
        text = "Click in the %s where the button goes.  Esc: put it back" % TITLES.get(key, "palette")
    else:
        text = ("Editing the %s: drag a button to move it, off the palette to take it away. "
                "Right-click a button for a gap.  Esc or Enter: done" % TITLES.get(key, "palette"))
    blf.size(0, 12 * s)
    tw, th = blf.dimensions(0, text)
    x0, y0 = (region.width - tw) / 2 - 10 * s, 14 * s
    _rect(x0, y0, x0 + tw + 20 * s, y0 + th + 14 * s, HINT_BG)
    gpu.state.blend_set("ALPHA")
    blf.color(0, *HINT)
    blf.position(0, x0 + 10 * s, y0 + 7 * s, 0)
    blf.draw(0, text)
    gpu.state.blend_set("NONE")


# --- menus ------------------------------------------------------------------------------------------------------------
class BLENDA4D_MT_palette(bpy.types.Menu):
    bl_idname = "BLENDA4D_MT_palette"
    bl_label = "Palette"

    def draw(self, context):
        key = _menu.get("key") or "COMMANDS"
        col = self.layout
        col.label(text=TITLES.get(key, "Palette"))
        col.operator("blenda4d.palette_edit", text="Done Editing" if editing(key) else "Edit Palette",
                     icon="CHECKMARK" if editing(key) else "GREASEPENCIL").palette = key
        col.operator("blenda4d.palette_add", text="Add Buttons...", icon="ADD").palette = key
        col.separator()
        col.operator("blenda4d.palette_reset", text="Reset Palette", icon="LOOP_BACK").palette = key


class BLENDA4D_MT_palette_cell(bpy.types.Menu):
    bl_idname = "BLENDA4D_MT_palette_cell"
    bl_label = "Button"

    def draw(self, context):
        bid = _edit.get("cell")
        key = _edit.get("key")
        if not bid or not key:
            return
        _path, label = picture(key, bid)
        self.layout.label(text=label)
        for where, text in (("BEFORE", "Gap Before"), ("AFTER", "Gap After")):
            o = self.layout.operator("blenda4d.palette_gap", text=text)
            o.where = where
        self.layout.separator()
        self.layout.operator("blenda4d.palette_take", text="Take Away", icon="X")


class BLENDA4D_OT_palette_menu(bpy.types.Operator):
    bl_idname = "blenda4d.palette_menu"
    bl_label = "Palette"
    bl_description = "This palette's gripper: edit it, add buttons to it or reset it"
    bl_options = {"INTERNAL"}
    palette: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def invoke(self, context, event):
        if editing(self.palette):                          # the gripper again while editing: done
            _finish()
            return {"FINISHED"}
        _menu["key"] = self.palette
        bpy.ops.wm.call_menu(name=BLENDA4D_MT_palette.bl_idname)
        return {"FINISHED"}

    def execute(self, context):
        return self.invoke(context, None)


class BLENDA4D_OT_palette_gap(bpy.types.Operator):
    bl_idname = "blenda4d.palette_gap"
    bl_label = "Gap"
    bl_description = "A gap between this button and the one next to it (again: no gap)"
    bl_options = {"INTERNAL"}
    where: bpy.props.StringProperty(default="AFTER", options={"SKIP_SAVE"})

    def execute(self, context):
        if _edit.get("cell"):
            gap(_edit["window"], _edit["key"], _edit["cell"], self.where)
        return {"FINISHED"}


class BLENDA4D_OT_palette_take(bpy.types.Operator):
    bl_idname = "blenda4d.palette_take"
    bl_label = "Take Away"
    bl_description = "Take this button off the palette (Add Buttons puts it back)"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        if _edit.get("cell"):
            _remove(_edit["window"], _edit["key"], _edit["cell"])
        return {"FINISHED"}


class BLENDA4D_OT_palette_reset(bpy.types.Operator):
    bl_idname = "blenda4d.palette_reset"
    bl_label = "Reset Palette"
    bl_description = "Put this palette back as Blenda arranges it"
    bl_options = {"INTERNAL"}
    palette: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        reset(context.window, self.palette or _menu.get("key"))
        return {"FINISHED"}


class BLENDA4D_OT_palette_add(bpy.types.Operator):
    bl_idname = "blenda4d.palette_add"
    bl_label = "Add Buttons"
    bl_description = "Every button this palette can hold that it does not show now: click one, then click where it goes"
    bl_options = {"INTERNAL"}
    palette: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def invoke(self, context, event):
        _menu["key"] = self.palette or _menu.get("key")
        return context.window_manager.invoke_popup(self, width=int(340))

    def draw(self, context):
        from . import catalog, style
        key = _menu.get("key")
        self.layout.label(text="Add to the %s: click a button, then click where it goes" % TITLES.get(key, "palette"))
        shown = set(current(context.window, key))
        free = [b for b in catalog.available(key) if b not in shown]
        if not free:
            self.layout.label(text="Every button is in the palette already.")
            return
        grid = self.layout.grid_flow(row_major=True, columns=2, even_columns=True, align=False)
        for bid in free:
            path, label = catalog.look(key, bid)
            kw = catalog.icon_kw(key, bid)
            o = grid.operator("blenda4d.palette_edit", text=label, **kw)
            o.palette, o.carry = key, bid

    def execute(self, context):
        return {"FINISHED"}


classes = (BLENDA4D_MT_palette, BLENDA4D_MT_palette_cell, BLENDA4D_OT_palette_edit, BLENDA4D_OT_palette_menu,
           BLENDA4D_OT_palette_gap, BLENDA4D_OT_palette_take, BLENDA4D_OT_palette_reset, BLENDA4D_OT_palette_add)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    for space, kinds in ((bpy.types.SpaceView3D, ("WINDOW", "TOOLS")), (bpy.types.SpaceProperties, ("WINDOW",))):
        for kind in kinds:
            _handles.append((space, kind, space.draw_handler_add(_draw, (), kind, "POST_PIXEL")))


def unregister():
    _edit.clear()
    while _handles:
        space, kind, h = _handles.pop()
        try:
            space.draw_handler_remove(h, kind)
        except ValueError:
            pass
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
