# SPDX-License-Identifier: GPL-3.0-or-later
"""Layers: groups of objects and materials, across any hierarchy, that are switched together.

Each layer has a name, a colour, a place in a tree of layers and ten switches:
  S Solo         while any layer is soloed, everything not on a soloed layer is hidden in the viewport, renders and
                 managers, and its animation stops
  V View         shown in the viewport
  R Render       shown in renders
  M Manager      listed in the Object Manager and Material Manager
  L Locked       cannot be selected or changed
  A Animation    its keys play
  G Generators   its generators make their geometry
  D Deformers    the deformers bending it work (the layer belongs on the bent object, not on the deformer)
  E Expressions  its constraints and drivers work
  X Linked       objects it brings in from other .blend files are shown

A child object does not take its parent's layer: every item is on the layer it is put on, or on none.

The layers live on the scene (scene.b4d_layers) and an item names its layer by number (b4d_layer, 0 = none), so they
save with the .blend, undo cleanly and can be kept per variation: an object's layer is one of its settings, and each
layer's switches and colour are settings of the scene (variations.SCENE_PATHS).

apply() makes the scene follow the layers. It runs after any change that alters what the layers say (a cheap
signature is compared on every update), and it changes only what differs. Everything it changes it notes on the item
(_b4d_lay_* keys), so switching a layer back restores what the user had: a curve they had muted stays muted."""
import colorsys
import json
import random

import bpy

SWITCHES = (
    ("solo", "S", "Solo", "Show only what is on soloed layers: everything else is hidden in the viewport, renders and "
                          "managers, and its animation stops"),
    ("view", "V", "View", "Show the layer's objects in the viewport (Hide in Viewport in Blender)"),
    ("render", "R", "Render", "Show the layer's objects in renders (Disable in Renders in Blender)"),
    ("manager", "M", "Manager", "List the layer's objects and materials in the Object Manager and Material Manager"),
    ("locked", "L", "Locked", "Protect the layer's objects: they cannot be selected or changed (Disable Selection in "
                              "Blender)"),
    ("animation", "A", "Animation", "Play the keys of the layer's objects (muted channels in Blender)"),
    ("generators", "G", "Generators", "Let the layer's generators make their geometry: Extrude, Sweep, Subdivision "
                                      "Surface, Cloner and the like"),
    ("deformers", "D", "Deformers", "Let deformers bend the layer's objects. Put the layer on the bent object, not on "
                                    "the deformer (modifiers in Blender)"),
    ("expressions", "E", "Expressions", "Let the layer's objects follow their constraints and drivers"),
    ("xref", "X", "Linked", "Show objects the layer brings in from other .blend files (linked data in Blender)"),
)
KEYS = tuple(s[0] for s in SWITCHES)
DEFAULTS = {"solo": False, "locked": False}
GEN_FLAG, DEF_FLAG = "_b4d_lay_gen", "_b4d_lay_def"
DEFORM_TYPES = {"ARMATURE", "CAST", "CURVE", "DISPLACE", "HOOK", "LAPLACIANDEFORM", "LATTICE", "MESH_DEFORM",
                "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "CORRECTIVE_SMOOTH", "LAPLACIANSMOOTH", "SURFACE_DEFORM",
                "WARP", "WAVE"}
GENERATE_TYPES = {"SUBSURF", "MULTIRES", "ARRAY", "MIRROR", "BOOLEAN", "SOLIDIFY", "SCREW", "SKIN", "BEVEL", "REMESH",
                  "DECIMATE", "WELD", "WIREFRAME", "TRIANGULATE", "BUILD", "EDGE_SPLIT", "MASK"}
_busy = [False]
_sig = {}                    # scene pointer -> the signature of the last apply
_renaming = [False]


# --- the layers ---------------------------------------------------------------------------------------------------

def _changed(self, context):
    redraw()


def _renamed(self, context):
    if _renaming[0]:
        return
    scene = self.id_data
    old = self.prev
    _renaming[0] = True
    try:
        want = self.name.strip() or "Layer"
        name = unique(scene, want, skip=self)
        if name != self.name:
            self.name = name
        self.prev = self.name
    finally:
        _renaming[0] = False
    if old and old != self.name:
        _move_variation_keys(scene, old, self.name)
    redraw()


class BLENDA4D_PG_layer(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty(name="Name", description="The layer's name", update=_renamed)
    prev: bpy.props.StringProperty(options={"HIDDEN"})
    uid: bpy.props.IntProperty(options={"HIDDEN"})
    parent: bpy.props.IntProperty(options={"HIDDEN"}, description="The layer this one sits under (0: the top)")
    color: bpy.props.FloatVectorProperty(name="Color", description="The layer's colour, shown wherever its items are "
                                         "listed", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.5, 0.5, 0.5),
                                         update=_changed)
    open: bpy.props.BoolProperty(default=True, options={"HIDDEN"})
    select: bpy.props.BoolProperty(options={"HIDDEN"})
    solo: bpy.props.BoolProperty(name="Solo", description=SWITCHES[0][3], default=False, update=_changed)
    view: bpy.props.BoolProperty(name="View", description=SWITCHES[1][3], default=True, update=_changed)
    render: bpy.props.BoolProperty(name="Render", description=SWITCHES[2][3], default=True, update=_changed)
    manager: bpy.props.BoolProperty(name="Manager", description=SWITCHES[3][3], default=True, update=_changed)
    locked: bpy.props.BoolProperty(name="Locked", description=SWITCHES[4][3], default=False, update=_changed)
    animation: bpy.props.BoolProperty(name="Animation", description=SWITCHES[5][3], default=True, update=_changed)
    generators: bpy.props.BoolProperty(name="Generators", description=SWITCHES[6][3], default=True, update=_changed)
    deformers: bpy.props.BoolProperty(name="Deformers", description=SWITCHES[7][3], default=True, update=_changed)
    expressions: bpy.props.BoolProperty(name="Expressions", description=SWITCHES[8][3], default=True, update=_changed)
    xref: bpy.props.BoolProperty(name="Linked", description=SWITCHES[9][3], default=True, update=_changed)


def items(scene):
    return scene.b4d_layers if scene is not None and hasattr(scene, "b4d_layers") else ()


def find(scene, uid):
    if not uid:
        return None
    return next((l for l in items(scene) if l.uid == uid), None)


def of(idb, scene=None):
    """The layer an object or material is on, or None."""
    uid = getattr(idb, "b4d_layer", 0)
    return find(scene or bpy.context.scene, uid) if uid else None


def children(scene, uid):
    return [l for l in items(scene) if l.parent == uid]


def descendants(scene, uid):
    out = []
    for c in children(scene, uid):
        out.append(c)
        out.extend(descendants(scene, c.uid))
    return out


def depth(scene, layer):
    d, seen, p = 0, set(), layer.parent
    while p and p not in seen:
        seen.add(p)
        lay = find(scene, p)
        if lay is None:
            break
        d += 1
        p = lay.parent
    return d


def tree(scene, folded=True):
    """(layer, depth) in drawing order; folded layers hide their children. A layer whose parent is gone sits at the top."""
    out, seen = [], set()
    uids = {l.uid for l in items(scene)}

    def walk(parent, d):
        for l in items(scene):
            p = l.parent if l.parent in uids and l.parent != l.uid else 0
            if p != parent or l.uid in seen:
                continue
            seen.add(l.uid)
            out.append((l, d))
            if l.open or not folded:
                walk(l.uid, d + 1)
    walk(0, 0)
    return out


def selected(scene):
    return [l for l in items(scene) if l.select]


def unique(scene, name, skip=None):
    """Numbered names: Layer, Layer.1, Layer.2 ..."""
    taken = {l.name for l in items(scene) if l != skip}
    if name not in taken:
        return name
    stem = name.rsplit(".", 1)[0] if name.rsplit(".", 1)[-1].isdigit() else name
    n = 1
    while f"{stem}.{n}" in taken:
        n += 1
    return f"{stem}.{n}"


def random_color():
    """A clear colour that reads against the dark managers: any hue, fairly saturated, fairly bright."""
    h = random.random()
    return colorsys.hsv_to_rgb(h, random.uniform(0.55, 0.85), random.uniform(0.7, 0.95))


def new(scene, name="Layer", parent=0, color=None):
    lay = scene.b4d_layers.add()
    lay.uid = max([l.uid for l in items(scene)] + [0]) + 1
    _renaming[0] = True
    try:
        lay.name = unique(scene, name, skip=lay)
        lay.prev = lay.name
    finally:
        _renaming[0] = False
    lay.parent = parent
    lay.color = color if color is not None else random_color()
    redraw()
    return lay


def assigned(scene, uid):
    """Objects and materials on layer uid."""
    obs = [o for o in scene.objects if o.b4d_layer == uid]
    mats = [m for m in bpy.data.materials if m.b4d_layer == uid]
    return obs + mats


def assign(idbs, uid, kids=False):
    """Put items on layer uid (0: off any layer). kids: their children too (Ctrl/Cmd)."""
    done = set()
    for idb in idbs:
        group = [idb] + (list(idb.children_recursive) if kids and isinstance(idb, bpy.types.Object) else [])
        for x in group:
            if x.as_pointer() in done:
                continue
            done.add(x.as_pointer())
            if hasattr(x, "b4d_layer") and x.b4d_layer != uid:
                x.b4d_layer = uid
    redraw()


def delete(scene, uids):
    """Delete layers and the layers under them; their items are on no layer afterwards."""
    gone = set()
    for uid in uids:
        gone.add(uid)
        gone.update(l.uid for l in descendants(scene, uid))
    for idb in list(scene.objects) + list(bpy.data.materials):
        if getattr(idb, "b4d_layer", 0) in gone:
            idb.b4d_layer = 0
    for i in reversed(range(len(scene.b4d_layers))):
        if scene.b4d_layers[i].uid in gone:
            scene.b4d_layers.remove(i)
    redraw()


def unused(scene):
    used = {getattr(x, "b4d_layer", 0) for x in list(scene.objects) + list(bpy.data.materials)}
    return [l.uid for l in items(scene) if l.uid not in used and not any(d.uid in used for d in descendants(scene, l.uid))]


def merge(scene, uids):
    """Put the items of several layers on one new layer and delete the old ones. (A layer looked up before the list
    of layers changes can point at another one afterwards: everything is looked up again by number.)"""
    if not uids:
        return None
    first = find(scene, uids[0])
    name = first.name if first else "Layer"
    parent = first.parent if first else 0
    color = tuple(first.color) if first else None
    uid = new(scene, name, parent=parent, color=color).uid
    for old in uids:
        for idb in assigned(scene, old):
            idb.b4d_layer = uid
        for c in children(scene, old):
            if c.uid not in uids:
                c.parent = uid
    delete(scene, uids)
    lay = find(scene, uid)
    lay.name = name                                    # the old name is free again
    return lay


def reparent(scene, uids, parent):
    """Move layers under another layer (0: the top). A layer never goes under itself or its own children."""
    for uid in uids:
        if uid == parent or parent in {d.uid for d in descendants(scene, uid)}:
            continue
        lay = find(scene, uid)
        if lay is not None:
            lay.parent = parent
    p = find(scene, parent)
    if p is not None:
        p.open = True
    redraw()


def set_switch(scene, uid, key, value, branch=False):
    """One switch of a layer (branch: its child layers too, Ctrl/Cmd-click)."""
    for lay in [find(scene, uid)] + (descendants(scene, uid) if branch else []):
        if lay is not None and getattr(lay, key) != value:
            setattr(lay, key, value)


# --- presets: the layer tree and its switches, kept in a file to bring into other scenes ------------------------

def preset_dump(scene):
    return {"layers": [{"name": l.name, "uid": l.uid, "parent": l.parent, "color": list(l.color),
                        **{k: getattr(l, k) for k in KEYS}} for l in items(scene)]}


def preset_merge(scene, data):
    """Add the layers of a preset to the scene's (they join the existing ones)."""
    remap = {}
    for d in data.get("layers", []):
        lay = new(scene, d.get("name", "Layer"), color=tuple(d.get("color", (0.5, 0.5, 0.5)))[:3])
        remap[d.get("uid")] = lay.uid
        for k in KEYS:
            if k in d:
                setattr(lay, k, bool(d[k]))
    for d in data.get("layers", []):
        lay = find(scene, remap.get(d.get("uid")))
        if lay is not None:
            lay.parent = remap.get(d.get("parent"), 0)
    return len(remap)


# --- what the layers say for an item --------------------------------------------------------------------------------

def solo_on(scene):
    return any(l.solo for l in items(scene))


def state(scene, idb):
    """The switches that apply to an item: its layer's, with Solo laid over them."""
    lay = of(idb, scene)
    st = {k: (getattr(lay, k) if lay is not None else DEFAULTS.get(k, True)) for k in KEYS}
    if solo_on(scene) and not (lay is not None and lay.solo):
        for k in ("view", "render", "manager", "animation"):
            st[k] = False
    return st


def _linked(ob):
    if ob.library is not None or ob.override_library is not None:
        return True
    coll = ob.instance_collection if ob.instance_type == "COLLECTION" else None
    return coll is not None and coll.library is not None


def hides(ob, attr):
    """True when the layers hide the object: attr "hide_viewport" or "hide_render"."""
    scene = bpy.context.scene
    if scene is None or not len(items(scene)):
        return False
    st = state(scene, ob)
    if not st["xref"] and _linked(ob):
        return True
    return not st["view" if attr == "hide_viewport" else "render"]


def listed(idb, scene=None):
    """False when the layers keep an item out of the managers."""
    scene = scene or bpy.context.scene
    if scene is None or not len(items(scene)):
        return True
    return state(scene, idb)["manager"]


def locked(ob, scene=None):
    scene = scene or bpy.context.scene
    if scene is None or not len(items(scene)):
        return False
    return state(scene, ob)["locked"]


def is_generator(ob):
    from . import generators
    k = ob.get("b4d_type")
    if k in generators.MOD_KINDS or k in generators.NODE_KINDS:
        return True
    try:
        from . import moclone
        if k in moclone.ICONS:
            return True
    except ImportError:
        pass
    return False


# --- making the scene follow the layers --------------------------------------------------------------------------

def _signature(scene):
    lays = tuple((l.uid, l.parent, tuple(round(c, 4) for c in l.color)) + tuple(getattr(l, k) for k in KEYS)
                 for l in items(scene))
    obs = tuple((o.name, o.b4d_layer, o.b4d_use_color) for o in scene.objects)
    return hash((lays, obs))


def _bag(holder):
    ad = getattr(holder, "animation_data", None)
    if ad is None or ad.action is None:
        return None
    try:
        from bpy_extras import anim_utils
        return anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
    except (ImportError, AttributeError):
        return ad.action


def _holders(ob):
    out = [("o", ob)]
    if getattr(ob, "data", None) is not None and hasattr(ob.data, "animation_data"):
        out.append(("d", ob.data))
    return out


def _json(ob, key):
    try:
        return json.loads(ob.get(key, "[]"))
    except (TypeError, ValueError):
        return []


def _put_json(ob, key, value):
    if value:
        ob[key] = json.dumps(value)
    elif key in ob:
        del ob[key]


def _apply_animation(ob, play):
    key = "_b4d_lay_anim"
    if play:
        for tag, path, index in _json(ob, key):
            holder = dict(_holders(ob)).get(tag)
            bag = _bag(holder) if holder is not None else None
            fc = bag.fcurves.find(path, index=index) if bag is not None else None
            if fc is not None:
                fc.mute = False
        _put_json(ob, key, [])
        return
    muted = _json(ob, key)
    have = {tuple(m) for m in muted}
    for tag, holder in _holders(ob):
        bag = _bag(holder)
        for fc in (bag.fcurves if bag is not None else ()):
            if not fc.mute:
                fc.mute = True
                if (tag, fc.data_path, fc.array_index) not in have:
                    muted.append([tag, fc.data_path, fc.array_index])
    _put_json(ob, key, muted)


def _apply_expressions(ob, on):
    ckey, dkey = "_b4d_lay_con", "_b4d_lay_drv"
    if on:
        for n in _json(ob, ckey):
            c = ob.constraints.get(n)
            if c is not None:
                c.enabled = True
        for tag, path, index in _json(ob, dkey):
            ad = getattr(dict(_holders(ob)).get(tag), "animation_data", None)
            d = ad.drivers.find(path, index=index) if ad is not None else None
            if d is not None:
                d.mute = False
        _put_json(ob, ckey, [])
        _put_json(ob, dkey, [])
        return
    cons = _json(ob, ckey)
    for c in ob.constraints:
        if c.enabled:
            c.enabled = False
            if c.name not in cons:
                cons.append(c.name)
    drvs = _json(ob, dkey)
    for tag, holder in _holders(ob):
        ad = getattr(holder, "animation_data", None)
        for d in (ad.drivers if ad is not None else ()):
            if not d.mute:
                d.mute = True
                drvs.append([tag, d.data_path, d.array_index])
    _put_json(ob, ckey, cons)
    _put_json(ob, dkey, drvs)


def _apply_deformers(ob, on):
    key = "_b4d_lay_defmods"
    if on:
        for n in _json(ob, key):
            m = ob.modifiers.get(n)
            if m is not None:
                m.show_viewport = m.show_render = True
        _put_json(ob, key, [])
        if DEF_FLAG in ob:
            del ob[DEF_FLAG]
    else:
        ob[DEF_FLAG] = True
        mods = _json(ob, key)
        from . import deformers
        for m in ob.modifiers:                         # Blender's own deforming modifiers; Blenda's deformers read
            if m.type in DEFORM_TYPES and (m.show_viewport or m.show_render) \
                    and not m.name.startswith(getattr(deformers, "LATTICE_TAG", "\x00")):     # the flag (deformers.sync)
                m.show_viewport = m.show_render = False
                if m.name not in mods:
                    mods.append(m.name)
        _put_json(ob, key, mods)


def _apply_native_generators(ob, on):
    """A plain Blender object's own generating modifiers (Subdivision Surface, Array, Mirror ...): Blenda's generators
    are switched through their flag instead (is_generator)."""
    key = "_b4d_lay_genmods"
    if on:
        for n in _json(ob, key):
            m = ob.modifiers.get(n)
            if m is not None:
                m.show_viewport = m.show_render = True
        _put_json(ob, key, [])
        return
    mods = _json(ob, key)
    for m in ob.modifiers:
        if m.type in GENERATE_TYPES and (m.show_viewport or m.show_render):
            m.show_viewport = m.show_render = False
            if m.name not in mods:
                mods.append(m.name)
    _put_json(ob, key, mods)


def _apply_lock(ob, lock):
    key = "_b4d_lay_lock"
    mark = ob.get(key)
    if lock and mark is None:
        ob[key] = 1 if ob.hide_select else 2          # 2: the layer locked it, unlock it again later
        ob.hide_select = True
        try:
            ob.select_set(False)
        except RuntimeError:
            pass
    elif not lock and mark is not None:
        if mark == 2:
            ob.hide_select = False
        del ob[key]


# --- Use Color: which colour an object is drawn in (its Display Color, the plain default, or its layer's) ----------
OWN_COLOR = "_b4d_own_color"          # the object's own Display Color while Off or Layer stands in for it
WHITE = (1.0, 1.0, 1.0, 1.0)


def _linear(c):
    """A layer's colour (display colour, as the chips draw it) in the linear colour an object's colour is kept in."""
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c[:3])


def wanted_color(ob, scene=None):
    """The colour Use Color asks for, or None while the object shows its own Display Color."""
    mode = getattr(ob, "b4d_use_color", "ALWAYS")
    if mode == "OFF":
        return WHITE
    if mode == "LAYER":
        lay = of(ob, scene)
        return (*_linear(lay.color), 1.0) if lay is not None else WHITE
    return None


def _apply_color(ob, scene):
    want = wanted_color(ob, scene)
    if want is None:
        return
    if any(abs(a - b) > 1e-4 for a, b in zip(ob.color, want)):
        ob.color = want


def _use_color_changed(ob, context):
    """Off and Layer keep the object's own Display Color aside; Always gives it back."""
    if ob.b4d_use_color == "ALWAYS":
        own = ob.get(OWN_COLOR)
        if own is not None:
            ob.color = tuple(own)
            del ob[OWN_COLOR]
    else:
        if OWN_COLOR not in ob:
            ob[OWN_COLOR] = tuple(ob.color)
        _apply_color(ob, context.scene)
    for a in context.screen.areas if context.screen else ():
        a.tag_redraw()


USE_COLOR_ITEMS = [("OFF", "Off", "Drawn in the plain default colour; the Display Color is kept for later"),
                   ("ALWAYS", "Always", "Drawn in its Display Color (Object Color in Blender)"),
                   ("LAYER", "Layer", "Drawn in its layer's colour, which follows the layer when you change it")]


def _apply_object(scene, ob):
    from . import managers
    _apply_color(ob, scene)
    st = state(scene, ob)
    for attr in ("hide_viewport", "hide_render"):
        k = managers._VIS_KEY[attr]
        if ob.get(k) is None:                          # keep the user's own dot before the layer changes the switch
            ob[k] = managers.vis_state(ob, attr)
        if attr == "hide_render" and "b4d_consumed" in ob:
            continue
        want = managers._hidden(ob, attr) or hides(ob, attr)
        if getattr(ob, attr) != want:
            setattr(ob, attr, want)
    _apply_lock(ob, st["locked"])
    if bool(_json(ob, "_b4d_lay_anim")) == st["animation"]:
        _apply_animation(ob, st["animation"])
    if bool(_json(ob, "_b4d_lay_con") or _json(ob, "_b4d_lay_drv")) == st["expressions"]:
        _apply_expressions(ob, st["expressions"])
    if (DEF_FLAG in ob) == st["deformers"]:
        _apply_deformers(ob, st["deformers"])
    if not ob.get("b4d_type") and bool(_json(ob, "_b4d_lay_genmods")) == st["generators"]:
        _apply_native_generators(ob, st["generators"])
    gen_off = is_generator(ob) and not st["generators"]
    if bool(ob.get(GEN_FLAG)) != gen_off:
        if gen_off:
            ob[GEN_FLAG] = True
        else:
            del ob[GEN_FLAG]
        managers.apply_switch(ob)
        for attr in managers._VIS_KEY:
            managers.apply_vis(ob, attr)
        ob.update_tag()


def apply(scene=None, force=False):
    """Make the scene show what the layers say. Cheap when nothing the layers decide has changed."""
    scene = scene or bpy.context.scene
    if scene is None or _busy[0] or not hasattr(scene, "b4d_layers"):
        return False
    sig = _signature(scene)
    if not force and _sig.get(scene.as_pointer()) == sig:
        return False
    first = scene.as_pointer() not in _sig
    _sig[scene.as_pointer()] = sig
    if first and not len(items(scene)) and not any("_b4d_lay_lock" in o or GEN_FLAG in o or o.b4d_use_color != "ALWAYS"
                                                   for o in scene.objects):
        return False                                   # a scene without layers: nothing to do
    _busy[0] = True
    try:
        from . import variations as V
    except ImportError:
        V = None
    if V is not None:
        V._quiet[0] = True
    try:
        for ob in scene.objects:
            _apply_object(scene, ob)
        for ob in scene.objects:
            if DEF_FLAG in ob or "_b4d_lay_defmods" in ob:
                try:
                    from . import deformers
                    deformers.sync(scene)
                except Exception as ex:                # a deformer that cannot sync must not stop the rest
                    print("Blenda layers: deformers:", ex)
                break
    finally:
        _busy[0] = False
        if V is not None:
            V._quiet[0] = False
    if V is not None:
        try:
            V.refresh()                                # what the layers changed is not an edit to record
        except Exception:
            pass
    redraw()
    return True


@bpy.app.handlers.persistent
def _on_update(scene, depsgraph=None):
    try:
        apply(scene)
    except (ReferenceError, AttributeError, RuntimeError) as ex:
        print("Blenda layers:", ex)


@bpy.app.handlers.persistent
def _on_load(*_a):
    _sig.clear()
    for scene in bpy.data.scenes:
        try:
            apply(scene, force=True)
        except (ReferenceError, AttributeError, RuntimeError):
            pass


# --- variations: a layer's switches and colour are settings of the scene -----------------------------------------

def scene_paths(scene):
    out = []
    for l in items(scene):
        pre = 'b4d_layers["%s"].' % bpy.utils.escape_identifier(l.name)
        out.extend(pre + k for k in ("color",) + KEYS)
    return out


def switch_paths(scene, layers_):
    pre = ['b4d_layers["%s"].' % bpy.utils.escape_identifier(l.name) for l in layers_]
    return [(scene, p + k) for p in pre for k in ("color",) + KEYS]


def _move_variation_keys(scene, old, new_name):
    """A renamed layer keeps its changes in every variation (they are kept by the layer's name)."""
    try:
        from . import variations as V
    except ImportError:
        return
    a = '\tb4d_layers["%s"].' % bpy.utils.escape_identifier(old)
    b = '\tb4d_layers["%s"].' % bpy.utils.escape_identifier(new_name)

    def moved(d):
        return {k.replace(a, b): v for k, v in d.items()}
    for v in V.items(scene) if hasattr(scene, "b4d_variations") else ():
        d = V.changes(v)
        if any(a in k for k in d):
            V._put(v, moved(d))
    bd = V.base(scene)
    if any(a in k for k in bd):
        V._put_base(scene, moved(bd))


# --- small things ----------------------------------------------------------------------------------------------------

def redraw():
    wm = bpy.context.window_manager
    for w in (wm.windows if wm else ()):
        for a in w.screen.areas:
            if a.type in ("PROPERTIES", "VIEW_3D"):
                a.tag_redraw()


_chips = {}                  # colour -> icon_value of a small square of it, for menus


def chip_icon(color):
    """icon_value of a small square in a colour (the layer chips in menus)."""
    from bpy.utils import previews
    key = tuple(round(c, 3) for c in color[:3])
    if "pcoll" not in _chips:
        _chips["pcoll"] = previews.new()
    pc = _chips["pcoll"]
    name = "%.3f_%.3f_%.3f" % key
    p = pc.get(name)
    if p is None:
        p = pc.new(name)
        n = 32
        p.icon_size = (n, n)
        px = []
        for y in range(n):
            for x in range(n):
                edge = 3 <= x < n - 3 and 6 <= y < n - 6
                px.extend((*key, 1.0) if edge else (0.0, 0.0, 0.0, 0.0))
        p.icon_pixels_float = px
    return p.icon_id


classes = (BLENDA4D_PG_layer,)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.b4d_layers = bpy.props.CollectionProperty(type=BLENDA4D_PG_layer)
    bpy.types.Scene.b4d_layer_show = bpy.props.StringProperty(
        name="Switches Shown", description="Which switch columns the Layer Manager shows", default="SVRMLAGDEX")
    tip = "The layer the {} is on: its colour shows in the managers, and the layer's switches apply to it"
    bpy.types.Object.b4d_layer = bpy.props.IntProperty(name="Layer", description=tip.format("object"), default=0,
                                                       options=set())
    bpy.types.Material.b4d_layer = bpy.props.IntProperty(name="Layer", description=tip.format("material"), default=0,
                                                         options=set())
    bpy.types.Object.b4d_use_color = bpy.props.EnumProperty(
        name="Use Color", items=USE_COLOR_ITEMS, default="ALWAYS", update=_use_color_changed, options=set(),
        description="Which colour the object is drawn in, in the viewport and in its wireframe")
    for lst, fn in ((bpy.app.handlers.depsgraph_update_post, _on_update), (bpy.app.handlers.load_post, _on_load)):
        if fn not in lst:
            lst.append(fn)
    try:
        from . import variations as V
        if scene_paths not in V.SCENE_PATHS:
            V.SCENE_PATHS.append(scene_paths)
        V.VALUE_TEXT["b4d_layer"] = _layer_text
    except (ImportError, AttributeError):
        pass
    from . import layers_ui
    layers_ui.register()
    bpy.app.timers.register(lambda: (_on_load(), None)[1], first_interval=0.1)


def _layer_text(uid):
    lay = find(bpy.context.scene, int(uid)) if uid else None
    return lay.name if lay is not None else "None"


def unregister():
    from . import layers_ui
    layers_ui.unregister()
    try:
        from . import variations as V
        if scene_paths in V.SCENE_PATHS:
            V.SCENE_PATHS.remove(scene_paths)
        V.VALUE_TEXT.pop("b4d_layer", None)
    except (ImportError, AttributeError):
        pass
    for lst, fn in ((bpy.app.handlers.depsgraph_update_post, _on_update), (bpy.app.handlers.load_post, _on_load)):
        if fn in lst:
            lst.remove(fn)
    pc = _chips.pop("pcoll", None)
    if pc is not None:
        bpy.utils.previews.remove(pc)
    _sig.clear()
    for t, n in ((bpy.types.Scene, "b4d_layers"), (bpy.types.Scene, "b4d_layer_show"), (bpy.types.Object, "b4d_layer"),
                 (bpy.types.Material, "b4d_layer"), (bpy.types.Object, "b4d_use_color")):
        if hasattr(t, n):
            delattr(t, n)
    # the layers stay on the scene and the items (as with every Blenda setting): files keep them with the add-on off
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
