# SPDX-License-Identifier: GPL-3.0-or-later
"""The create column, drawn by Blenda 4D into the viewport's toolbar strip (moved to the viewport's right edge by
build.py). Blender keeps that strip at a fixed width when the window is resized, but lays its own buttons out with a
fixed panel inset (style.panelspace, 8 px x UI scale) that Python cannot change; drawing the column ourselves gives
thin margins. Same mechanics as Blender add-ons that draw their own strips: a POST_PIXEL draw handler paints the
cells, and operators placed in the strip's key map ("3D View Generic", see view3d_tools_region_init) take hover and
clicks there and pass every other event through.

Click a cell: run its button. Press and hold (or click the corner mark): open the group's menu. Rest on a cell: its
name shows beside the strip."""
import math
import os
import time

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import bars, icons, roles, style, switch

CELL = 48              # px at UI scale 1: as big as the tools column's buttons
SIDE = 4               # px between the strip's edge and the cells (Blender's own buttons sit 10 px in)
TOP = 4
GAP = 10               # between groups
RADIUS = 3
ICON = 0.56            # icon picture (it has its own padding) as a share of the cell: the tools column's icon size
BG = (0.169, 0.169, 0.169, 1.0)        # 2b2b2b, the managers' background
CELL_BG = (0.239, 0.239, 0.239, 1.0)
DIVIDER = (0.19, 0.19, 0.19, 1.0)
HOVER = (0.33, 0.33, 0.33, 1.0)
PRESSED = (0.294, 0.294, 0.427, 1.0)   # 4b4b6d, Blenda's selection colour
# the foot button is a manager switch like the command bar's Material and Asset buttons (bars.py), so it wears their
# fills (theme.py), not a create cell's: FIELD grey when off, PRESSED 585a94 when on (Modern: M_PUSH, M_PILL below)
FOOT_BG = (0.235, 0.235, 0.235, 1.0)
FOOT_ON = (0.345, 0.353, 0.580, 1.0)
MARK = (0.70, 0.70, 0.70, 1.0)
DIM = 0.35                             # alpha of a button with nothing behind it yet
HOLD_SECONDS = 0.28
CORNER = 10                            # px: the corner-mark zone that opens the menu at once
TIP_DELAY = 0.5
TIP_TEXT = 12
TIP_BG = (0.11, 0.11, 0.11, 0.97)
TIP_BORDER = (0.30, 0.30, 0.30, 1.0)
TIP_COLOR = (0.88, 0.88, 0.88, 1.0)

BAND = 0               # px: the width of the dark column inside the strip (0: the whole strip). The rest is painted
PANEL = BG             # in the panel colour, as the strip's own width is Blender's to set
CLASSIC = {"BG": BG, "CELL_BG": CELL_BG, "DIVIDER": DIVIDER, "HOVER": HOVER, "PRESSED": PRESSED,
           "FOOT_BG": FOOT_BG, "FOOT_ON": FOOT_ON, "FOOT_HOVER": HOVER, "MARK": MARK,
           "RADIUS": RADIUS, "CELL": CELL, "SIDE": SIDE, "TOP": TOP, "GAP": GAP, "ICON": ICON, "BAND": BAND, "PANEL": PANEL,
           "EDGE": None, "GRIP": 0}
GRIP = 0               # px: the gripper above the first button (Modern: palettes.py)
EDGE = None            # the line down the column's left edge, which drags (Modern only)
MODERN = {"BG": (0.082, 0.082, 0.082, 1.0),          # the Modern style (style.py): 151515, darker than the panels
          "CELL_BG": (0.0, 0.0, 0.0, 0.0),            # around (252525) so the columns stand out; plain icons, no cell
          "DIVIDER": (0.0, 0.0, 0.0, 0.0), "HOVER": (0.19, 0.20, 0.22, 1.0),   # boxes, a steel-blue pill when pressed
          "PRESSED": (0.286, 0.336, 0.394, 1.0),
          "FOOT_BG": (0.239, 0.239, 0.251, 1.0),        # M_PUSH 3d3d40 (theme.py): the command bar's grey button
          "FOOT_ON": (0.286, 0.336, 0.394, 1.0),         # M_PILL 495665: the same switch toggled on
          "FOOT_HOVER": (0.30, 0.30, 0.32, 1.0),         # brighter than FOOT_BG, as the command bar's buttons brighten on hover
          "MARK": (0.53, 0.58, 0.66, 1.0), "RADIUS": 6,
          # sizes measured on the mock-ups (MODERN_UI.md, drawn at 1.25x ours): a 32 px column of 30 px cells, 16 px
          # icons, 6 px between groups
          "CELL": 30, "SIDE": 1, "TOP": 4, "GAP": 6, "ICON": 0.68, "BAND": 32, "PANEL": (0.145, 0.145, 0.145, 1.0),
          # a subtle grey line down the left edge: that edge drags the column and the managers with it
          "EDGE": (0.36, 0.36, 0.39, 1.0), "GRIP": 10}


def palette(modern):
    """The colours the strips (this column, the tools column) are painted in, for the interface style."""
    globals().update(MODERN if modern else CLASSIC)


_state = {"hover": None, "pressed": None, "boxes": [], "region": None}
_tip = {}
_tex = {}
_handles = []
_keymaps = []


# --- drawing helpers ---------------------------------------------------------------------------------------------------
def _rect(x0, y0, x1, y1, color):
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    batch = batch_for_shader(sh, "TRI_FAN", {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]})
    sh.bind()
    sh.uniform_float("color", color)
    batch.draw(sh)


def _round_rect(x0, y0, x1, y1, r, color):
    """A filled rounded rectangle with anti-aliased edges: a soft outer rim, then the solid fill.

    The rim is the same shape 1 px larger at 45% alpha, which softens the boundary against the
    background the way Blender's own buttons are smoothed. 16 segments per corner arc (was 5)
    keep the curve itself from showing straight segments.
    """
    SEG = 16

    def _pts(x0, y0, x1, y1, r):
        pts = []
        for cx, cy, a0 in ((x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)):
            for i in range(SEG + 1):
                a = math.radians(a0 + i * 90.0 / SEG)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        return pts

    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    sh.bind()
    rim = _pts(x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0, r + 1.0)
    sh.uniform_float("color", color[:3] + (color[3] * 0.45,))
    batch_for_shader(sh, "TRI_FAN", {"pos": rim}).draw(sh)
    sh.uniform_float("color", color)
    batch_for_shader(sh, "TRI_FAN", {"pos": _pts(x0, y0, x1, y1, r)}).draw(sh)
    gpu.state.blend_set("NONE")


def _texture(path):
    """A picture icon as a GPU texture (loaded once, pixels kept, the image removed from the file)."""
    tex = _tex.get(path)
    if tex is None and style.file_exists(path):
        import numpy as np
        img = bpy.data.images.load(path, check_existing=False)
        w, h = img.size
        a = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(a)
        bpy.data.images.remove(img)
        tex = _tex[path] = gpu.types.GPUTexture((w, h), format="RGBA32F", data=gpu.types.Buffer("FLOAT", w * h * 4, a.tolist()))
    return tex


def _area_matrix(n_in, n_out):
    """Weights that shrink n_in pixels to n_out by averaging the area each new pixel covers."""
    import numpy as np
    m = np.zeros((n_out, n_in), dtype=np.float32)
    step = n_in / n_out
    for i in range(n_out):
        a, b = i * step, (i + 1) * step
        for j in range(int(a), min(n_in, int(np.ceil(b)))):
            m[i, j] = min(b, j + 1) - max(a, j)
    return m / step


def _sized_texture(path, px):
    """A Modern set picture shrunk to exactly px pixels by area averaging (alpha-weighted), so it stays smooth: the
    GPU's own sampling of a 128 px picture drawn at 20 px skips pixels and looks jagged."""
    key = (path, px)
    tex = _tex.get(key)
    if tex is None and style.file_exists(path):
        import numpy as np
        img = bpy.data.images.load(path, check_existing=False)
        w, h = img.size
        a = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(a)
        bpy.data.images.remove(img)
        a = a.reshape(h, w, 4)
        al = a[..., 3]
        my, mx = _area_matrix(h, px), _area_matrix(w, px)
        alpha = my @ al @ mx.T
        rgb = np.stack([my @ (a[..., c] * al) @ mx.T for c in range(3)], axis=-1)
        rgb = np.where(alpha[..., None] > 1e-6, rgb / np.maximum(alpha[..., None], 1e-6), 0.0)
        out = np.concatenate([rgb, alpha[..., None]], axis=-1).astype(np.float32)
        tex = _tex[key] = gpu.types.GPUTexture((px, px), format="RGBA32F",
                                               data=gpu.types.Buffer("FLOAT", px * px * 4, out.ravel().tolist()))
    return tex


def _icon(path, x, y, size, alpha=1.0):
    from . import style
    if os.path.dirname(path) == style.SET:            # Modern's set: drawn at whole pixels, shrunk smoothly
        x, y, size = round(x), round(y), max(8, int(round(size)))
        tex = _sized_texture(path, size)
    else:
        tex = _texture(path)
    if tex is None:
        return
    sh = gpu.shader.from_builtin("IMAGE_COLOR")
    batch = batch_for_shader(sh, "TRI_FAN", {"pos": [(x, y), (x + size, y), (x + size, y + size), (x, y + size)],
                                             "texCoord": [(0, 0), (1, 0), (1, 1), (0, 1)]})
    gpu.state.blend_set("ALPHA")
    sh.bind()
    sh.uniform_sampler("image", tex)
    sh.uniform_float("color", (1.0, 1.0, 1.0, alpha))
    batch.draw(sh)
    gpu.state.blend_set("NONE")


# --- the column ----------------------------------------------------------------------------------------------------
def _icon_path(name, icon, members):
    p = os.path.join(icons.DIR, f"{icon.lower()}__{name}.png")
    if style.file_exists(p):
        return p
    first = members[0][1]                                 # a member without its own picture: the group's first one
    return os.path.join(icons.DIR, f"{first.lower()}__{name}.png")


def _items():
    """The column's buttons (None: a gap), as you arranged them (palettes.py)."""
    from . import catalog, palettes
    items = _default_items()
    ident = lambda it: it["group"]
    palettes.note_defaults("CREATE", items, ident)
    return palettes.arrange(bpy.context.window, "CREATE", items, ident, extra=catalog.create_item)


def _default_items():
    out = []
    for g in bars.CREATE_GROUPS:
        if g is None:
            out.append(None)
            continue
        name, members = g
        label, icon, op, props = members[min(bars._head.get(name, 0), len(members) - 1)]
        from . import icon_map, style
        path = style.pic_path(icon_map.for_entry(label, props)) or _icon_path(name, icon, members)   # Modern's set first
        out.append({"group": name, "label": label, "op": op, "members": members, "path": path})
    return out


def _foot():
    """The Coordinate Manager show/hide button, pinned at the foot of the column (issue #29). Modern draws the
    designer set's picture, as the Material Manager's button does; Classic falls back to the tinted axis icon."""
    from . import icon_map
    path = style.pic_path(icon_map.COMMAND["coords"])
    if path is None:
        for name in ("empty_axis__null.png", "world__environment.png"):
            p = os.path.join(icons.DIR, name)
            if style.file_exists(p):
                path = p
                break
    return {"cm": True, "label": "Coordinate Manager", "members": [None], "op": None, "path": path or ""}


def _layout(region):
    """Cells as (x0, y0, x1, y1, item) in region pixels, top down; smaller cells when the strip is short."""
    s = bpy.context.preferences.system.ui_scale
    items = _items()
    n = sum(1 for it in items if it)
    gaps = sum(1 for it in items if it is None)
    band = min(region.width, BAND * s) if BAND else region.width
    from . import toolcol
    same = toolcol._state.get("cell") if not style.is_modern() else None
    cell = min(CELL * s, band - 2 * SIDE * s, (same or CELL) * s)   # as big as the tools column's, at every scale; when the
    total = n * cell + gaps * GAP * s + 2 * TOP * s + GRIP * s   # strip is shorter it scrolls, as that column does
    high = region.height - _inset()
    foot_h = cell + SIDE * s + GAP * s          # the pinned Coordinate Manager button at the foot (issue #29)
    _state["foot_h"] = foot_h
    _state["max_scroll"] = max(0.0, total - high + foot_h)
    _state["scroll"] = min(max(_state.get("scroll", 0.0), 0.0), _state["max_scroll"])
    x0 = (band - cell) / 2
    y = high - TOP * s - GRIP * s + _state["scroll"]     # the gripper heads the column
    boxes = []
    for it in items:
        if it is None:
            y -= GAP * s
            continue
        boxes.append((x0, y - cell, x0 + cell, y, it))
        y -= cell
    boxes.append((x0, SIDE * s, x0 + cell, SIDE * s + cell, _foot()))
    _state["foot"] = boxes[-1]
    return boxes


def _strip_region(context):
    """The viewport's strip, or the column's own area (four views, or editors under the viewport)."""
    r, a = context.region, context.area
    if r is None or a is None:
        return False
    return (r.type == "TOOLS" and a.type == "VIEW_3D") or (r.type == "WINDOW" and roles.role(a) == "CREATE")


def _inset():
    """Its own area starts level with the viewport's header, the strip below it: the cells stay where they are."""
    ctx = bpy.context
    return _inset_of(ctx.area, ctx.region)


def _inset_of(area, region):
    if region is None or area is None or region.type != "WINDOW" or roles.role(area) != "CREATE":
        return 0
    from . import build
    return build.view_top(bpy.context.window, area)


def _shows(area):
    return area.type == "VIEW_3D" or roles.role(area) in {"CREATE", "TL_EDIT"}


def _draw():
    context = bpy.context
    if not switch.is_on() or not _strip_region(context):
        return
    region = context.region
    s = context.preferences.system.ui_scale
    boxes = _layout(region)
    _state["boxes"], _state["region"] = boxes, region.as_pointer()
    band = min(region.width, BAND * s) if BAND else region.width
    _rect(0, 0, band, region.height, BG)                  # the column, against the viewport
    if band < region.width:
        _rect(band, 0, region.width, region.height, PANEL)
    foot = _state.get("foot")
    cells = boxes[:-1] if foot is not None else boxes      # the foot button is painted outside the clip
    foot_h = _state.get("foot_h", 0.0)
    runs = []
    for b in cells:                                        # touching cells share one rounded button
        if runs and abs(runs[-1][-1][1] - b[3]) < 0.5:
            runs[-1].append(b)
        else:
            runs.append([b])
    gpu.state.scissor_test_set(True)                       # cells never draw into the foot zone
    gpu.state.scissor_set(0, int(foot_h), region.width, max(0, region.height - int(foot_h)))
    for run in runs:
        _round_rect(run[0][0], run[-1][1], run[0][2], run[0][3], RADIUS * s, CELL_BG)
        for b in run[1:]:
            _rect(b[0], b[3] - 0.5, b[2], b[3] + 0.5, DIVIDER)
    for i, (x0, y0, x1, y1, it) in enumerate(cells):
        if i == _state["pressed"]:
            _round_rect(x0, y0, x1, y1, RADIUS * s, PRESSED)
        elif i == _state["hover"]:
            _round_rect(x0, y0, x1, y1, RADIUS * s, HOVER)
        size = (x1 - x0) * ICON
        _icon(it["path"], x0 + (x1 - x0 - size) / 2, y0 + (y1 - y0 - size) / 2, size, 1.0 if it["op"] else DIM)
        if len(it["members"]) > 1:                        # the corner mark: press and hold for more
            m = 5 * s
            sh = gpu.shader.from_builtin("UNIFORM_COLOR")
            batch = batch_for_shader(sh, "TRIS", {"pos": [(x1 - m - 2, y0 + 2), (x1 - 2, y0 + 2), (x1 - 2, y0 + m + 2)]})
            gpu.state.blend_set("ALPHA")
            sh.bind()
            sh.uniform_float("color", MARK)
            batch.draw(sh)
            gpu.state.blend_set("NONE")
    gpu.state.scissor_test_set(False)
    if foot is not None:                                  # the pinned foot button, below the clip
        dy = foot[3] + GAP * s * 0.5
        _rect(0, dy, band, dy + max(1.0, s), DIVIDER)
        cm_on = bool(roles.areas(context.screen, "COORDS"))   # pressed while the strip is shown
        x0, y0, x1, y1, it = foot
        i = len(boxes) - 1
        r = (x1 - x0) * 0.40 if style.is_modern() else RADIUS * s   # Modern: ~12 px on a 30 px button, matching the command bar's 13 px on 32 px
        _round_rect(x0, y0, x1, y1, r, FOOT_BG)                  # grey when off, as the command bar's switches are
        if i == _state["pressed"] or cm_on:
            _round_rect(x0, y0, x1, y1, r, FOOT_ON)
        elif i == _state["hover"]:
            _round_rect(x0, y0, x1, y1, r, FOOT_HOVER)
        size = (x1 - x0) * ICON
        _icon(it["path"], x0 + (x1 - x0 - size) / 2, y0 + (y1 - y0 - size) / 2, size, 1.0)
    if _state["scroll"] > 0 and _inset():                 # scrolled cells do not show through above the column
        _rect(0, region.height - _inset(), band, region.height, BG)
    if _state.get("max_scroll", 0) > 1:                   # more buttons above or below: an arrow says so, as in
        mid, aw = band / 2, 7 * s                         # the tools column
        sh = gpu.shader.from_builtin("UNIFORM_COLOR")
        top = region.height - _inset()

        def tri(pts):
            gpu.state.blend_set("ALPHA")
            sh.bind()
            sh.uniform_float("color", MARK)
            batch_for_shader(sh, "TRIS", {"pos": pts}).draw(sh)
            gpu.state.blend_set("NONE")
        if _state["scroll"] > 1:
            _rect(0, top - 11 * s, band, top, BG)
            tri([(mid - aw, top - 9 * s), (mid + aw, top - 9 * s), (mid, top - 3 * s)])
        fb = _state.get("foot_h", 0.0)               # the bottom arrow sits above the pinned foot button
        if _state["scroll"] < _state["max_scroll"] - 1:
            _rect(0, fb, band, fb + 11 * s, BG)
            tri([(mid - aw, fb + 9 * s), (mid + aw, fb + 9 * s), (mid, fb + 3 * s)])
    if GRIP:
        from . import palettes
        y1 = region.height - _inset() - TOP * s + _state["scroll"]
        _rect(0, y1 - GRIP * s, band, min(region.height - _inset(), y1 + TOP * s), BG)
        on = palettes.editing("CREATE") or _state.get("grip_hover")
        palettes.draw_grip(0, y1 - GRIP * s, band, y1, palettes.LINE if on else (0.45, 0.45, 0.45, 1.0))
    if EDGE:
        _rect(0, 0, max(1.0, round(s)), region.height, EDGE)


def _hit(region, x, y):
    if region.as_pointer() != _state.get("region") or y > region.height - _inset():
        return None, None
    foot_h = _state.get("foot_h", 0.0)
    foot = _state.get("foot")
    if y < foot_h and foot is not None:                   # the foot zone belongs to the pinned button alone
        hit = foot[0] <= x <= foot[2] and foot[1] <= y <= foot[3]
        return (len(_state["boxes"]) - 1, foot) if hit else (None, None)
    for i, b in enumerate(_state["boxes"]):               # cells clipped below the foot zone are not clickable
        if b[0] <= x <= b[2] and b[1] <= y <= b[3] and (b[1] + b[3]) / 2 >= foot_h:
            return i, b
    return None, None


def _redraw(context):
    for a in context.screen.areas:
        if _shows(a):
            a.tag_redraw()


# --- tooltip: the button's name beside the strip, over the viewport ---------------------------------------------------
def _tip_set(context, box):
    _tip.clear()
    if box is None:
        return
    region = context.region
    it = box[4]
    text = it["label"] + ("  (hold for more)" if len(it["members"]) > 1 else "")
    _tip.update(text=text, y=region.y + (box[1] + box[3]) / 2, x=region.x, t=time.time(), shown=False)
    if not bpy.app.timers.is_registered(_tip_tick):
        bpy.app.timers.register(_tip_tick, first_interval=TIP_DELAY)


def _tip_tick():
    if not _tip or _tip.get("shown"):
        return None
    if time.time() - _tip["t"] < TIP_DELAY:
        return 0.05
    _tip["shown"] = True
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if _shows(a):
                a.tag_redraw()
    return None


def _draw_tip():
    if not _tip.get("shown"):
        return
    region = bpy.context.region
    if region is None or region.type != "WINDOW":
        return
    s = bpy.context.preferences.system.ui_scale
    blf.size(0, TIP_TEXT * s)
    tw = blf.dimensions(0, _tip["text"])[0]
    w, h = tw + 14 * s, TIP_TEXT * s + 10 * s
    wx, wy = _tip["x"] - 6 * s - w, _tip["y"] - h / 2          # to the strip's left, level with the button
    rx, ry = wx - region.x, wy - region.y
    if rx > region.width or rx + w < 0 or ry > region.height or ry + h < 0:
        return
    _round_rect(rx, ry, rx + w, ry + h, 3 * s, TIP_BORDER)
    _round_rect(rx + 1, ry + 1, rx + w - 1, ry + h - 1, 2.5 * s, TIP_BG)
    gpu.state.blend_set("ALPHA")
    blf.color(0, *TIP_COLOR)
    blf.position(0, rx + 7 * s, ry + 7 * s, 0)
    blf.draw(0, _tip["text"])
    gpu.state.blend_set("NONE")


# --- input -----------------------------------------------------------------------------------------------------------
class BLENDA4D_OT_strip_hover(bpy.types.Operator):
    bl_idname = "blenda4d.strip_hover"
    bl_label = "Create column hover"
    bl_description = "Shows the name of the create button under the pointer"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        i, box = (None, None)
        from . import palettes
        if palettes.editing():
            return {"PASS_THROUGH"}
        if switch.is_on() and _strip_region(context):
            i, box = _hit(context.region, event.mouse_region_x, event.mouse_region_y)
            g = GRIP > 0 and palettes.grip_hit(context.window, "CREATE", event.mouse_x, event.mouse_y)
            if g != bool(_state.get("grip_hover")):
                _state["grip_hover"] = g
                _redraw(context)
        if i != _state["hover"]:
            _state["hover"] = i
            _tip_set(context, box)
            _redraw(context)
        return {"PASS_THROUGH"}


class BLENDA4D_OT_strip_click(bpy.types.Operator):
    """Click: add it. Press and hold: the whole group."""
    bl_idname = "blenda4d.strip_click"
    bl_label = "Create column click"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        if not switch.is_on() or not _strip_region(context):
            return {"PASS_THROUGH"}
        from . import palettes
        if palettes.editing():
            return {"PASS_THROUGH"}
        if GRIP and palettes.grip_hit(context.window, "CREATE", event.mouse_x, event.mouse_y):
            bpy.ops.blenda4d.palette_menu("INVOKE_DEFAULT", palette="CREATE")
            return {"FINISHED"}
        self.index, self.box = _hit(context.region, event.mouse_region_x, event.mouse_region_y)
        if self.box is None:
            return {"FINISHED"}                           # a click between cells does nothing
        _tip.clear()
        it = self.box[4]
        s = context.preferences.system.ui_scale
        x0, y0, x1, y1 = self.box[:4]
        many = len(it["members"]) > 1
        self.corner = many and event.mouse_region_x >= x1 - CORNER * s and event.mouse_region_y <= y0 + CORNER * s
        _state["pressed"] = self.index
        _redraw(context)
        if not many:
            return self._run(context, it)
        self.t0 = time.time()
        self.held = False
        self.timer = context.window_manager.event_timer_add(0.03, window=context.window)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        it = self.box[4]
        if event.type == "TIMER" and time.time() - self.t0 > HOLD_SECONDS:
            self.held = True                              # GH #45: the list opens when the button is let go, not now
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            self._end(context)
            x0, y0, x1, y1 = self.box[:4]
            if not (x0 <= event.mouse_region_x <= x1 and y0 <= event.mouse_region_y <= y1):
                _state["pressed"] = None                  # let go off the button: nothing happens
                _redraw(context)
                return {"CANCELLED"}
            # Blender's list picks its highlighted entry on the next release; opening it on the release (held, or
            # the corner mark clicked) means that release is spent, so the list stays open until an entry is clicked
            return self._menu(context, it) if (self.corner or self.held) else self._run(context, it)
        if event.type in {"RIGHTMOUSE", "ESC"}:
            self._end(context)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def _end(self, context):
        context.window_manager.event_timer_remove(self.timer)

    def _run(self, context, it):
        _state["pressed"] = None
        _redraw(context)
        if it.get("cm"):                                   # the foot button: show or hide the Coordinate Manager
            bpy.ops.blenda4d.toggle_column(name="COORDS")
            return {"FINISHED"}
        if it["op"] is None:
            self.report({"INFO"}, it["label"] + ": not available yet")
            return {"CANCELLED"}
        from . import catalog
        g, n = catalog.split(it["group"])
        if n is None:
            bpy.ops.blenda4d.create("INVOKE_DEFAULT", group=g)
        else:                                             # one object of a group, a button of its own
            bpy.ops.blenda4d.create("INVOKE_DEFAULT", group=g, index=n, single=True)
        return {"FINISHED"}

    def _menu(self, context, it):
        _state["pressed"] = None
        _redraw(context)
        bpy.ops.wm.call_menu(name="BLENDA4D_MT_create_" + it["group"])
        return {"FINISHED"}


class BLENDA4D_OT_strip_scroll(bpy.types.Operator):
    """Scroll the create column when it is taller than the strip"""
    bl_idname = "blenda4d.strip_scroll"
    bl_label = "Create column scroll"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        if not switch.is_on() or not _strip_region(context) or not _state.get("max_scroll"):
            return {"PASS_THROUGH"}
        s = context.preferences.system.ui_scale
        if event.type == "TRACKPADPAN":
            step = (event.mouse_y - event.mouse_prev_y)
        else:
            step = (-1 if event.type == "WHEELUPMOUSE" else 1) * CELL * s
        _state["scroll"] = min(max(_state.get("scroll", 0.0) + step, 0.0), _state["max_scroll"])
        _state["hover"] = None
        _tip.clear()
        _redraw(context)
        return {"FINISHED"}


classes = (BLENDA4D_OT_strip_hover, BLENDA4D_OT_strip_click, BLENDA4D_OT_strip_scroll)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    for space, fn, kind in ((bpy.types.SpaceView3D, _draw, "TOOLS"), (bpy.types.SpaceView3D, _draw_tip, "WINDOW"),
                            (bpy.types.SpaceProperties, _draw, "WINDOW")):
        _handles.append((space, space.draw_handler_add(fn, (), kind, "POST_PIXEL"), kind))
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for name, space in (("3D View Generic", "VIEW_3D"), ("Property Editor", "PROPERTIES")):
            km = kc.keymaps.new(name=name, space_type=space, region_type="WINDOW")
            _keymaps.append((km, km.keymap_items.new(BLENDA4D_OT_strip_click.bl_idname, "LEFTMOUSE", "PRESS", head=True)))
            _keymaps.append((km, km.keymap_items.new(BLENDA4D_OT_strip_hover.bl_idname, "MOUSEMOVE", "ANY", head=True)))
        kmv = kc.keymaps.new(name="View2D Buttons List", space_type="EMPTY", region_type="WINDOW")   # before the
        for ev in ("WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN"):                                # strip's scroll
            _keymaps.append((kmv, kmv.keymap_items.new(BLENDA4D_OT_strip_scroll.bl_idname, ev, "ANY", head=True)))
        kmw = kc.keymaps.new(name="Window", space_type="EMPTY", region_type="WINDOW")
        _keymaps.append((kmw, kmw.keymap_items.new(BLENDA4D_OT_strip_hover.bl_idname, "MOUSEMOVE", "ANY")))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()
    for space, h, kind in _handles:
        try:
            space.draw_handler_remove(h, kind)
        except ValueError:
            pass
    _handles.clear()
    _tex.clear()
    _tip.clear()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
