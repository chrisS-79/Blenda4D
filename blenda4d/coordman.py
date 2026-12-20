# SPDX-License-Identifier: GPL-3.0-or-later
"""The Coordinate Manager (issue #29): a permanent strip at the foot of the managers column, under the Attribute
Manager, with the active object's position, rotation and scale. Three dropdowns without titles sit over the three
columns: the space (World, Parent, Local), a Scale/Dimensions switch, and the rotation order (the same entries as
the Attribute Manager's Coord. tab). Below the value grid sit the pivot dropdown (Selection, 3D Cursor, Object
Origin) aligned under the scale and rotation columns, a centred Auto toggle with an Update button, and a
command row with Reset (pure reset, vertices move), Apply (bake into mesh, vertices stay) and Set Origin menus.
In Edit Mode the values follow the
current selection (vertices, edges or faces): P shows its centre, R and S are apply-delta inputs, and Size shows
its bounding box. With Auto off, edits are stored as pending values shown in the fields until Update pushes
them all at once. The values are Blenda's own (Y up, centimetres, degrees), converted through coords.py; the space,
the switch, the pivot and the pending values live on the window manager. The strip's place in the layout is
build.py's (coords_steps)."""
import math

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector

from . import coords, roles

SPACES = (("WORLD", "World", "In the scene's axes"),
          ("PARENT", "Parent", "Relative to the parent object"),
          ("LOCAL", "Local", "The object's own transform (Location, Rotation and Scale in Blender's sidebar)"))
SIZE_MODES = (("SCALE", "Scale", "How much the object is stretched along each axis"),
              ("SIZE", "Dimensions", "The object's size along each axis (meshes)"))
PIVOTS = (("SELECTION", "Selection", "The centre of the current selection"),
          ("CURSOR", "3D Cursor", "The 3D cursor's position"),
          ("ORIGIN", "Object Origin", "The object's own origin"))
_EULER = {"XYZ", "XZY", "YXZ", "YZX", "ZXY", "ZYX"}


def _wm():
    """The window manager, where the strip's choices live (None in odd contexts: Parent space, Scale)."""
    return getattr(bpy.context, "window_manager", None)


def _space():
    wm = _wm()
    return getattr(wm, "b4d_cm_space", "PARENT") if wm is not None else "PARENT"


def _size_mode():
    wm = _wm()
    return getattr(wm, "b4d_cm_size_mode", "SCALE") if wm is not None else "SCALE"


def _pivot():
    """The pivot setting for the current mode (Object and Edit Mode remember their own)."""
    wm = _wm()
    if wm is None:
        return "SELECTION"
    if bpy.context.mode == "EDIT_MESH":
        return getattr(wm, "b4d_cm_pivot_edit", "SELECTION")
    return getattr(wm, "b4d_cm_pivot_object", "ORIGIN")


def _parts(ob):
    """(location, rotation quaternion, scale) of the object in the chosen space."""
    m = {"WORLD": ob.matrix_world, "PARENT": ob.matrix_local, "LOCAL": ob.matrix_basis}[_space()]
    return m.decompose()


def _euler_mode(ob):
    return ob.rotation_mode if ob.rotation_mode in _EULER else "XYZ"


def _enum_label(items, current):
    """The display name of the current enum value, for a menu button's label."""
    for item in items:
        if item[0] == current:
            return item[1]
    return items[0][1]


ROTATION_MODES = (("XYZ", "XYZ"), ("XZY", "XZY"), ("YXZ", "YXZ"), ("YZX", "YZX"),
                  ("ZXY", "ZXY"), ("ZYX", "ZYX"), ("QUATERNION", "Quaternion"),
                  ("AXIS_ANGLE", "Axis Angle"))


def _assign(ob, loc=None, rot=None, scale=None):
    """Write the given parts back in the chosen space, keeping the others as they are.

    In Object Mode with a pivot other than Object Origin, the rotation and scale are applied around that pivot:
    the matrix is translated so the pivot sits at the origin, transformed, and translated back.
    """
    l0, r0, s0 = _parts(ob)
    m = Matrix.LocRotScale(loc if loc is not None else l0,
                           rot if rot is not None else r0,
                           scale if scale is not None else s0)
    space = _space()
    pivot = _pivot()
    if pivot != "ORIGIN" and (rot is not None or scale is not None):
        p = _pivot_world(ob)
        if p is not None:
            m = Matrix.Translation(p) @ m @ Matrix.Translation(-p)
    if space == "WORLD":
        ob.matrix_world = m
    elif space == "PARENT":
        ob.matrix_basis = ob.matrix_parent_inverse.inverted() @ m
    else:
        ob.matrix_basis = m


def _pivot_world(ob):
    """The pivot point in world space for Object Mode, or None for Object Origin."""
    pivot = _pivot()
    if pivot == "CURSOR":
        return bpy.context.scene.cursor.location.copy()
    if pivot == "SELECTION":
        obs = [o for o in bpy.context.view_layer.objects if o.select_get()]
        if obs:
            return sum((o.matrix_world.translation for o in obs), Vector()) / len(obs)
    return None


# --- Edit Mode: the selection as a set of vertices ----------------------------------------------------------------

def _edit_verts(ob):
    """(verts, bmesh) of the current selection in Edit Mode, or (None, None).

    Vertices come from whichever element mode is active: selected vertices directly, or the vertices of selected
    edges or faces. All coordinates are in the object's local space.
    """
    if ob.mode != "EDIT" or ob.type != "MESH":
        return None, None
    bm = bmesh.from_edit_mesh(ob.data)
    verts = set()
    for v in bm.verts:
        if v.select:
            verts.add(v)
    for e in bm.edges:
        if e.select:
            verts.update(e.verts)
    for f in bm.faces:
        if f.select:
            verts.update(f.verts)
    return (list(verts), bm) if verts else (None, None)


def _to_space(ob, co):
    """An object-local point to the chosen space."""
    co = Vector(co)
    space = _space()
    if space == "WORLD":
        return ob.matrix_world @ co
    if space == "PARENT":
        return ob.matrix_local @ co
    return co


def _from_space(ob, co):
    """A point in the chosen space back to object-local."""
    co = Vector(co)
    space = _space()
    if space == "WORLD":
        return ob.matrix_world.inverted() @ co
    if space == "PARENT":
        return ob.matrix_local.inverted() @ co
    return co


def _selection_center(ob, verts):
    """The selection's centre in the chosen space (object-local average, then converted)."""
    local = sum((v.co for v in verts), Vector()) / len(verts)
    return _to_space(ob, local)


def _pivot_local(ob, verts):
    """The pivot point in object-local space, from the pivot setting."""
    pivot = _pivot()
    if pivot == "CURSOR":
        return _from_space(ob, bpy.context.scene.cursor.location)
    if pivot == "ORIGIN":
        return Vector((0.0, 0.0, 0.0))
    if verts:
        return sum((v.co for v in verts), Vector()) / len(verts)
    return Vector((0.0, 0.0, 0.0))


# --- the property getters and setters ------------------------------------------------------------------------------
#
# Each property has three functions:
#   _get_*()     — what the field shows: the pending value in manual mode once any
#                  edit has been made, otherwise the actual current value
#   _set_*()     — the property setter: stores a pending value in manual mode,
#                  applies immediately in auto mode
#   _apply_*()   — pushes a value to the object or selection, used by auto mode
#                  and by the Apply button
#
# Pending values live on the window manager and capture all four properties at the
# moment of the first edit, so the Apply button can push them as one step. Applying
# an unchanged value is a no-op (P translates by zero, R rotates by zero, S scales
# by one, Size matches the current dimensions), so capturing all four is safe.

def _auto_apply():
    wm = _wm()
    return getattr(wm, "b4d_cm_auto_apply", True) if wm is not None else True


def _has_pending():
    wm = _wm()
    return getattr(wm, "b4d_cm_has_pending", False) if wm is not None else False


def _store_pending(ob, prop, value):
    """Capture all four properties as pending, with the edited one set to value."""
    wm = _wm()
    if wm is None:
        return
    wm.b4d_cm_pending_pos = tuple(value) if prop == "pos" else _get_pos(ob)
    wm.b4d_cm_pending_rot = tuple(value) if prop == "rot" else _get_rot(ob)
    wm.b4d_cm_pending_scale = tuple(value) if prop == "scale" else _get_scale(ob)
    wm.b4d_cm_pending_size = tuple(value) if prop == "size" else _get_size(ob)
    wm.b4d_cm_has_pending = True


def _get_pos(self):
    if not _auto_apply() and _has_pending():
        return tuple(_wm().b4d_cm_pending_pos)
    verts, _bm = _edit_verts(self)
    if verts:
        return coords.to_shown(_selection_center(self, verts))
    loc, _rot, _scale = _parts(self)
    return coords.to_shown(loc)


def _apply_pos(ob, value):
    verts, bm = _edit_verts(ob)
    if verts:
        target = _from_space(ob, coords.from_shown(value))
        current = sum((v.co for v in verts), Vector()) / len(verts)
        delta = target - current
        for v in verts:
            v.co += delta
        bmesh.update_edit_mesh(ob.data, destructive=False)
        return
    _assign(ob, loc=coords.from_shown(value))


def _set_pos(self, value):
    if not _auto_apply():
        _store_pending(self, "pos", value)
        return
    _apply_pos(self, value)


def _get_rot(self):
    if not _auto_apply() and _has_pending():
        return tuple(_wm().b4d_cm_pending_rot)
    verts, _bm = _edit_verts(self)
    if verts:
        return (0.0, 0.0, 0.0)          # a selection has no intrinsic rotation: R is an apply-delta input
    _loc, rot, _scale = _parts(self)
    return tuple(math.degrees(c) for c in coords.swap(rot.to_euler(_euler_mode(self))))


def _apply_rot(ob, value):
    verts, bm = _edit_verts(ob)
    if verts:
        if not any(value):
            return
        pivot = _pivot_local(ob, verts)
        e = Euler((math.radians(value[0]), math.radians(value[2]), math.radians(value[1])), _euler_mode(ob))
        rot = e.to_matrix().to_4x4()
        m = Matrix.Translation(pivot) @ rot @ Matrix.Translation(-pivot)
        for v in verts:
            v.co = m @ v.co
        bmesh.update_edit_mesh(ob.data, destructive=False)
        return
    e = Euler((math.radians(value[0]), math.radians(value[2]), math.radians(value[1])), _euler_mode(ob))
    _assign(ob, rot=e.to_quaternion())


def _set_rot(self, value):
    if not _auto_apply():
        _store_pending(self, "rot", value)
        return
    _apply_rot(self, value)


def _get_scale(self):
    if not _auto_apply() and _has_pending():
        return tuple(_wm().b4d_cm_pending_scale)
    verts, _bm = _edit_verts(self)
    if verts:
        return (1.0, 1.0, 1.0)          # a selection has no intrinsic scale: S is an apply-delta input
    _loc, _rot, scale = _parts(self)
    return coords.swap(scale)


def _apply_scale(ob, value):
    verts, bm = _edit_verts(ob)
    if verts:
        s = coords.swap(value)
        if s == (1.0, 1.0, 1.0):
            return
        pivot = _pivot_local(ob, verts)
        m = (Matrix.Translation(pivot) @ Matrix.Diagonal((*s, 1.0)) @ Matrix.Translation(-pivot))
        for v in verts:
            v.co = m @ v.co
        bmesh.update_edit_mesh(ob.data, destructive=False)
        return
    _assign(ob, scale=coords.swap(value))


def _set_scale(self, value):
    if not _auto_apply():
        _store_pending(self, "scale", value)
        return
    _apply_scale(self, value)


def _get_size(self):
    if not _auto_apply() and _has_pending():
        return tuple(_wm().b4d_cm_pending_size)
    verts, _bm = _edit_verts(self)
    if verts:
        # Transform every vertex to the chosen space and compute the axis-aligned
        # bounding box there. Transforming only the local min/max corners gives wrong
        # results for rotated objects (the local min corner may not be the min in the
        # chosen space).
        points = [_to_space(self, v.co) for v in verts]
        lo = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
        hi = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
        return coords.to_shown(hi - lo)
    return coords.to_shown(self.dimensions)


def _apply_size(ob, value):
    verts, bm = _edit_verts(ob)
    if verts:
        # Compute the axis-aligned bounding box in the chosen space (same as the getter)
        points = [_to_space(ob, v.co) for v in verts]
        lo = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
        hi = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
        current = hi - lo
        target = coords.from_shown(value)
        factors = tuple(t / c if abs(c) > 1e-9 else 1.0 for t, c in zip(target, current))
        # Scale around the chosen pivot (same point R and S use), not the AABB centre:
        # with pivot "Selection" the centroid must not move, and P shows the centroid.
        pivot = _to_space(ob, _pivot_local(ob, verts))
        S = Matrix.Translation(pivot) @ Matrix.Diagonal((*factors, 1.0)) @ Matrix.Translation(-pivot)
        space = _space()
        M = {"WORLD": ob.matrix_world, "PARENT": ob.matrix_local}.get(space, Matrix.Identity(4))
        local_m = M.inverted() @ S @ M
        for v in verts:
            v.co = local_m @ v.co
        bmesh.update_edit_mesh(ob.data, destructive=False)
        return
    if ob.type == "MESH":
        ob.dimensions = coords.from_shown(value)


def _set_size(self, value):
    if not _auto_apply():
        _store_pending(self, "size", value)
        return
    _apply_size(self, value)


class BLENDA4D_OT_cm_apply(bpy.types.Operator):
    bl_idname = "blenda4d.cm_apply"
    bl_label = "Update"
    bl_description = "Apply all pending coordinate changes to the object or selection"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        wm = context.window_manager
        return (not getattr(wm, "b4d_cm_auto_apply", True)
                and getattr(wm, "b4d_cm_has_pending", False)
                and context.view_layer is not None
                and context.view_layer.objects.active is not None)

    def execute(self, context):
        wm = context.window_manager
        ob = context.view_layer.objects.active
        verts, _bm = _edit_verts(ob)
        if verts:
            # Edit Mode: each transformation operates on the bmesh vertices directly.
            _apply_size(ob, tuple(wm.b4d_cm_pending_size))
            _apply_scale(ob, tuple(wm.b4d_cm_pending_scale))
            _apply_rot(ob, tuple(wm.b4d_cm_pending_rot))
            _apply_pos(ob, tuple(wm.b4d_cm_pending_pos))
        else:
            # Object Mode: one atomic _assign call. Calling _assign separately for
            # scale, rot and pos would apply the pivot wrapping (T(p) @ M @ T(-p))
            # multiple times, shifting the object even when values are unchanged.
            loc = coords.from_shown(tuple(wm.b4d_cm_pending_pos))
            e = Euler((math.radians(wm.b4d_cm_pending_rot[0]),
                       math.radians(wm.b4d_cm_pending_rot[2]),
                       math.radians(wm.b4d_cm_pending_rot[1])), _euler_mode(ob))
            rot = e.to_quaternion()
            scale = coords.swap(tuple(wm.b4d_cm_pending_scale))
            _assign(ob, loc=loc, rot=rot, scale=scale)
            if _size_mode() == "SIZE" and ob.type == "MESH":
                ob.dimensions = coords.from_shown(tuple(wm.b4d_cm_pending_size))
        wm.b4d_cm_has_pending = False
        return {"FINISHED"}


class BLENDA4D_OT_cm_reset_pure(bpy.types.Operator):
    """Reset the chosen transform parts to zero/identity without baking; vertices move in world space."""
    bl_idname = "blenda4d.cm_reset_pure"
    bl_label = "Reset"
    bl_description = ("Set the chosen transform parts to zero (position, rotation) or one (scale) without baking; "
                      "the vertices move in world space")
    bl_options = {"REGISTER", "UNDO"}

    location: bpy.props.BoolProperty(default=True)
    rotation: bpy.props.BoolProperty(default=True)
    scale: bpy.props.BoolProperty(default=True)

    @classmethod
    def poll(cls, context):
        return (context.mode == "OBJECT" and context.view_layer is not None
                and any(o.select_get() for o in context.view_layer.objects))

    def execute(self, context):
        for ob in (o for o in context.view_layer.objects if o.select_get()):
            if self.location:
                ob.location = (0.0, 0.0, 0.0)
            if self.rotation:
                if ob.rotation_mode == "QUATERNION":
                    ob.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
                elif ob.rotation_mode == "AXIS_ANGLE":
                    ob.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
                else:
                    ob.rotation_euler = (0.0, 0.0, 0.0)
            if self.scale:
                ob.scale = (1.0, 1.0, 1.0)
        return {"FINISHED"}


class BLENDA4D_OT_cm_apply_transform(bpy.types.Operator):
    """Bake the chosen transform parts into the mesh and reset the transformation."""
    bl_idname = "blenda4d.cm_apply_transform"
    bl_label = "Apply Transform"
    bl_description = "Bake the chosen transform parts into the mesh and reset the transformation"
    bl_options = {"REGISTER", "UNDO"}

    location: bpy.props.BoolProperty(default=True)
    rotation: bpy.props.BoolProperty(default=True)
    scale: bpy.props.BoolProperty(default=True)

    @classmethod
    def poll(cls, context):
        return (context.mode == "OBJECT" and context.view_layer is not None
                and any(o.select_get() for o in context.view_layer.objects))

    def execute(self, context):
        obs = [o for o in context.view_layer.objects if o.select_get()]
        if not obs:
            return {"CANCELLED"}
        with bpy.context.temp_override(window=context.window, active_object=obs[0], object=obs[0],
                                       selected_objects=obs, selected_editable_objects=obs):
            try:
                bpy.ops.object.transform_apply(location=self.location, rotation=self.rotation, scale=self.scale)
            except RuntimeError as ex:
                self.report({"WARNING"}, str(ex))
                return {"CANCELLED"}
        return {"FINISHED"}


class BLENDA4D_MT_cm_reset_menu(bpy.types.Menu):
    bl_label = "Reset"

    def draw(self, context):
        layout = self.layout
        for label, kwargs in (("All", {"location": True, "rotation": True, "scale": True}),
                              ("Position", {"location": True, "rotation": False, "scale": False}),
                              ("Scale/Size", {"location": False, "rotation": False, "scale": True}),
                              ("Rotation", {"location": False, "rotation": True, "scale": False})):
            op = layout.operator("blenda4d.cm_reset_pure", text=label)
            for k, v in kwargs.items():
                setattr(op, k, v)


class BLENDA4D_MT_cm_apply_menu(bpy.types.Menu):
    bl_label = "Apply"

    def draw(self, context):
        layout = self.layout
        for label, kwargs in (("All", {"location": True, "rotation": True, "scale": True}),
                              ("Position", {"location": True, "rotation": False, "scale": False}),
                              ("Scale/Size", {"location": False, "rotation": False, "scale": True}),
                              ("Rotation", {"location": False, "rotation": True, "scale": False})):
            op = layout.operator("blenda4d.cm_apply_transform", text=label)
            for k, v in kwargs.items():
                setattr(op, k, v)


class BLENDA4D_MT_cm_origin(bpy.types.Menu):
    bl_label = "Set Origin"

    def draw(self, context):
        layout = self.layout
        for label, type_ in (("Origin to Geometry", "ORIGIN_GEOMETRY"),
                             ("Origin to 3D Cursor", "ORIGIN_CURSOR"),
                             ("Origin to Center of Mass", "ORIGIN_CENTER_OF_MASS"),
                             ("Origin to Center of Volume", "ORIGIN_CENTER_OF_VOLUME"),
                             ("Geometry to Origin", "GEOMETRY_ORIGIN")):
            op = layout.operator("object.origin_set", text=label)
            op.type = type_
            op.center = "MEDIAN"


class BLENDA4D_MT_cm_space(bpy.types.Menu):
    bl_label = "Space"
    bl_description = "The coordinate space the P, S and R values are shown and edited in"

    def draw(self, context):
        wm = context.window_manager
        for ident, _, _ in SPACES:
            self.layout.prop_enum(wm, "b4d_cm_space", ident)


class BLENDA4D_MT_cm_size_mode(bpy.types.Menu):
    bl_label = "Scale or Dimensions"
    bl_description = "Whether the middle column edits the object's scale factors or its dimensions"

    def draw(self, context):
        wm = context.window_manager
        for ident, _, _ in SIZE_MODES:
            self.layout.prop_enum(wm, "b4d_cm_size_mode", ident)


class BLENDA4D_MT_cm_rotation_mode(bpy.types.Menu):
    bl_label = "Rotation Mode"
    bl_description = "The rotation order used for the R column"

    def draw(self, context):
        ob = context.view_layer.objects.active
        if ob is None:
            return
        for ident, _ in ROTATION_MODES:
            self.layout.prop_enum(ob, "rotation_mode", ident)


class BLENDA4D_MT_cm_pivot(bpy.types.Menu):
    bl_label = "Pivot"
    bl_description = "The centre that rotation and scale are applied around"

    def draw(self, context):
        wm = context.window_manager
        ob = context.view_layer.objects.active
        edit = ob is not None and ob.mode == "EDIT"
        prop = "b4d_cm_pivot_edit" if edit else "b4d_cm_pivot_object"
        for ident, _, _ in PIVOTS:
            self.layout.prop_enum(wm, prop, ident)


class BLENDA4D_PT_coords(roles.RolePanel, bpy.types.Panel):
    bl_label = "Coordinates"
    role = "COORDS"

    def draw(self, context):
        from . import managers
        layout = self.layout
        ob = context.view_layer.objects.active if context.view_layer is not None else None
        wm = _wm()
        edit = ob is not None and ob.mode == "EDIT"
        col = layout.column(align=True)
        col.label(text="Coordinates")
        row = col.row(align=True)                  # three dropdowns, no titles, over the three columns below
        # All dropdowns are custom menus so no popup shows a title — consistent with the
        # Reset/Apply/Set Origin menus below (native enum props show titles inconsistently).
        if wm is not None:
            row.column(align=True).menu("BLENDA4D_MT_cm_space",
                                        text=_enum_label(SPACES, wm.b4d_cm_space))
            row.column(align=True).menu("BLENDA4D_MT_cm_size_mode",
                                        text=_enum_label(SIZE_MODES, wm.b4d_cm_size_mode))
        if ob is not None:
            row.column(align=True).menu("BLENDA4D_MT_cm_rotation_mode",
                                        text=_enum_label(ROTATION_MODES, ob.rotation_mode))
        if ob is None:
            col.label(text="No object selected")
            return
        dimensions = _size_mode() == "SIZE"
        mid = ("b4d_cm_size", "Size") if dimensions else ("b4d_cm_scale", "S")
        grid = col.row(align=True)
        for prop, label in (("b4d_cm_pos", "P"), mid, ("b4d_cm_rot", "R")):
            c = grid.column(align=True)
            c.enabled = not (dimensions and prop == "b4d_cm_size" and ob.type != "MESH")
            for i in range(3):
                managers._coord_cell(c, ob, prop, label, i)
        # Pivot row: grouped tightly with the value grid above, dropdown under S and R
        foot = col.row(align=True)
        foot.column(align=True)                       # empty P column
        if wm is not None:
            pivot_prop = "b4d_cm_pivot_edit" if edit else "b4d_cm_pivot_object"
            current = getattr(wm, pivot_prop, "SELECTION" if edit else "ORIGIN")
            sub = foot.column(align=True)
            sub.scale_x = 2.0                          # span the S and R columns
            sub.menu("BLENDA4D_MT_cm_pivot", text=_enum_label(PIVOTS, current))
        col.separator()                                # breathing room before the update row
        # Update row: aligned with the grid — empty P, Update in S, Auto in R
        if wm is not None:
            upd = col.row(align=True)
            upd.column(align=True).label(text="")      # empty P column (label forces width)
            upd.column(align=True).operator("blenda4d.cm_apply", text="Update")
            upd.column(align=True).prop(wm, "b4d_cm_auto_apply", text="Auto")
        col.separator()                                # breathing room before the command row
        # Command row: three equal columns aligned with the PSR grid above.
        # Reset, Apply and Set Origin are Object Mode operations; disabled in Edit Mode.
        cmd = col.row(align=True)
        cmd.enabled = not edit
        cmd.column(align=True).menu("BLENDA4D_MT_cm_reset_menu", text="Reset")
        cmd.column(align=True).menu("BLENDA4D_MT_cm_apply_menu", text="Apply")
        cmd.column(align=True).menu("BLENDA4D_MT_cm_origin", text="Set Origin")


def _redraw_coords(scene, depsgraph):
    """Tag the Coordinate Manager's area for redraw when the depsgraph updates.

    Without this the strip keeps showing stale values after the selection is moved
    with the viewport's own tools, until the mouse happens to pass over the panel.
    """
    from . import roles
    wm = bpy.context.window_manager
    if wm is None:
        return
    for window in wm.windows:
        for area in roles.areas(window.screen, "COORDS"):
            area.tag_redraw()


classes = (BLENDA4D_OT_cm_reset_pure, BLENDA4D_OT_cm_apply, BLENDA4D_OT_cm_apply_transform,
           BLENDA4D_MT_cm_reset_menu, BLENDA4D_MT_cm_apply_menu, BLENDA4D_MT_cm_origin,
           BLENDA4D_MT_cm_space, BLENDA4D_MT_cm_size_mode, BLENDA4D_MT_cm_rotation_mode,
           BLENDA4D_MT_cm_pivot, BLENDA4D_PT_coords)
_PROPS = ("b4d_cm_pos", "b4d_cm_rot", "b4d_cm_scale", "b4d_cm_size")


def register():
    for c in classes:
        bpy.utils.register_class(c)
    if _redraw_coords not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_redraw_coords)
    W = bpy.types.WindowManager
    W.b4d_cm_space = bpy.props.EnumProperty(name="Space", items=SPACES, default="PARENT",
                                            description="The space the strip's numbers are in")
    W.b4d_cm_size_mode = bpy.props.EnumProperty(name="Scale or Dimensions", items=SIZE_MODES, default="SCALE",
                                                description="Whether the middle column edits the scale or the size")
    W.b4d_cm_pivot_object = bpy.props.EnumProperty(name="Pivot", items=PIVOTS, default="ORIGIN",
                                                   description="The centre Object Mode rotation and scale turn around")
    W.b4d_cm_pivot_edit = bpy.props.EnumProperty(name="Pivot", items=PIVOTS, default="SELECTION",
                                                 description="The centre Edit Mode rotation and scale turn around")
    W.b4d_cm_auto_apply = bpy.props.BoolProperty(name="Auto", default=True,
                                                 description="Apply coordinate changes immediately as they are edited; "
                                                             "off stores them as pending until Update is pressed")
    W.b4d_cm_has_pending = bpy.props.BoolProperty(name="Has Pending", default=False,
                                                  description="Whether manual-mode edits are waiting to be applied")
    W.b4d_cm_pending_pos = bpy.props.FloatVectorProperty(name="Pending Position", size=3, default=(0.0, 0.0, 0.0))
    W.b4d_cm_pending_rot = bpy.props.FloatVectorProperty(name="Pending Rotation", size=3, default=(0.0, 0.0, 0.0))
    W.b4d_cm_pending_scale = bpy.props.FloatVectorProperty(name="Pending Scale", size=3, default=(1.0, 1.0, 1.0))
    W.b4d_cm_pending_size = bpy.props.FloatVectorProperty(name="Pending Size", size=3, default=(0.0, 0.0, 0.0))
    O = bpy.types.Object
    O.b4d_cm_pos = bpy.props.FloatVectorProperty(name="Position", size=3, subtype="XYZ", precision=2,
                                                 get=_get_pos, set=_set_pos,
                                                 description="Where the object or selection is in the chosen space (Y up, centimetres)")
    O.b4d_cm_rot = bpy.props.FloatVectorProperty(name="Rotation", size=3, subtype="XYZ", precision=2,
                                                 get=_get_rot, set=_set_rot,
                                                 description="How the object is turned in the chosen space, in degrees; in Edit Mode, "
                                                             "rotates the selection around the pivot and snaps back to zero")
    O.b4d_cm_scale = bpy.props.FloatVectorProperty(name="Scale", size=3, subtype="XYZ", precision=3,
                                                   get=_get_scale, set=_set_scale,
                                                   description="How much the object is stretched along each axis; in Edit Mode, "
                                                               "scales the selection around the pivot and snaps back to one")
    O.b4d_cm_size = bpy.props.FloatVectorProperty(name="Size", size=3, subtype="XYZ", precision=2,
                                                  get=_get_size, set=_set_size,
                                                  description="The object's or selection's size along each axis (meshes)")


def unregister():
    if _redraw_coords in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_redraw_coords)
    for n in _PROPS:
        if hasattr(bpy.types.Object, n):
            delattr(bpy.types.Object, n)
    W = bpy.types.WindowManager
    for n in ("b4d_cm_space", "b4d_cm_size_mode", "b4d_cm_pivot_object", "b4d_cm_pivot_edit",
              "b4d_cm_auto_apply", "b4d_cm_has_pending",
              "b4d_cm_pending_pos", "b4d_cm_pending_rot", "b4d_cm_pending_scale", "b4d_cm_pending_size"):
        if hasattr(W, n):
            delattr(W, n)
    for c in reversed(classes):
        try:
            bpy.utils.unregister_class(c)
        except RuntimeError:
            pass
