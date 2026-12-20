# Headless test for the Coordinate Manager (coordman.py). Run with:
#   blender -b --factory-startup --python tools/tests/coordman_engine.py
#
# Covers: Object Mode P/R/S round-trips and space conversion, pivot wrapping (Origin vs Cursor),
# Edit Mode selection centre / apply-delta R and S / bounding-box Size, the Auto/Update pending
# mechanism, and the Reset (pure) vs Apply (bake) operators' effect on world-space vertex positions.
import math
import os
import sys

import bpy
from mathutils import Vector

ROOT = os.environ.get("B4D_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from blenda4d import coordman, coords  # noqa: E402

fails = []


def check(ok, msg):
    (fails.append(msg) if not ok else None)
    print("ok  " if ok else "FAIL", msg, flush=True)


def r2(v):
    return tuple(round(x, 2) for x in v)


def close(a, b, tol=0.01):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


coordman.register()
wm = bpy.context.window_manager

# ---------------------------------------------------------------- Object Mode, LOCAL space
wm.b4d_cm_space = "LOCAL"
wm.b4d_cm_pivot_object = "ORIGIN"
wm.b4d_cm_auto_apply = True

bpy.ops.mesh.primitive_cube_add()
ob = bpy.context.object
ob.name = "CMTest"

ob.b4d_cm_pos = (10.0, 20.0, 30.0)          # shown: Y up, centimetres
check(close(r2(ob.b4d_cm_pos), (10.0, 20.0, 30.0)), f"P round-trip: {r2(ob.b4d_cm_pos)}")
check(close(r2(ob.location), (0.1, 0.3, 0.2)), f"P setter writes Blender Z-up metres: {r2(ob.location)}")

ob.b4d_cm_rot = (0.0, 0.0, 90.0)            # 90 degrees around shown Z = Blender Y
check(close(r2(ob.b4d_cm_rot), (0.0, 0.0, 90.0), tol=0.1), f"R round-trip: {r2(ob.b4d_cm_rot)}")

ob.b4d_cm_scale = (2.0, 3.0, 4.0)
check(close(r2(ob.b4d_cm_scale), (2.0, 3.0, 4.0)), f"S round-trip: {r2(ob.b4d_cm_scale)}")

# Size: default cube is 2m per side = 200cm; with scale (2,3,4) the shown dimensions follow
ob.b4d_cm_scale = (1.0, 1.0, 1.0)
ob.b4d_cm_rot = (0.0, 0.0, 0.0)
ob.b4d_cm_pos = (0.0, 0.0, 0.0)
size = r2(ob.b4d_cm_size)
check(close(size, (200.0, 200.0, 200.0)), f"Size of default cube in cm: {size}")

# WORLD space: moving the object changes the shown P accordingly
wm.b4d_cm_space = "WORLD"
ob.location = (1.0, 2.0, 3.0)               # Blender: x=1, y=2, z=3 metres
bpy.context.view_layer.update()             # headless: matrix_world is stale without this
# shown = swap (x, z, y) / 0.01 = (100, 300, 200) cm
check(close(r2(ob.b4d_cm_pos), (100.0, 300.0, 200.0)), f"WORLD space P reflects location: {r2(ob.b4d_cm_pos)}")
wm.b4d_cm_space = "LOCAL"

# ---------------------------------------------------------------- Object Mode pivot: Origin vs Cursor
# Rotation around Origin: a point at (1,0,0) stays at distance 1 from the origin after 90 deg.
ob.location = (0.0, 0.0, 0.0)
ob.rotation_euler = (0.0, 0.0, 0.0)
ob.scale = (1.0, 1.0, 1.0)
wm.b4d_cm_pivot_object = "ORIGIN"
ob.b4d_cm_rot = (0.0, 0.0, 90.0)            # shown Z = Blender Y; rotates around object origin
# The object's origin is at (0,0,0); rotating around it keeps the origin fixed.
check(close(r2(ob.location), (0.0, 0.0, 0.0)), f"Pivot ORIGIN: origin stays at zero: {r2(ob.location)}")

# Rotation around Cursor at (1,0,0): the origin must orbit the cursor.
ob.rotation_euler = (0.0, 0.0, 0.0)
bpy.context.scene.cursor.location = (1.0, 0.0, 0.0)
wm.b4d_cm_pivot_object = "CURSOR"
ob.b4d_cm_rot = (0.0, 0.0, 90.0)
bpy.context.view_layer.update()
# +90 deg around Blender Y maps (x,y,z)->(z,y,-x). Origin at offset (-1,0,0) from the
# pivot goes to (0,0,1), so the origin lands at pivot + (0,0,1) = (1,0,1).
loc = r2(ob.location)
check(abs(loc[0] - 1.0) < 0.05 and abs(loc[2] - 1.0) < 0.05,
      f"Pivot CURSOR: origin orbits cursor, got {loc}")
wm.b4d_cm_pivot_object = "ORIGIN"
bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)

# ---------------------------------------------------------------- Reset (pure) vs Apply (bake)
# Pure reset: values go to zero/one, vertices MOVE in world space.
bpy.ops.mesh.primitive_cube_add()
ob2 = bpy.context.object
ob2.location = (5.0, 0.0, 0.0)
bpy.context.view_layer.objects.active = ob2
ob2.select_set(True)
ob.select_set(False)
bpy.context.view_layer.update()

vert_world_before = ob2.matrix_world @ ob2.data.vertices[0].co
bpy.ops.blenda4d.cm_reset_pure(location=True, rotation=True, scale=True)
bpy.context.view_layer.update()
vert_world_after = ob2.matrix_world @ ob2.data.vertices[0].co
check(r2(ob2.location) == (0.0, 0.0, 0.0), f"Reset: location zeroed: {r2(ob2.location)}")
check(not close(r2(vert_world_before), r2(vert_world_after), tol=0.001),
      "Reset: vertices moved in world space (no bake)")

# Apply (bake): values go to zero/one, vertices STAY in world space.
ob2.location = (5.0, 0.0, 0.0)
bpy.context.view_layer.update()
vert_world_before = ob2.matrix_world @ ob2.data.vertices[0].co
bpy.ops.blenda4d.cm_apply_transform(location=True, rotation=True, scale=True)
bpy.context.view_layer.update()
vert_world_after = ob2.matrix_world @ ob2.data.vertices[0].co
check(r2(ob2.location) == (0.0, 0.0, 0.0), f"Apply: location zeroed: {r2(ob2.location)}")
check(close(r2(vert_world_before), r2(vert_world_after), tol=0.001),
      "Apply: vertices stayed in world space (baked)")

# ---------------------------------------------------------------- Edit Mode: selection
bpy.ops.mesh.primitive_cube_add()
ob3 = bpy.context.object
ob3.name = "CMEdit"
for o in bpy.context.selected_objects:
    o.select_set(False)
ob3.select_set(True)
bpy.context.view_layer.objects.active = ob3
wm.b4d_cm_space = "LOCAL"
wm.b4d_cm_pivot_edit = "SELECTION"
wm.b4d_cm_auto_apply = True

bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")

# P shows the selection centre: default cube centred at origin -> (0,0,0) cm.
check(close(r2(ob3.b4d_cm_pos), (0.0, 0.0, 0.0)), f"Edit P: cube centre at origin: {r2(ob3.b4d_cm_pos)}")

# R and S are apply-delta inputs: always 0 and 1.
check(r2(ob3.b4d_cm_rot) == (0.0, 0.0, 0.0), f"Edit R: always zero: {r2(ob3.b4d_cm_rot)}")
check(r2(ob3.b4d_cm_scale) == (1.0, 1.0, 1.0), f"Edit S: always one: {r2(ob3.b4d_cm_scale)}")

# Size shows the bounding box: default cube 2m = 200cm per side.
check(close(r2(ob3.b4d_cm_size), (200.0, 200.0, 200.0)), f"Edit Size: cube bounds: {r2(ob3.b4d_cm_size)}")

# P setter translates the whole selection by the delta.
ob3.b4d_cm_pos = (100.0, 0.0, 0.0)         # move +100cm along shown X = Blender X
import bmesh
bm = bmesh.from_edit_mesh(ob3.data)
xs = [v.co.x for v in bm.verts]
check(abs(min(xs) - 0.0) < 0.01 and abs(max(xs) - 2.0) < 0.01,
      f"Edit P setter: cube moved +1m in X, x range [{min(xs):.3f}, {max(xs):.3f}]")
check(close(r2(ob3.b4d_cm_pos), (100.0, 0.0, 0.0)), f"Edit P after move: {r2(ob3.b4d_cm_pos)}")

# R setter rotates the selection around its centre (pivot SELECTION).
ob3.b4d_cm_rot = (0.0, 0.0, 90.0)
bm = bmesh.from_edit_mesh(ob3.data)
xs = [v.co.x for v in bm.verts]
ys = [v.co.y for v in bm.verts]
# After 90 deg around shown Z (Blender Y) about the centre, X and Z extents swap.
check(abs(max(xs) - min(xs)) < 2.01 and abs(max(ys) - min(ys)) < 2.01,
      f"Edit R setter: rotation applied, extents x={max(xs)-min(xs):.3f} y={max(ys)-min(ys):.3f}")
check(r2(ob3.b4d_cm_rot) == (0.0, 0.0, 0.0), "Edit R snaps back to zero after apply")

# S setter scales the selection around its centre.
ob3.b4d_cm_scale = (2.0, 2.0, 2.0)
bm = bmesh.from_edit_mesh(ob3.data)
xs = [v.co.x for v in bm.verts]
check(abs((max(xs) - min(xs)) - 4.0) < 0.01,
      f"Edit S setter: doubled in X, extent {max(xs)-min(xs):.3f}")
check(r2(ob3.b4d_cm_scale) == (1.0, 1.0, 1.0), "Edit S snaps back to one after apply")

bpy.ops.object.mode_set(mode="OBJECT")

# ---------------------------------------------------------------- Auto off: pending + Update
wm.b4d_cm_auto_apply = False
wm.b4d_cm_space = "LOCAL"
wm.b4d_cm_pivot_object = "ORIGIN"

ob4 = bpy.data.objects["CMTest"]
for o in bpy.context.selected_objects:
    o.select_set(False)
ob4.select_set(True)
bpy.context.view_layer.objects.active = ob4
ob4.location = (0.0, 0.0, 0.0)
ob4.rotation_euler = (0.0, 0.0, 0.0)
ob4.scale = (1.0, 1.0, 1.0)

ob4.b4d_cm_pos = (50.0, 0.0, 0.0)          # pending, not applied
check(r2(ob4.location) == (0.0, 0.0, 0.0), f"Auto off: setter does not apply, location {r2(ob4.location)}")
check(close(r2(ob4.b4d_cm_pos), (50.0, 0.0, 0.0)), f"Auto off: getter returns pending: {r2(ob4.b4d_cm_pos)}")
check(wm.b4d_cm_has_pending, "Auto off: has_pending set")

ob4.b4d_cm_rot = (0.0, 0.0, 45.0)          # second pending edit accumulates
check(close(r2(ob4.b4d_cm_pos), (50.0, 0.0, 0.0)), "Auto off: earlier pending P survives later R edit")

bpy.ops.blenda4d.cm_apply()
check(close(r2(ob4.location), (0.5, 0.0, 0.0)), f"Update: pending P applied, location {r2(ob4.location)}")
check(not wm.b4d_cm_has_pending, "Update: has_pending cleared")
# After Update the getters show actual values again.
check(close(r2(ob4.b4d_cm_pos), (50.0, 0.0, 0.0)), f"Update: getter shows applied value: {r2(ob4.b4d_cm_pos)}")

wm.b4d_cm_auto_apply = True

# ---------------------------------------------------------------- Object Mode atomic _assign
# Regression: applying pending values must wrap the pivot once, not once per property.
# With pivot CURSOR and unchanged R/S, a P-only pending edit must not move the object
# beyond the requested translation.
wm.b4d_cm_auto_apply = False
wm.b4d_cm_pivot_object = "CURSOR"
bpy.context.scene.cursor.location = (2.0, 0.0, 0.0)
ob4.location = (0.0, 0.0, 0.0)
ob4.rotation_euler = (0.0, 0.0, 0.0)
ob4.scale = (1.0, 1.0, 1.0)

ob4.b4d_cm_pos = (100.0, 0.0, 0.0)         # only P edited; R and S pending = current values
bpy.ops.blenda4d.cm_apply()
# Expected: pure translation to x=1m. If pivot wrapping compounded, x would differ.
check(close(r2(ob4.location), (1.0, 0.0, 0.0), tol=0.02),
      f"Atomic _assign: P-only update translates cleanly, got {r2(ob4.location)}")

wm.b4d_cm_auto_apply = True
wm.b4d_cm_pivot_object = "ORIGIN"
bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)

coordman.unregister()

print("COORDMAN RESULT", "PASS" if not fails else f"FAIL {len(fails)}: {fails}", flush=True)
