# SPDX-License-Identifier: GPL-3.0-or-later
"""Custom icons for objects and tags in the Object Manager (and the Attribute Manager's header).

Why: in a rig, a scene's nulls, goals and controls all look alike; giving the important ones their own picture and
colour makes the Object Manager readable at a glance.

Every object, and every tag on it, can have
  Icon File / ID   a picture file of your own (kept inside the .blend, so it travels with the file) or the name of one
                   of Blenda 4D's own pictures (Load Preset... picks one from a grid)
  Icon Color       None, Display Color (the object's colour, which follows its layer) or Custom, with a colour swatch.
                   Tags have no Display Color: a tag is coloured with Custom only.
  Load / Save Preset  reuse an icon and its colour on other objects and tags.
View > Show Custom Icons in the Object Manager switches every custom icon off and on; the settings stay.

The settings live on the object (Object.b4d_icon, Object.b4d_tag_icons), so a file still opens in plain Blender,
which shows its usual icons. Colouring keeps the picture's light and dark: white turns fully into the colour and black
stays black, so a dark picture can't be coloured."""
import json
import os

import bpy

SIZE = 64                      # every icon is made at this size (a bigger or non-square picture is fitted into it)
_pcoll = [None]
_made = {}                     # cache key -> icon_value
_src = {}                      # source token -> (w, h, numpy RGBA float array, bottom row first) or None
_info = {}                     # source token -> "64 x 64" text for the page


# --- settings ---------------------------------------------------------------------------------------------------------
def _redraw(_self=None, context=None):
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            a.tag_redraw()


def _file_changed(self, context):
    """Typed into Icon File / ID: a picture file is read into the .blend; a picture name is used as it is."""
    v = self.file.strip()
    if v and os.path.isfile(bpy.path.abspath(v)):
        img = _pack(bpy.path.abspath(v))
        if img is not None:
            self.image = img
            if self.file != os.path.basename(v):
                self.file = os.path.basename(v)            # calls this again: then it is no file path any more
            return
    if not v:
        self.image = None
    elif self.image is not None and self.image.get("b4d_icon_name") != v:
        self.image = None                                  # a picture name typed over a loaded file
    _redraw()


COLOR_ITEMS = [("NONE", "None", "The icon keeps its own colours"),
               ("DISPLAY", "Display Color", "The icon takes the object's Display Color, which can follow its layer"),
               ("CUSTOM", "Custom", "The icon takes the colour picked below")]


class B4DIcon(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty(options=set())          # the tag this is for (Object.b4d_tag_icons); "" on the object
    file: bpy.props.StringProperty(
        name="Icon File / ID", update=_file_changed, options=set(),
        description="A picture of your own (PNG with transparency works best; it is kept inside the .blend), or the "
                    "name of one of Blenda 4D's pictures (Load Preset... lists them). Empty: the usual icon")
    image: bpy.props.PointerProperty(type=bpy.types.Image, options=set(), update=_redraw)
    color: bpy.props.EnumProperty(name="Icon Color", items=COLOR_ITEMS, default="NONE", options=set(), update=_redraw)
    tint: bpy.props.BoolProperty(name="Icon Color", default=False, options=set(), update=_redraw,
                                 description="Colour this tag's icon with the colour below")
    rgb: bpy.props.FloatVectorProperty(name="Color", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0,
                                       default=(1.0, 0.85, 0.2), options=set(), update=_redraw)


def is_set(s):
    return s is not None and (bool(s.file) or s.image is not None or s.color != "NONE" or s.tint)


def tag_settings(ob, key, create=False):
    for s in ob.b4d_tag_icons:
        if s.key == key:
            return s
    if create:
        s = ob.b4d_tag_icons.add()
        s.key = key
        return s
    return None


def snapshot(ob, key):
    """A tag's icon settings as plain values (tag_move.py reads them before the tag leaves), or None."""
    s = tag_settings(ob, key) if isinstance(key, str) else None
    if s is None:
        return None
    return {"file": s.file, "image": s.image, "color": s.color, "tint": s.tint, "rgb": tuple(s.rgb)}


def restore(ob, key, snap):
    """Puts a snapshot on tag `key` of `ob` (the tag's new home after a move or copy)."""
    if snap is None or not isinstance(key, str):
        return
    s = tag_settings(ob, key, create=True)
    for p in ("image", "color", "tint", "rgb"):
        setattr(s, p, snap[p])
    s["file"] = snap["file"]


def drop_tag(ob, key):
    for i, s in enumerate(ob.b4d_tag_icons):
        if s.key == key:
            ob.b4d_tag_icons.remove(i)
            return


def _pack(path):
    """A picture file read into the .blend (packed), so the icon still shows when the file moves; None if unreadable
    (an SVG, for one)."""
    name = os.path.basename(path)
    for img in bpy.data.images:
        if img.get("b4d_icon_src") == path and img.packed_file is not None:
            return img
    try:
        img = bpy.data.images.load(path, check_existing=False)
        img.pixels[0]                                       # reads it now: a file Blender can't read fails here
        img.pack()
    except Exception:
        return None
    img.name = "Icon " + name
    img["b4d_icon_src"] = path
    img["b4d_icon_name"] = name
    return img


# --- pictures to colour -----------------------------------------------------------------------------------------------
def _set_dir():
    from . import style
    return style.SET


def _classic_dir():
    from . import icons
    return icons.DIR


def picture_names():
    """Blenda 4D's own pictures, by name (the Load Preset grid)."""
    try:
        return sorted(f[:-4] for f in os.listdir(_set_dir()) if f.lower().endswith(".png"))
    except OSError:
        return []


_paths = {}                    # picture / icon name -> its file or None (the add-on's pictures stay put while it runs)


def _picture_path(name):
    if not name:
        return None
    k = ("set", name.lower())
    if k not in _paths:
        p = os.path.join(_set_dir(), name.lower() + ".png")
        _paths[k] = p if os.path.isfile(p) else None
    return _paths[k]


def _classic_path(icon_name):
    """A tinted copy of one of Blender's icons in Blenda 4D's icon folder (icons.py), as a picture to colour."""
    if not isinstance(icon_name, str) or not icon_name:
        return None
    k = ("classic", icon_name)
    if k not in _paths:
        _paths[k] = _classic_find(icon_name)
    return _paths[k]


def _classic_find(icon_name):
    pre = icon_name.lower() + "__"
    try:
        for f in sorted(os.listdir(_classic_dir())):
            if f.startswith(pre) and f.endswith(".png"):
                return os.path.join(_classic_dir(), f)
    except OSError:
        pass
    return None


def _pixels(token):
    """(w, h, RGBA floats, bottom row first) of a source: ("IMG", image name) or ("FILE", path); None if unreadable."""
    if token in _src:
        return _src[token]
    import numpy as np
    out = None
    kind, ref = token
    img, temp = None, False
    try:
        if kind == "IMG":
            img = bpy.data.images.get(ref)
        else:
            img, temp = bpy.data.images.load(ref, check_existing=False), True
        if img is not None and img.size[0] and img.size[1]:
            w, h = img.size
            a = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(a)
            out = (w, h, a.reshape(h, w, 4))
            _info[token] = f"{w} x {h}"
    except Exception:
        out = None
    finally:
        if temp and img is not None:
            bpy.data.images.remove(img)
    _src[token] = out
    return out


def _fit(w, h, a, n):
    """The picture fitted into n x n (kept in proportion, centred, averaged down, transparent around it)."""
    import numpy as np
    s = n / max(w, h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    ys = (np.arange(h) * nh // h).clip(0, nh - 1)
    xs = (np.arange(w) * nw // w).clip(0, nw - 1)
    pre = a.copy()
    pre[..., :3] *= pre[..., 3:4]                          # average with the transparency, then undo it
    acc = np.zeros((nh, nw, 4), np.float32)
    cnt = np.zeros((nh, nw, 1), np.float32)
    np.add.at(acc, (ys[:, None], xs[None, :]), pre)
    np.add.at(cnt, (ys[:, None], xs[None, :]), 1.0)
    acc /= np.maximum(cnt, 1.0)
    al = acc[..., 3:4]
    acc[..., :3] = np.where(al > 1e-6, acc[..., :3] / np.maximum(al, 1e-6), 0.0)
    out = np.zeros((n, n, 4), np.float32)
    y0, x0 = (n - nh) // 2, (n - nw) // 2
    out[y0:y0 + nh, x0:x0 + nw] = acc
    return out


def _to_srgb(c):
    return tuple(v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in c[:3])


def _make(token, rgb):
    """icon_value of source `token` coloured `rgb` (display colour, or None for its own colours), or None."""
    key = (token, None if rgb is None else tuple(round(v, 3) for v in rgb))
    iv = _made.get(key)
    if iv is not None:
        return iv
    px = _pixels(token)
    if px is None:
        _made[key] = 0
        return None
    import numpy as np
    big = _fit(*px, SIZE)
    if rgb is not None:                                    # colour: the picture's lightness times the colour
        v = big[..., :3].max(axis=2, keepdims=True)
        big[..., :3] = v * np.array(rgb[:3], np.float32)
    small = _fit(SIZE, SIZE, big, 32)
    if _pcoll[0] is None:
        from bpy.utils import previews
        _pcoll[0] = previews.new()
    name = f"b4dicon{len(_made)}"
    p = _pcoll[0].new(name)
    p.image_size = (SIZE, SIZE)
    p.image_pixels_float.foreach_set(big.ravel())
    p.icon_size = (32, 32)
    p.icon_pixels_float.foreach_set(small.ravel())
    _made[key] = p.icon_id
    return p.icon_id


def _source(s, fallback):
    """The picture an icon is made from: the loaded file, the named picture, or `fallback` (a token or None)."""
    if s.image is not None:
        return ("IMG", s.image.name)
    if s.file:
        p = _picture_path(s.file)
        if p:
            return ("FILE", p)
    return fallback


def shown():
    from . import settings
    try:
        return settings.get().om_custom_icons
    except Exception:
        return True


def object_icon(ob):
    """icon_value of object `ob`'s custom icon, or None for its usual one. Cheap when nothing is set."""
    s = getattr(ob, "b4d_icon", None)
    if s is None or not (s.file or s.image is not None or s.color != "NONE") or not shown():
        return None
    from . import icon_map, managers
    fb = _picture_path(icon_map.for_object(ob)) or _classic_path(managers.type_icon(ob))
    tok = _source(s, ("FILE", fb) if fb else None)
    if tok is None:
        return None
    rgb = None
    if s.color == "DISPLAY":
        rgb = _to_srgb(ob.color)
    elif s.color == "CUSTOM":
        rgb = tuple(s.rgb)
    return _make(tok, rgb)


def tag_icon(ob, key, usual):
    """icon_value of tag `key`'s custom icon on `ob`, or None for `usual` (its usual icon: name or icon_value)."""
    if not ob.b4d_tag_icons or not shown():
        return None
    s = tag_settings(ob, key)
    if not is_set(s):
        return None
    from . import icon_map
    base = key.partition("|")[0]
    fb = _picture_path(icon_map.TAG.get(key) or icon_map.TAG.get(base)) or _classic_path(usual)
    tok = _source(s, ("FILE", fb) if fb else None)
    if tok is None:
        return None
    return _make(tok, tuple(s.rgb) if s.tint else None)


def tintable(ob, key=None):
    """Whether the usual icon can be coloured without picking a picture (False: a picture must be picked first)."""
    from . import icon_map, managers
    if key is None:
        return bool(_picture_path(icon_map.for_object(ob)) or _classic_path(managers.type_icon(ob)))
    from . import om_menu
    usual = om_menu.TAGS[key][2] if key in om_menu.TAGS else None
    return bool(_picture_path(icon_map.TAG.get(key) or icon_map.TAG.get(key.partition("|")[0])) or _classic_path(usual))


# --- the Icon rows (Basic page of an object, top of a tag's page) -----------------------------------------------------
def draw_rows(col, ob, key=None):
    s = ob.b4d_icon if key is None else tag_settings(ob, key)
    box = col.column(align=False)
    row = box.row(align=True)
    if s is None:                                           # a tag with nothing set yet: the field makes its settings
        row.operator("blenda4d.icon_new_tag", text="Icon File / ID").key = key
    else:
        row.prop(s, "file", text="Icon File / ID")
    op = row.operator("blenda4d.icon_load", text="", icon="FILEBROWSER")
    op.key = key or ""
    if s is not None and (s.file or s.image is not None):
        iv = object_icon(ob) if key is None else tag_icon(ob, key, None)
        info = _info.get(("IMG", s.image.name)) if s.image is not None else "Blenda 4D picture"
        sub = box.row()
        sub.label(text="")
        sub.label(text=f"{info or ''}", icon_value=iv or 0)
    if key is None:
        r = box.row(align=True)
        r.prop(ob.b4d_icon, "color", text="Icon Color")   # a dropdown: "Display Color" fits in a narrow panel
        sub = box.column()
        sub.active = ob.b4d_icon.color == "CUSTOM"
        sub.prop(ob.b4d_icon, "rgb", text="Color")
    elif s is not None:
        box.prop(s, "tint", text="Icon Color")
        sub = box.column()
        sub.active = s.tint
        sub.prop(s, "rgb", text="Color")
    if not (s is not None and (s.file or s.image is not None)) and not tintable(ob, key) and s is not None and \
            (s.color != "NONE" if key is None else s.tint):
        box.label(text="This icon can't be coloured: pick a picture first", icon="INFO")
    r = box.row(align=True)
    r.operator("blenda4d.icon_preset_load", text="Load Preset...").key = key or ""
    r.operator("blenda4d.icon_preset_save", text="Save Preset...").key = key or ""


# --- operators --------------------------------------------------------------------------------------------------------
def _targets(context, key):
    """The icon settings to change: the active object's tag `key`, or the icon of every selected object (several
    objects change together, as any row does with several selected)."""
    ob = context.view_layer.objects.active if context.view_layer else None
    if key:
        return [tag_settings(ob, key, create=True)] if ob is not None else []
    obs = [o for o in context.selected_objects if hasattr(o, "b4d_icon")]
    if ob is not None and ob not in obs:
        obs.insert(0, ob)
    return [o.b4d_icon for o in obs]


class BLENDA4D_OT_icon_new_tag(bpy.types.Operator):
    bl_idname = "blenda4d.icon_new_tag"
    bl_label = "Icon File / ID"
    bl_description = "Give this tag an icon of its own: a picture file (the folder button) or one of Load Preset's"
    bl_options = {"UNDO", "INTERNAL"}
    key: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        _targets(context, self.key)
        return {"FINISHED"}


class BLENDA4D_OT_icon_load(bpy.types.Operator):
    bl_idname = "blenda4d.icon_load"
    bl_label = "Load Icon"
    bl_description = "Pick a picture file for the icon. It is kept inside the .blend, so it travels with the file"
    bl_options = {"UNDO", "INTERNAL"}
    key: bpy.props.StringProperty(options={"SKIP_SAVE"})
    filepath: bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_image: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        img = _pack(self.filepath)
        if img is None:
            self.report({"WARNING"}, "That file can't be used as an icon (use a PNG or JPEG)")
            return {"CANCELLED"}
        for s in _targets(context, self.key):
            s.image = img
            s["file"] = img["b4d_icon_name"]
        _redraw()
        return {"FINISHED"}


def _preset_dir(create=False):
    return bpy.utils.user_resource("SCRIPTS", path=os.path.join("presets", "blenda4d", "icons"), create=create)


def user_presets():
    d = _preset_dir()
    try:
        return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
    except OSError:
        return []


def _preset_icon(name):
    d = _preset_dir()
    try:
        with open(os.path.join(d, name + ".json")) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return 0, None
    pic = data.get("picture")
    path = os.path.join(d, pic) if data.get("own") else _picture_path(pic)
    if not path or not os.path.isfile(path):
        return 0, data
    rgb = tuple(data["rgb"]) if data.get("color") == "CUSTOM" else None
    return _make(("FILE", path), rgb) or 0, data


class BLENDA4D_OT_icon_preset_apply(bpy.types.Operator):
    bl_idname = "blenda4d.icon_preset_apply"
    bl_label = "Use Icon"
    bl_description = "Use this icon"
    bl_options = {"UNDO", "INTERNAL"}
    key: bpy.props.StringProperty(options={"SKIP_SAVE"})
    picture: bpy.props.StringProperty(options={"SKIP_SAVE"})       # one of Blenda 4D's pictures
    preset: bpy.props.StringProperty(options={"SKIP_SAVE"})        # a saved preset

    def execute(self, context):
        targets = _targets(context, self.key)
        if self.picture:
            for s in targets:
                s.image = None
                s["file"] = self.picture
        elif self.preset:
            _iv, data = _preset_icon(self.preset)
            if data is None:
                return {"CANCELLED"}
            img = None
            if data.get("own"):
                img = _pack(os.path.join(_preset_dir(), data["picture"]))
            for s in targets:
                s.image = img
                s["file"] = img["b4d_icon_name"] if img is not None else data.get("picture", "")
                s.rgb = data.get("rgb", s.rgb)
                if self.key:
                    s.tint = data.get("color") == "CUSTOM"
                else:
                    s.color = data.get("color", "NONE")
        _redraw()
        return {"FINISHED"}


class BLENDA4D_MT_icon_presets(bpy.types.Menu):
    """Load Preset's grid: your saved presets, then Blenda 4D's own pictures. A click uses one and closes the grid."""
    bl_idname = "BLENDA4D_MT_icon_presets"
    bl_label = "Load Preset"

    def draw(self, context):
        lay = self.layout
        key = context.window_manager.b4d_icon_key
        mine = user_presets()
        if mine:
            lay.label(text="Your Presets")
            g = lay.grid_flow(columns=24, even_columns=True, align=True)
            for n in mine:
                iv, _d = _preset_icon(n)
                op = g.operator("blenda4d.icon_preset_apply", text="", icon_value=iv or 0)
                op.key, op.preset = key, n
            lay.separator()
        lay.label(text="Blenda 4D Pictures")
        g = lay.grid_flow(columns=24, even_columns=True, align=True)
        for n in picture_names():
            iv = _make(("FILE", _picture_path(n)), None)
            op = g.operator("blenda4d.icon_preset_apply", text="", icon_value=iv or 0)
            op.key, op.picture = key, n


class BLENDA4D_OT_icon_preset_load(bpy.types.Operator):
    bl_idname = "blenda4d.icon_preset_load"
    bl_label = "Load Preset"
    bl_description = "Pick an icon: one you saved, or one of Blenda 4D's own pictures"
    bl_options = {"INTERNAL"}
    key: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        context.window_manager.b4d_icon_key = self.key
        bpy.ops.wm.call_menu(name=BLENDA4D_MT_icon_presets.bl_idname)
        return {"FINISHED"}


class BLENDA4D_OT_icon_preset_save(bpy.types.Operator):
    bl_idname = "blenda4d.icon_preset_save"
    bl_label = "Save Icon Preset"
    bl_description = "Save this icon and its colour, to use again from Load Preset..."
    bl_options = {"INTERNAL"}
    key: bpy.props.StringProperty(options={"SKIP_SAVE"})
    name: bpy.props.StringProperty(name="Name", default="My Icon")

    @classmethod
    def poll(cls, context):
        return context.view_layer.objects.active is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        ob = context.view_layer.objects.active
        s = ob.b4d_icon if not self.key else tag_settings(ob, self.key)
        if s is None or not is_set(s):
            self.report({"WARNING"}, "Give the icon a picture or a colour first")
            return {"CANCELLED"}
        import re
        name = re.sub(r'[\\/:*?"<>|]', "_", self.name.strip()) or "Icon"      # your name, minus what a file can't hold
        d = _preset_dir(create=True)
        data = {"color": ("CUSTOM" if s.tint else "NONE") if self.key else s.color, "rgb": list(s.rgb)}
        if s.image is not None:                            # an own picture: a copy goes with the preset
            pic = name + ".png"
            img = s.image.copy()
            try:
                img.filepath_raw = os.path.join(d, pic)
                img.file_format = "PNG"
                img.save()
            finally:
                bpy.data.images.remove(img)
            data.update(picture=pic, own=True)
            _src.pop(("FILE", os.path.join(d, pic)), None)
        else:
            from . import icon_map
            data.update(picture=s.file or (icon_map.for_object(ob) if not self.key else ""), own=False)
        with open(os.path.join(d, name + ".json"), "w") as f:
            json.dump(data, f)
        self.report({"INFO"}, f"Saved icon preset {name}")
        return {"FINISHED"}


classes = (B4DIcon, BLENDA4D_OT_icon_new_tag, BLENDA4D_OT_icon_load, BLENDA4D_OT_icon_preset_apply,
           BLENDA4D_MT_icon_presets, BLENDA4D_OT_icon_preset_load, BLENDA4D_OT_icon_preset_save)


def _forget(*_a):
    """A file opened or undone: loaded pictures may differ under the same names."""
    _src.clear()
    _made.clear()
    if _pcoll[0] is not None:
        _pcoll[0].clear()


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.b4d_icon = bpy.props.PointerProperty(type=B4DIcon)
    bpy.types.Object.b4d_tag_icons = bpy.props.CollectionProperty(type=B4DIcon)
    bpy.types.WindowManager.b4d_icon_key = bpy.props.StringProperty(options={"SKIP_SAVE"})   # the tag Load Preset is for
    if _forget not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_forget)


def unregister():
    if _forget in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_forget)
    for n in ("b4d_icon", "b4d_tag_icons"):
        if hasattr(bpy.types.Object, n):
            delattr(bpy.types.Object, n)
    if hasattr(bpy.types.WindowManager, "b4d_icon_key"):
        del bpy.types.WindowManager.b4d_icon_key
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    if _pcoll[0] is not None:
        from bpy.utils import previews
        previews.remove(_pcoll[0])
        _pcoll[0] = None
    _made.clear()
    _src.clear()
