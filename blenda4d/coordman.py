# SPDX-License-Identifier: GPL-3.0-or-later
"""The Coordinate Manager (issue #29): a permanent strip at the foot of the managers column, under the Attribute
Manager, with the active object's position, rotation and scale. Three dropdowns without titles sit over the three
columns: the space (World, Parent, Local), a Scale/Dimensions switch, and the rotation order (the same entries as
the Attribute Manager's Coord. tab). A last row holds the commands, currently Reset Transform. The values are
Blenda's own (Y up, centimetres, degrees), converted through coords.py; the space and the switch live on the window
manager, like the Attribute Manager's page choice. The strip's place in the layout is build.py's (coords_steps)."""
import math

import bpy
from mathutils import Euler, Matrix

from . import coords, roles

SPACES = (("WORLD", "World", "In the scene's axes"),
          ("PARENT", "Parent", "Relative to the parent object"),
          ("LOCAL", "Local", "The object's own transform (Location, Rotation and Scale in Blender's sidebar)"))
SIZE_MODES = (("SCALE", "Scale", "How much the object is stretched along each axis"),
              ("SIZE", "Dimensions", "The object's size along each axis (meshes)"))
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


def _parts(ob):
    """(location, rotation quaternion, scale) of the object in the chosen space."""
    m = {"WORLD": ob.matrix_world, "PARENT": ob.matrix_local, "LOCAL": ob.matrix_basis}[_space()]
    return m.decompose()


def _euler_mode(ob):
    return ob.rotation_mode if ob.rotation_mode in _EULER else "XYZ"


def _assign(ob, loc=None, rot=None, scale=None):
    """Write the given parts back in the chosen space, keeping the others as they are."""
    l0, r0, s0 = _parts(ob)
    m = Matrix.LocRotScale(loc if loc is not None else l0,
                           rot if rot is not None else r0,
                           scale if scale is not None else s0)
    space = _space()
    if space == "WORLD":
        ob.matrix_world = m
    elif space == "PARENT":
        ob.matrix_basis = ob.matrix_parent_inverse.inverted() @ m
    else:
        ob.matrix_basis = m


def _get_pos(self):
    loc, _rot, _scale = _parts(self)
    return coords.to_shown(loc)


def _set_pos(self, value):
    _assign(self, loc=coords.from_shown(value))


def _get_rot(self):
    _loc, rot, _scale = _parts(self)
    return tuple(math.degrees(c) for c in coords.swap(rot.to_euler(_euler_mode(self))))


def _set_rot(self, value):
    e = Euler((math.radians(value[0]), math.radians(value[2]), math.radians(value[1])), _euler_mode(self))
    _assign(self, rot=e.to_quaternion())


def _get_scale(self):
    _loc, _rot, scale = _parts(self)
    return coords.swap(scale)


def _set_scale(self, value):
    _assign(self, scale=coords.swap(value))


def _get_size(self):
    return coords.to_shown(self.dimensions)


def _set_size(self, value):
    if self.type == "MESH":
        self.dimensions = coords.from_shown(value)


class BLENDA4D_OT_cm_reset(bpy.types.Operator):
    bl_idname = "blenda4d.cm_reset"
    bl_label = "Reset Transform"
    bl_description = ("Set position and rotation to zero and scale to one for every selected object, keeping its "
                      "vertices where they are in world space (Apply All Transforms in Blender)")
    bl_options = {"REGISTER", "UNDO"}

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
                bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            except RuntimeError as ex:
                self.report({"WARNING"}, str(ex))
                return {"CANCELLED"}
        return {"FINISHED"}


class BLENDA4D_PT_coords(roles.RolePanel, bpy.types.Panel):
    bl_label = "Coordinates"
    role = "COORDS"

    def draw(self, context):
        from . import managers
        layout = self.layout
        ob = context.view_layer.objects.active if context.view_layer is not None else None
        wm = _wm()
        col = layout.column(align=True)
        col.label(text="Coordinates")
        row = col.row(align=True)                  # three dropdowns, no titles, over the three columns below
        if wm is not None:
            row.prop(wm, "b4d_cm_space", text="")
            row.prop(wm, "b4d_cm_size_mode", text="")
        if ob is not None:
            row.prop(ob, "rotation_mode", text="")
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
        col.row(align=True).operator("blenda4d.cm_reset", text="Reset Transform")


classes = (BLENDA4D_OT_cm_reset, BLENDA4D_PT_coords)
_PROPS = ("b4d_cm_pos", "b4d_cm_rot", "b4d_cm_scale", "b4d_cm_size")


def register():
    for c in classes:
        bpy.utils.register_class(c)
    W = bpy.types.WindowManager
    W.b4d_cm_space = bpy.props.EnumProperty(name="Space", items=SPACES, default="PARENT",
                                            description="The space the strip's numbers are in")
    W.b4d_cm_size_mode = bpy.props.EnumProperty(name="Scale or Dimensions", items=SIZE_MODES, default="SCALE",
                                                description="Whether the middle column edits the scale or the size")
    O = bpy.types.Object
    O.b4d_cm_pos = bpy.props.FloatVectorProperty(name="Position", size=3, subtype="XYZ", precision=2,
                                                 get=_get_pos, set=_set_pos,
                                                 description="Where the object is in the chosen space (Y up, centimetres)")
    O.b4d_cm_rot = bpy.props.FloatVectorProperty(name="Rotation", size=3, subtype="XYZ", precision=2,
                                                 get=_get_rot, set=_set_rot,
                                                 description="How the object is turned in the chosen space, in degrees")
    O.b4d_cm_scale = bpy.props.FloatVectorProperty(name="Scale", size=3, subtype="XYZ", precision=3,
                                                   get=_get_scale, set=_set_scale,
                                                   description="How much the object is stretched along each axis")
    O.b4d_cm_size = bpy.props.FloatVectorProperty(name="Size", size=3, subtype="XYZ", precision=2,
                                                  get=_get_size, set=_set_size,
                                                  description="The object's size along each axis (meshes)")


def unregister():
    for n in _PROPS:
        if hasattr(bpy.types.Object, n):
            delattr(bpy.types.Object, n)
    W = bpy.types.WindowManager
    for n in ("b4d_cm_space", "b4d_cm_size_mode"):
        if hasattr(W, n):
            delattr(W, n)
    for c in reversed(classes):
        try:
            bpy.utils.unregister_class(c)
        except RuntimeError:
            pass
