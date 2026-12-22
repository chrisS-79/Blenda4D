# Headless test for the picked tool's page in the Attribute Manager (toolpage.py, GH #3 / GH #117). Run with:
#   BLENDER_USER_CONFIG=<scratch> Blender -b --factory-startup --python tools/tests/toolpage_engine.py
#
# Covers: which tools get a page (every tool Blender draws rows for — Move and the selection tools included;
# Measure, which has none, does not), Blender's own tool definitions per mode, the settings flattening for the
# tools Blender draws no rows for (a macro's steps; a move step only how far it goes), the subject the Attribute
# Manager follows (set on a pick, cleared for a tool without a page, cleared once stale), and the Sculpt-mode
# guard (its brush pages stay). Headless has no active tool, so the page itself is drawn in the UI test.
import os
import sys

import bpy

ROOT = os.environ.get("B4D_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from blenda4d import managers, menus, modeltools, toolpage  # noqa: E402

FAIL = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what, flush=True)
    if not cond:
        FAIL.append(what)


menus.register()
managers.register()
modeltools.register()
toolpage.register()
wm = bpy.context.window_manager

bpy.ops.mesh.primitive_cube_add()
ob = bpy.context.object
bpy.context.view_layer.objects.active = ob

# --- every tool Blender draws rows for gets a page -------------------------------------------------------
bpy.ops.object.mode_set(mode="EDIT")
for t in ("builtin.bevel", "builtin.knife", "builtin.move", "builtin.rotate", "builtin.scale",
          "builtin.select_box", "builtin.select_circle", "builtin.select_lasso", "builtin.cursor"):
    item = toolpage._item(bpy.context, t)
    check(item is not None and item.draw_settings is not None, f"{t}: Blender draws rows for it in Edit Mode")
item = toolpage._item(bpy.context, "builtin.extrude_manifold")
check(item is not None and getattr(item, "draw_settings", None) is None,
      "Extrude Manifold: Blender draws no rows (the action's settings show instead)")
item = toolpage._item(bpy.context, "builtin.primitive_cube_add")
check(item is not None and item.draw_settings is not None, "Draw Cube has its rows in Edit Mode too")

bpy.ops.object.mode_set(mode="OBJECT")
for t in ("builtin.move", "builtin.select_box", "builtin.primitive_cube_add", "builtin.measure"):
    item = toolpage._item(bpy.context, t)
    check(item is not None, f"{t} is an Object Mode tool")
check(toolpage._item(bpy.context, "builtin.move").draw_settings is not None, "Move: rows in Object Mode too")
check(getattr(toolpage._item(bpy.context, "builtin.measure"), "draw_settings", None) is None,
      "Measure: Blender draws no rows for it")
check(not toolpage._has_page(bpy.context, "builtin.measure"), "Measure gets no page")
check(toolpage._item(bpy.context, "builtin.bevel") is None, "Bevel is not an Object Mode tool")


# --- the settings flattening (real RNA over faked instances: headless keeps no operator history) ---------
class Fake:
    def __init__(self, rna, subs=()):
        object.__setattr__(self, "bl_rna", rna)
        for k, v in subs:
            object.__setattr__(self, k, v)


def fake_props(idname):
    mod, name = idname.split(".")
    rna = getattr(getattr(bpy.ops, mod), name).get_rna_type()
    subs = [(p.identifier, Fake(p.fixed_type)) for p in rna.properties
            if p.type == "POINTER" and p.fixed_type is not None]
    return Fake(rna, subs)


props = fake_props("mesh.primitive_cube_add")
names = [p.identifier for _o, p in toolpage._fields(props)]
check("size" in names and "rna_type" not in names, f"a plain action's settings flatten: {names}")

props = fake_props("mesh.extrude_region_move")
pairs = [(o.bl_rna.identifier, p.identifier) for o, p in toolpage._fields(props)]
move = [n for r, n in pairs if r == "TRANSFORM_OT_translate"]
check(move == ["value"], f"a move step shows only how far it goes: {move}")
check(any(r == "MESH_OT_extrude_region" for r, _n in pairs), "the extrude step's own settings show")

# --- the subject the Attribute Manager follows ------------------------------------------------------------
bpy.ops.object.mode_set(mode="EDIT")
wm.b4d_am_subject = ""
toolpage.note(bpy.context, "builtin.bevel")
check(wm.b4d_am_subject == "TOOL:builtin.bevel", f"picking Bevel sets the subject: {wm.b4d_am_subject!r}")
toolpage.note(bpy.context, "builtin.move")
check(wm.b4d_am_subject == "TOOL:builtin.move", f"picking Move sets it too: {wm.b4d_am_subject!r}")
toolpage.note(bpy.context, "builtin.select_box")
check(wm.b4d_am_subject == "TOOL:builtin.select_box", f"picking a selection tool sets it: {wm.b4d_am_subject!r}")
toolpage.note(bpy.context, "builtin.measure")
check(wm.b4d_am_subject == "", "picking Measure (no settings) clears it")
wm.b4d_am_subject = ""
toolpage.note(bpy.context, "builtin.extrude_manifold")
check(wm.b4d_am_subject == "", "no active tool to read headless: no page, and no crash")

bpy.ops.object.mode_set(mode="OBJECT")
toolpage.note(bpy.context, "builtin.primitive_cube_add")
check(wm.b4d_am_subject == "TOOL:builtin.primitive_cube_add",
      f"Draw Cube in Object Mode sets the subject: {wm.b4d_am_subject!r}")

# --- Sculpt mode keeps its brush pages ---------------------------------------------------------------------
bpy.ops.object.mode_set(mode="SCULPT")
wm.b4d_am_subject = ""
toolpage.note(bpy.context, "builtin.brush")
check(wm.b4d_am_subject == "", "Sculpt mode: a pick sets no tool subject")
wm.b4d_am_subject = "TOOL:builtin.bevel"
toolpage.note(bpy.context, "builtin.brush")
check(wm.b4d_am_subject == "", "Sculpt mode: a stale tool subject clears")
wm.b4d_am_subject = "TOOL:builtin.brush"
check(toolpage.draw_subject(None, bpy.context, ob) is False, "Sculpt mode: no tool page over the brush pages")
bpy.ops.object.mode_set(mode="OBJECT")
wm.b4d_am_subject = ""

# --- draw_subject's no paths (headless has no active tool; the yes path is the UI test's) ------------------
wm.b4d_am_subject = ""
check(toolpage.draw_subject(None, bpy.context, ob) is False, "no subject: no page")
wm.b4d_am_subject = "TAG:Cube:0"
check(toolpage.draw_subject(None, bpy.context, ob) is False, "another subject: no tool page")
wm.b4d_am_subject = "TOOL:builtin.bevel"
check(toolpage.draw_subject(None, bpy.context, ob) is False, "the tool is not active: no page")

# --- a stale subject clears itself -------------------------------------------------------------------------
wm.b4d_am_subject = "TOOL:builtin.bevel"
toolpage._clear_stale()
check(wm.b4d_am_subject == "", "a stale tool subject clears")
wm.b4d_am_subject = "TAG:Cube:0"
toolpage._clear_stale()
check(wm.b4d_am_subject == "TAG:Cube:0", "another subject is left alone")
wm.b4d_am_subject = ""

print("FAILED: " + ", ".join(FAIL), flush=True) if FAIL else print("ALL OK", flush=True)
