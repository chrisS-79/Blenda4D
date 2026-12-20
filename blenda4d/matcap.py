# SPDX-License-Identifier: GPL-3.0-or-later
"""Matcap materials: New Material > Matcap in the Material Manager.

A matcap is a picture of a lit ball. The material looks the picture up by which way each point of the surface faces
the camera, so an object looks clay, metal, wax or toon with no lights at all. Blender shows matcaps only as the
lighting of the whole viewport in Solid mode; here a matcap is a real material: one per object, in the Material
Manager, and in the rendered view and final renders (EEVEE and Cycles).

The built-in matcaps are the ones that come with Blender (datafiles/studiolights/matcap, CC0). A matcap picture is
packed into the .blend, so the file still shows it on another computer. The material is plain Blender shader nodes
(Geometry normal > camera space > picture > Emission), so it opens in plain Blender too."""
import os

import bpy

MARK = "b4d_matcap"            # material["b4d_matcap"] = the matcap's name: the Material Editor shows its Matcap page
SKIP = {"brush_thumbnail_preview"}
_pcoll = [None]
_icons = {}                    # picture path -> icon_value of its round preview


def folder():
    return bpy.utils.system_resource("DATAFILES", path=os.path.join("studiolights", "matcap")) or ""


def built_in():
    """[(name, path)] of the matcaps that come with Blender, sorted by name."""
    try:
        files = sorted(f for f in os.listdir(folder()) if f.lower().endswith((".exr", ".png", ".jpg")))
    except OSError:
        return []
    return [(os.path.splitext(f)[0], os.path.join(folder(), f)) for f in files if os.path.splitext(f)[0] not in SKIP]


def pretty(name):
    return name.replace("+", " +").replace("_", " ").title()


# --- the node setup -------------------------------------------------------------------------------------------------
_combined = {}                 # matcap path -> a file with its shine added in (or the path itself)


def _with_shine(path):
    """Some matcaps keep their shine (highlight) in a second layer of the EXR, which a plain image load leaves out;
    Blender adds it in its Solid view. This adds it in once, into a file in the temporary folder (the picture is packed
    into the .blend from there, so the temporary file is never needed again)."""
    got = _combined.get(path)
    if got is not None:
        return got
    out = path
    if path.lower().endswith(".exr"):
        try:
            import numpy as np
            import OpenImageIO as oiio
            buf = oiio.ImageBuf(path)
            names = list(buf.spec().channelnames)
            if all(f"{l}.{c}" in names for l in ("diffuse", "specular") for c in "RGB"):
                px = buf.get_pixels(oiio.FLOAT)                    # height x width x channels
                rgb = np.stack([px[..., names.index(f"diffuse.{c}")] + px[..., names.index(f"specular.{c}")]
                                for c in "RGB"], axis=-1)
                rgba = np.concatenate([rgb, np.ones(rgb.shape[:2] + (1,), np.float32)], axis=-1)
                import tempfile
                d = os.path.join(tempfile.gettempdir(), "blenda4d_matcaps")
                os.makedirs(d, exist_ok=True)
                out = os.path.join(d, os.path.basename(path))
                spec = oiio.ImageSpec(rgba.shape[1], rgba.shape[0], 4, oiio.FLOAT)
                o = oiio.ImageOutput.create(out)
                o.open(out, spec)
                o.write_image(np.ascontiguousarray(rgba))
                o.close()
        except Exception:
            out = path
    _combined[path] = out
    return out


def _image(path):
    for img in bpy.data.images:
        if img.get("b4d_matcap_src") == path:
            return img
    img = bpy.data.images.load(_with_shine(path), check_existing=False)
    img.name = "Matcap " + pretty(os.path.splitext(os.path.basename(path))[0])
    try:
        img.pack()
    except RuntimeError:
        pass
    img["b4d_matcap_src"] = path
    return img


def build(mat, path):
    """Make `mat` a matcap material showing picture `path` (Brightness and Flip are kept if it already was one)."""
    mat.use_nodes = True
    nt = mat.node_tree
    old = nodes(mat)
    strength = old["emit"].inputs["Strength"].default_value if old else 1.0
    flip = bool(mat.get("b4d_matcap_flip", False))
    nt.nodes.clear()
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-900, 0)
    tr = nt.nodes.new("ShaderNodeVectorTransform")
    tr.vector_type, tr.convert_from, tr.convert_to = "NORMAL", "WORLD", "CAMERA"
    tr.location = (-700, 0)
    uv = nt.nodes.new("ShaderNodeVectorMath")                 # camera-space normal (-1..1) -> picture place (0..1)
    uv.operation = "MULTIPLY_ADD"
    uv.name = uv.label = "Matcap Place"
    uv.inputs[1].default_value = (-0.5 if flip else 0.5, 0.5, 0.5)
    uv.inputs[2].default_value = (0.5, 0.5, 0.5)
    uv.location = (-500, 0)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.name = tex.label = "Matcap"
    tex.image = _image(path)
    tex.extension = "EXTEND"
    tex.location = (-300, 0)
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.name = "Matcap Light"
    emit.inputs["Strength"].default_value = strength
    emit.location = (0, 0)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (200, 0)
    nt.links.new(geo.outputs["Normal"], tr.inputs["Vector"])
    nt.links.new(tr.outputs["Vector"], uv.inputs[0])
    nt.links.new(uv.outputs["Vector"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    new = os.path.splitext(os.path.basename(path))[0]
    was = mat.get(MARK)
    if was and was != new and mat.name.startswith("Matcap " + pretty(was)):     # still the name it was given: follow
        mat.name = "Matcap " + pretty(new)                                    # the new picture (a name of yours stays)
    mat[MARK] = new
    mat.diffuse_color = (*_average(tex.image), 1.0)          # the Solid view and the Object Manager's swatch


def _average(img):
    try:
        import numpy as np
        a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(a)
        a = a.reshape(-1, 4)
        h = img.size[1]
        mid = a.reshape(h, -1, 4)[h // 4: 3 * h // 4, img.size[0] // 4: 3 * img.size[0] // 4]   # the ball, not the corners
        return tuple(float(v) for v in mid[..., :3].reshape(-1, 3).mean(axis=0))
    except Exception:
        return (0.8, 0.8, 0.8)


def nodes(mat):
    """{"tex", "emit", "place"} of a matcap material, or None when it is not one (or its nodes were rebuilt by hand)."""
    if not mat or not mat.get(MARK) or not mat.use_nodes:
        return None
    n = mat.node_tree.nodes
    tex, emit, place = n.get("Matcap"), n.get("Matcap Light"), n.get("Matcap Place")
    if tex is None or emit is None or place is None:
        return None
    return {"tex": tex, "emit": emit, "place": place}


def _flip_get(mat):
    return bool(mat.get("b4d_matcap_flip", False))


def _flip_set(mat, v):
    mat["b4d_matcap_flip"] = bool(v)
    n = nodes(mat)
    if n is not None:
        n["place"].inputs[1].default_value = (-0.5 if v else 0.5, 0.5, 0.5)


# --- previews: round pictures for the grid -------------------------------------------------------------------------
def preview(path):
    """icon_value of a matcap's round preview (a picture file made once by _preview_png), or 0. Safe while drawing."""
    iv = _icons.get(path)
    if iv is not None:
        return iv
    png = _preview_png(os.path.splitext(os.path.basename(path))[0], path)
    if not png:
        _icons[path] = 0
        return 0
    if _pcoll[0] is None:
        from bpy.utils import previews
        _pcoll[0] = previews.new()
    p = _pcoll[0].get(png) or _pcoll[0].load(png, png, "IMAGE")
    _icons[path] = p.icon_id
    return p.icon_id


# --- operators and the grid -----------------------------------------------------------------------------------------
def _target(context):
    """The material the grid changes ("" makes a new one)."""
    return bpy.data.materials.get(context.window_manager.b4d_matcap_for or "")


def _apply(context, path, target_name):
    mat = bpy.data.materials.get(target_name) if target_name else None
    if mat is None:
        mat = bpy.data.materials.new("Matcap " + pretty(os.path.splitext(os.path.basename(path))[0]))
    build(mat, path)
    context.window_manager.b4d_material = mat.name
    from . import matman
    matman._tag_redraw()
    return mat


class BLENDA4D_OT_matcap_new(bpy.types.Operator):
    bl_idname = "blenda4d.matcap_new"
    bl_label = "Matcap"
    bl_description = "A Matcap material: the look of this lit ball on any object, with no lights needed"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}
    path: bpy.props.StringProperty(options={"SKIP_SAVE", "HIDDEN"})
    target: bpy.props.StringProperty(options={"SKIP_SAVE", "HIDDEN"})     # a material to change instead

    def execute(self, context):
        if not os.path.isfile(self.path):
            return {"CANCELLED"}
        _apply(context, self.path, self.target)
        return {"FINISHED"}


class BLENDA4D_OT_matcap_load(bpy.types.Operator):
    bl_idname = "blenda4d.matcap_load"
    bl_label = "Load Matcap..."
    bl_description = "Use a matcap picture of your own (PNG, JPEG or EXR). It is kept inside the .blend"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}
    target: bpy.props.StringProperty(options={"SKIP_SAVE", "HIDDEN"})
    filepath: bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_image: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        self.target = self.target or context.window_manager.b4d_matcap_for
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            _apply(context, self.filepath, self.target)
        except Exception:
            self.report({"WARNING"}, "That file can't be used as a matcap")
            return {"CANCELLED"}
        return {"FINISHED"}


class BLENDA4D_MT_matcaps(bpy.types.Menu):
    """The matcap list: Blender's built-in matcaps, each with its ball, and Load Matcap... for your own."""
    bl_idname = "BLENDA4D_MT_matcaps"
    bl_label = "Matcap"

    def draw(self, context):
        lay = self.layout
        target = context.window_manager.b4d_matcap_for
        g = lay.grid_flow(columns=2, even_columns=True, align=False)
        for name, path in built_in():
            op = g.operator("blenda4d.matcap_new", text=pretty(name), icon_value=preview(path))
            op.path, op.target = path, target
        lay.separator()
        lay.operator("blenda4d.matcap_load", text="Load Matcap...", icon="FILEBROWSER").target = target


_enum = {}                     # own matcap name ("" for none) -> the grid's items. Kept for good: Blender reads the
                               # names straight from these strings, so a list made fresh each time shows garbled names


def _pick_items(self, context):
    own = self.get(MARK) or ""
    names = {n for n, _p in built_in()}
    key = own if own and own not in names else ""
    got = _enum.get(key)
    if got is None:
        got = [(n, pretty(n), "", preview(p), i) for i, (n, p) in enumerate(built_in())]
        if key:                                           # your own matcap: shown too, so the grid shows what is used
            n = nodes(self)
            src = n["tex"].image.get("b4d_matcap_src", "") if n and n["tex"].image else ""
            got.append((key, pretty(key), "Your own matcap", preview(src) if os.path.isfile(src) else 0, len(got)))
        _enum[key] = got
    return got


def _pick_get(mat):
    names = [n for n, _p in built_in()]
    own = mat.get(MARK)
    return names.index(own) if own in names else len(names) if own else 0


def _pick_set(mat, i):
    caps = built_in()
    if 0 <= i < len(caps):
        build(mat, caps[i][1])
        from . import matman
        matman._tag_redraw()


class BLENDA4D_OT_matcap_pick(bpy.types.Operator):
    bl_idname = "blenda4d.matcap_pick"
    bl_label = "Matcap"
    bl_description = "Pick a matcap"
    bl_options = {"INTERNAL"}
    target: bpy.props.StringProperty(options={"SKIP_SAVE"})       # "" : New Material > Matcap makes a new material

    def execute(self, context):
        context.window_manager.b4d_matcap_for = self.target
        bpy.ops.wm.call_menu(name=BLENDA4D_MT_matcaps.bl_idname)
        return {"FINISHED"}


# --- the Asset Browser: a Matcaps folder with every built-in matcap (particles_presets.OTHERS) --------------------
FOLDER = "Presets/Matcaps"
LIBRARY = "@presets"
TYPE = "presets"


class _Presets(dict):                  # id -> path, read when asked (Blender's folder is only known once it runs)
    def _fill(self):
        if not dict.__len__(self):
            dict.update(self, {"matcap_" + n: p for n, p in built_in()})

    def __contains__(self, k):
        self._fill()
        return dict.__contains__(self, k)

    def __iter__(self):
        self._fill()
        return dict.__iter__(self)

    def __len__(self):
        self._fill()
        return dict.__len__(self)

    def items(self):
        self._fill()
        return dict.items(self)


PRESETS = _Presets()


def _preview_png(name, path):
    """A round preview picture of a matcap, made once into Blenda's cache folder. Uses no Blender data, so it can run
    while a panel or menu draws."""
    from . import assets_library as lib
    d = os.path.join(lib.cache_root(), "matcaps")
    png = os.path.join(d, name + ".png")
    try:
        if os.path.exists(png) and os.path.getmtime(png) >= os.path.getmtime(path):
            return png
        import numpy as np
        import OpenImageIO as oiio
        buf = oiio.ImageBuf(_with_shine(path))
        spec = buf.spec()
        px = np.asarray(buf.get_pixels(oiio.FLOAT), np.float32).reshape(spec.height, spec.width, spec.nchannels)
        rgb = px[..., :3] if spec.nchannels >= 3 else np.repeat(px[..., :1], 3, axis=-1)
        if path.lower().endswith((".exr", ".hdr")):          # light values: to screen colour
            c = np.clip(rgb, 0.0, 1.0)
            rgb = np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)
        a = np.concatenate([rgb, np.ones(rgb.shape[:2] + (1,), np.float32)], axis=-1)
        n = 256
        from . import custom_icons as ci
        big = ci._fit(spec.width, spec.height, np.ascontiguousarray(a), n)
        yy, xx = np.mgrid[0:n, 0:n]
        r = (n - 1) / 2
        big[..., 3] = np.clip(r + 0.5 - np.sqrt((xx - r) ** 2 + (yy - r) ** 2), 0.0, 1.0)     # round, soft edge
        os.makedirs(d, exist_ok=True)
        out = oiio.ImageOutput.create(png)
        out.open(png, oiio.ImageSpec(n, n, 4, oiio.UINT8))
        out.write_image(np.ascontiguousarray(np.clip(big * 255 + 0.5, 0, 255).astype(np.uint8)))
        out.close()
    except Exception:
        return ""
    return png


def rows():
    """The built-in matcaps as Asset Browser entries, in the Matcaps folder."""
    return [{"name": "Matcap " + pretty(n), "type": TYPE, "blend": LIBRARY, "library": LIBRARY, "catalog": FOLDER,
             "tags": ["matcap", "material"] + n.split("_")[:1], "id": "matcap_" + n,
             "description": "A Matcap material: this look on any object, with no lights needed",
             "preview": _preview_png(n, p), "mtime": 0} for n, p in built_in()]


def find(name):
    return next((r for r in rows() if r["name"] == name), None)


def place(context, a, location=None, target=None):
    """Dropped or double-clicked: a Matcap material (one per matcap, reused) on the target or the selected objects."""
    path = PRESETS.get(a["id"]) if a["id"] in PRESETS else None
    if not path:
        return None
    name = a["name"]
    mat = next((m for m in bpy.data.materials if m.get(MARK) == a["id"][len("matcap_"):] and m.name.startswith(name)),
               None)
    if mat is None:
        mat = bpy.data.materials.new(name)
        build(mat, path)
    obs = [target] if target is not None else list(context.selected_objects)
    for ob in obs:
        if ob is None or not hasattr(ob.data, "materials"):
            continue
        if ob.material_slots:
            ob.material_slots[ob.active_material_index].material = mat
        else:
            ob.data.materials.append(mat)
    context.window_manager.b4d_material = mat.name
    return mat


# --- the Material Editor's Matcap page -----------------------------------------------------------------------------
def draw_page(col, mat):
    """The rows of a matcap material (matpage.py): the picture, Brightness, Flip. False if `mat` is no matcap."""
    n = nodes(mat)
    if n is None:
        return False
    img = n["tex"].image
    row = col.row()                                   # the ball: a click opens every matcap as balls (Blender's own
    row.template_icon_view(mat, "b4d_matcap_pick", show_labels=True, scale=6.0, scale_popup=4.0)   # matcap grid)
    sp = col.split(factor=0.4, align=True)
    lab = sp.row()
    lab.alignment = "RIGHT"
    lab.label(text="Picture")
    pick = sp.row(align=True)
    pick.label(text=pretty(mat[MARK]))
    pick.operator("blenda4d.matcap_load", text="", icon="FILEBROWSER").target = mat.name
    col.prop(n["emit"].inputs["Strength"], "default_value", text="Brightness")
    col.prop(mat, "b4d_matcap_flip", text="Flip")
    return True


classes = (BLENDA4D_OT_matcap_new, BLENDA4D_OT_matcap_load, BLENDA4D_MT_matcaps, BLENDA4D_OT_matcap_pick)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.b4d_matcap_for = bpy.props.StringProperty(options={"SKIP_SAVE"})
    bpy.types.Material.b4d_matcap_pick = bpy.props.EnumProperty(
        name="Matcap", description="Pick a matcap", items=_pick_items, get=_pick_get, set=_pick_set, options=set())
    bpy.types.Material.b4d_matcap_flip = bpy.props.BoolProperty(
        name="Flip", description="Mirror the matcap left to right, for a matcap lit from the other side",
        get=_flip_get, set=_flip_set, options=set())


def unregister():
    for n, t in (("b4d_matcap_for", bpy.types.WindowManager), ("b4d_matcap_flip", bpy.types.Material),
                 ("b4d_matcap_pick", bpy.types.Material)):
        if hasattr(t, n):
            delattr(t, n)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    if _pcoll[0] is not None:
        from bpy.utils import previews
        previews.remove(_pcoll[0])
        _pcoll[0] = None
    _icons.clear()
