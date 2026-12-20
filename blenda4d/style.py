# SPDX-License-Identifier: GPL-3.0-or-later
"""The interface style: Modern (the default since 1.0: rounder, flatter, a steel-blue accent, orange for what is
chosen, switches for on/off settings, its own icons where there are any). Modern never moves a button: only colours,
roundness and pictures change. The choice lives in the add-on preferences (Interface Style) and in Window > Interface
Style, switches at once and is remembered.

Modern's colours go onto Blender's theme through theme.py, so they are kept and put back by the same mechanism as
Classic's (prefs_memory.py): Classic, Blender mode and removing the add-on all bring back the person's own theme.

Modern icons: blenda4d/icons_modern/<name>.png, where <name> is the lower-case name of the icon it replaces (a
Blender icon such as mesh_cube, a group-tinted copy such as mesh_cube__polygon, a tool icon such as ops.curve.pen).
A name without a Modern picture keeps its Classic icon. See MODERN_UI.md."""
import os

import bpy

DIR = os.path.join(os.path.dirname(__file__), "icons_modern")
SET = os.path.join(DIR, "set")                  # the Modern icon set, named in icon_map.py
ITEMS = [("CLASSIC", "Classic", "Blenda 4D's look: square fields, checkboxes, tinted Blender icons"),
         ("MODERN", "Modern", "A rounder, flatter look with a steel-blue accent and switches. Every button stays where "
                              "it is: only the look changes")]
_pcoll = [None]
_modern = [False]            # Modern is showing (Blenda mode on and Modern chosen); read on every draw, so kept here
_loose = ["CLASSIC"]         # the choice when Blenda runs without its add-on preferences (loaded from a folder, tests);
                             # installed, the preference's default is MODERN (settings.py)


def chosen():
    try:
        from . import settings
        return settings.get().style
    except (KeyError, AttributeError):
        return _loose[0]


def choose(value):
    try:
        from . import settings
        settings.get().style = value                   # the preference's own update applies it
    except (KeyError, AttributeError):
        _loose[0] = value
        apply()


def is_modern():
    return _modern[0]


def names():
    """How a page's setting names line up: on the left in Modern, as in Cinema 4D; against the values in Classic."""
    return "LEFT" if _modern[0] else "RIGHT"


NAME_SPLIT = 0.5             # Modern: the name column's share of a page row, as wide as Cinema 4D's


def name_split(classic=0.4):
    """The name column's share of a page row: Modern's, or the page's own in Classic."""
    return max(classic, NAME_SPLIT) if _modern[0] else classic


def _slot_share(share=None, px=4):
    """The diamond slot's share of a name column (`share` of the region; Modern's name column when None) and the
    column's width in pixels."""
    share = NAME_SPLIT if share is None else share
    try:
        s = bpy.context.preferences.system.ui_scale * bpy.context.preferences.system.pixel_size
        col = (bpy.context.region.width - 34 * s) * share
        return min(max(px * s / col, 0.001), 0.4), col, s    # just the diamond: the name close after it
    except (AttributeError, ZeroDivisionError):
        return 0.15, 0.0, 1.0


def fit(text, share=None):
    """A name cut short with "…" when it is wider than the name column, so it keeps its place on the left (Blender
    moves a name that does not fit)."""
    f, col, s = _slot_share(share)
    if not col or not text:
        return text
    import blf
    try:
        blf.size(0, bpy.context.preferences.ui_styles[0].widget.points * s)
    except (AttributeError, IndexError, TypeError):
        return text
    room = col * (1.0 - f) - 26 * s                # less the button's own margins
    if blf.dimensions(0, text)[0] <= room:
        return text
    while len(text) > 1 and blf.dimensions(0, text + "…")[0] > room:
        text = text[:-1]
    return text.rstrip() + "…"


def name_cell(row, share=None, px=4):
    """Modern: a page row's name column as (slot, names): a one-unit slot for the diamond, then the names row, so every
    name starts at the same place whether its row has a diamond or not."""
    f = _slot_share(share, px)[0]                        # the slot: one unit of the name column, whatever the name's length
    sp = row.row(align=True).split(factor=f, align=True)
    slot = sp.row(align=True)
    names_row = sp.row(align=True)
    names_row.alignment = "LEFT"
    return slot, names_row


def name_label(row, text, indent=True, share=None):
    """A setting's name in a page row. Modern: on the left, after an empty diamond slot (`indent`) so it lines up with
    the names of keyable rows; Classic: against the value, as before. `share`: the name column's share of the region
    (Modern's name column when None; 1.0 for a line of text across the whole row)."""
    if _modern[0]:
        text = fit(text, share)
        if indent:
            slot, row = name_cell(row, share, px=1)  # 3 px less: Blender sets an empty slot's name 3 px further in
            slot.label(text="", icon="BLANK1")       # as wide as a diamond, so the name starts where theirs do
        else:
            row.alignment = "LEFT"
        row.operator("blenda4d.kr_name", text=text, emboss=False)    # the same kind of button as a keyable row's name
        return
    row.alignment = "RIGHT"
    row.label(text=text)


CLASSIC_BAR_ZOOM = 1.47      # Classic's command bar: icons as big as the tools column's (Joseph, Dec 16) ...
CLASSIC_BAR_SCALE = 1.2 * 1.726 / CLASSIC_BAR_ZOOM     # ... and its buttons as big as before


def refresh_flag():
    from . import strip, switch
    _modern[0] = switch.is_on() and chosen() == "MODERN"
    strip.palette(_modern[0])
    from . import toolcol
    toolcol.palette(_modern[0])
    from . import bars
    bars.PALETTE_SCALE[0] = 1.2 if _modern[0] else CLASSIC_BAR_SCALE


# --- Modern icons --------------------------------------------------------------------------------------------------
def _icons():
    if _pcoll[0] is None:
        from bpy.utils import previews
        pc = previews.new()
        try:
            names = os.listdir(DIR)
        except OSError:
            names = []
        for f in names:
            if f.lower().endswith(".png"):
                try:
                    p = pc.load(f[:-4].lower(), os.path.join(DIR, f), "IMAGE")
                    p.icon_size[:]                     # read now: loaded at once
                    p.image_size[:]
                except Exception:
                    pass
        try:
            pics = os.listdir(SET)
        except OSError:
            pics = []
        for f in pics:                                 # the icon set (icon_map.py): "set/<name>"
            if f.lower().endswith(".png"):
                try:
                    p = pc.load("set/" + f[:-4].lower(), os.path.join(SET, f), "IMAGE")
                    p.icon_size[:]
                    p.image_size[:]
                except Exception:
                    pass
        _pcoll[0] = pc
    return _pcoll[0]


def pic(name):
    """icon_value of picture `name` from the Modern icon set (icon_map.py), or None. Always None in Classic."""
    if not _modern[0] or not name:
        return None
    p = _icons().get("set/" + name.lower())
    return p.icon_id if p is not None else None


_exists = {}                 # path -> is the file there (the add-on's own pictures stay put while Blender runs)


def file_exists(path):
    """os.path.exists, remembered. Toolbars ask for their pictures on every redraw, and on Windows each check of the
    disk costs far more than on a Mac."""
    there = _exists.get(path)
    if there is None:
        there = _exists[path] = os.path.exists(path)
    return there


def pic_path(name):
    """The file of picture `name` from the Modern icon set, for icons drawn on the GPU, or None. None in Classic."""
    if not _modern[0] or not name:
        return None
    path = os.path.join(SET, name.lower() + ".png")
    return path if file_exists(path) else None


def pic_kw(name, **fallback):
    """Layout keywords: Modern's picture `name` when there is one, else `fallback` (icon=... or icon_value=...)."""
    iv = pic(name)
    return {"icon_value": iv} if iv else fallback


def modern_icon(name):
    """icon_value of Modern's picture for icon `name` (any case), or None: then the Classic icon is used. Always None
    in Classic."""
    if not _modern[0] or not name:
        return None
    p = _icons().get(name.lower())
    return p.icon_id if p is not None else None


def icon_kw(name):
    """Layout keywords for one of Blender's icons: Modern's picture when there is one, else the icon itself."""
    iv = modern_icon(name)
    return {"icon_value": iv} if iv else {"icon": name or "NONE"}


def _switch_icon(on):
    p = _icons().get("switch_on" if on else "switch_off")
    return p.icon_id if p is not None else 0


SWITCH_SCALE_X = 0.85    # a button about as wide as its icon, so the two halves meet with no gap (0.8 dims the second)


def _switch_halves(on):
    """The left and right halves of the full-size switch (GH #82: one icon-sized switch looked tiny beside the fields)."""
    ic = _icons()
    a, b = ic.get("switch_%s_l" % ("on" if on else "off")), ic.get("switch_%s_r" % ("on" if on else "off"))
    return (a.icon_id, b.icon_id) if a is not None and b is not None else None


def _draw_switch(layout, data, prop, on, **kw):
    """The switch itself: two icon-wide halves side by side (either one flips it), or the one small picture when the
    halves are missing."""
    halves = _switch_halves(on)
    if halves is None:
        layout.prop(data, prop, text="", icon_value=_switch_icon(on), emboss=False, **kw)
        return
    sub = layout.row(align=True)
    sub.scale_x = SWITCH_SCALE_X
    for iv in halves:
        sub.prop(data, prop, text="", icon_value=iv, emboss=False, **kw)


# --- switches: an on/off setting as a two-state picture button in Modern, a checkbox in Classic --------------------
_PASS = {"icon", "icon_value", "toggle", "expand", "index", "icon_only", "invert_checkbox", "emboss", "slider"}


def _bool_value(data, prop):
    """The setting's value when `prop` is a single on/off setting of `data`, else None."""
    try:
        if prop.startswith('["') and prop.endswith('"]'):
            v = data.get(prop[2:-2])
            return v if isinstance(v, bool) else None
        p = data.bl_rna.properties.get(prop)
        if p is None or p.type != "BOOLEAN" or getattr(p, "is_array", False):
            return None
        return bool(getattr(data, prop))
    except (AttributeError, TypeError, ReferenceError):
        return None


def _short_choice(data, prop):
    """`prop` is a choice of two or three named options (drawn as one strip in Modern instead of a dropdown)."""
    try:
        p = data.bl_rna.properties.get(prop)
        return (p is not None and p.type == "ENUM" and not p.is_enum_flag and 2 <= len(p.enum_items) <= 3
                and all(i.name for i in p.enum_items))
    except (AttributeError, TypeError, ReferenceError):
        return False


def switch(layout, data, prop, text=None, **kw):
    """Draw an on/off setting: a switch in Modern, Blender's checkbox in Classic. Returns True when it drew a switch."""
    value = _bool_value(data, prop) if _modern[0] and not (_PASS & kw.keys()) else None
    iv = _switch_icon(bool(value)) if value is not None else 0
    if not iv:
        if text is None:
            layout.prop(data, prop, **kw)
        else:
            layout.prop(data, prop, text=text, **kw)
        return False
    if text is None:
        text = data.bl_rna.properties[prop].name if not prop.startswith('["') else prop[2:-2]
    if layout.use_property_split:                    # the name on the left like every other row, the switch at the
        row = layout.row(align=True)                 # start of the value column
        row.use_property_split = False
        sp = row.split(factor=name_split(), align=True)
        name_label(sp.row(align=True), text)
        sw = sp.row(align=True)
        sw.alignment = "LEFT"
        _draw_switch(sw, data, prop, bool(value), **kw)
        if layout.use_property_decorate:
            row.prop_decorator(data, prop)
    elif text == "":                                 # no name (a list row's on/off): the switch alone, at its own
        row = layout.row(align=True)                 # width, so the row's name keeps its room
        row.alignment = "LEFT"
        _draw_switch(row, data, prop, bool(value), **kw)
    else:                                            # a row of its own: the switch, then the name
        row = layout.row(align=True)
        _draw_switch(row, data, prop, bool(value), **kw)
        row.label(text=text)
    return True


class Layout:
    """Stands in for a UILayout while a page is drawn in Modern: on/off settings come out as switches and Blender
    icons with a Modern picture use it. Everything else goes straight to the real layout, and the sub-layouts it makes
    (row, column, box, split...) are wrapped the same way."""
    __slots__ = ("_l",)
    _MAKERS = {"row", "column", "box", "split", "grid_flow", "column_flow", "panel", "panel_prop"}

    def __init__(self, layout):
        object.__setattr__(self, "_l", layout)

    def __getattr__(self, name):
        attr = getattr(self._l, name)
        if name in self._MAKERS:
            def make(*a, **kw):
                out = attr(*a, **kw)
                if isinstance(out, tuple):               # panel(): (header, body)
                    return tuple(Layout(o) if o is not None else None for o in out)
                return Layout(out)
            return make
        if name in ("operator", "operator_menu_hold", "label", "menu", "prop_enum", "operator_menu_enum", "prop_menu_enum", "popover"):
            def call(*a, **kw):
                draw = attr
                if name == "label" and kw.get("icon") == "INFO" and _modern[0]:   # a hint line: in a framed box,
                    draw = self._l.box().label                                     # as in the mock-up
                if isinstance(kw.get("icon"), str):
                    iv = modern_icon(kw["icon"])
                    if iv:
                        del kw["icon"]
                        kw["icon_value"] = iv
                if (name == "operator" and kw.get("text", None) != "" and "depress" not in kw
                        and kw.get("emboss", True)):
                    kw["depress"] = True             # a push button with a name: a lavender-grey pill, as Blender
                return draw(*a, **kw)                # colours push buttons and toolbar icons alike (both plain)
            return call
        return attr

    def __setattr__(self, name, value):
        setattr(self._l, name, value)

    def prop(self, data, prop, *a, **kw):
        if a or not _modern[0]:
            return self._l.prop(data, prop, *a, **kw)
        if isinstance(kw.get("icon"), str) and modern_icon(kw["icon"]):
            kw["icon_value"] = modern_icon(kw.pop("icon"))
        short = not (_PASS & kw.keys()) and _short_choice(data, prop)
        from . import keyrows
        if (short or _bool_value(data, prop) is not None) and keyrows.wants(self._l, data, prop, kw):
            def field(lay, _i, kw=dict(kw)):             # a keyable on/off or short choice: [diamond] [name] [value]
                kw.pop("text", None)
                kw.pop("index", None)
                if short:
                    lay.row(align=True).prop(data, prop, expand=True, **kw)
                else:
                    switch(lay, data, prop, "", **kw)
            if keyrows.row(self._l, data, prop, kw, field):
                return None
        if short:                                        # a choice of two or three: one strip, all shown
            return self._l.row(align=True).prop(data, prop, expand=True, **kw)
        text = kw.pop("text", None)
        switch(self._l, data, prop, text, **kw)


def wrap(layout):
    """The layout to hand to a page: numbers drawn as sliders (sliders.py) in both styles, and in Modern the Modern
    stand-in over that."""
    from . import sliders
    layout = sliders.wrap(layout)
    return Layout(layout) if _modern[0] else layout


# --- choosing ------------------------------------------------------------------------------------------------------
_bar_tries = [0]


def _fit_bar():
    """The command bar's strip to the style's height (build.palette_px: Modern's is lower), once the layout is not
    being changed by something else (a style switch can start other layout steps, footers.restyle)."""
    from . import build, keepsize
    if build.busy():
        _bar_tries[0] -= 1
        return 0.25 if _bar_tries[0] > 0 else None
    try:
        for window in bpy.context.window_manager.windows:
            if keepsize._ours(window):
                build.run_steps(keepsize.steps(window, keepsize._widths(window)))
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    return None


def apply():
    """The chosen style onto the interface now (Blenda mode on): the theme is put back to the person's own and made
    again in the chosen style, then everything is redrawn."""
    from . import prefs_memory, switch as sw, theme
    refresh_flag()
    if not sw.is_on():
        return
    theme.restore()
    prefs_memory.begin()
    theme.apply()
    prefs_memory.commit()
    try:
        from . import node_previews
        node_previews.restyle()                         # flat previews under Modern's cards, Blender's balls in Classic
    except (ImportError, AttributeError, ReferenceError):
        pass
    try:
        from . import grip, mac_dialogs
        mac_dialogs.refresh()                           # Modern on a Mac: Cmd O / S / Shift S open the macOS panels
        grip.refresh()                                  # Modern: Ctrl+Tab fills the window with the panel under the cursor
    except (ImportError, AttributeError, ReferenceError):
        pass
    try:
        from . import footers
        footers.restyle()                               # the managers' size strips: areas in Classic, headers in Modern
    except (ImportError, AttributeError, ReferenceError):
        pass
    _bar_tries[0] = 40
    if not bpy.app.timers.is_registered(_fit_bar):
        bpy.app.timers.register(_fit_bar, first_interval=0.1)
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()


class BLENDA4D_OT_interface_style(bpy.types.Operator):
    bl_idname = "blenda4d.interface_style"
    bl_label = "Interface Style"
    bl_description = "Classic or Modern look. Only colours, roundness and pictures change: every button stays where it is"
    bl_options = {"INTERNAL"}
    style: bpy.props.EnumProperty(items=ITEMS)

    @classmethod
    def description(cls, context, props):
        return dict((i[0], i[2]) for i in ITEMS).get(props.style, cls.bl_description)

    def execute(self, context):
        choose(self.style)
        return {"FINISHED"}


class BLENDA4D_MT_interface_style(bpy.types.Menu):
    bl_idname = "BLENDA4D_MT_interface_style"
    bl_label = "Interface Style"
    bl_description = "Classic or Modern look"

    def draw(self, context):
        now = chosen()
        for key, label, _tip in ITEMS:
            self.layout.operator("blenda4d.interface_style", text=label,
                                 icon="RADIOBUT_ON" if key == now else "RADIOBUT_OFF").style = key


CLASSES = (BLENDA4D_OT_interface_style, BLENDA4D_MT_interface_style)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    if bpy.app.timers.is_registered(_fit_bar):
        bpy.app.timers.unregister(_fit_bar)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    if _pcoll[0] is not None:
        from bpy.utils import previews             # (an "import bpy..." here would make bpy local to unregister)
        previews.remove(_pcoll[0])
        _pcoll[0] = None
    _modern[0] = False
