# GH #3 / GH #117: picking a modelling tool shows its settings in the Attribute Manager, and clicking an object in
# the Object Manager brings the object's pages back. Drives the real UI in a window: the tools column in both its
# forms (the general column and the Modeling layout's), the D key (the key map's own tool operator) and the M-keys.
# Run with:
#   BLENDER_USER_CONFIG=<scratch> B4D_OUT=<folder> Blender --factory-startup --enable-event-simulate \
#       --window-geometry 100 60 1700 1000 --python tools/tests/toolpage_ui.py
import importlib.util
import os

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["B4D_STEPS"] = ""
spec = importlib.util.spec_from_file_location("try_ui", os.path.join(ROOT, "tools", "try_ui.py"))
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)

from blenda4d import toolcol, toolpage  # noqa: E402

done = ui.PLAN.pop()
W = lambda: bpy.context.window_manager.windows[0]
wm = bpy.context.window_manager
pos = {}


def find(label):
    """The tools-column button with this label: its centre in window pixels."""
    for c in toolcol.columns(W()):
        for b in toolcol._layout(W()).get(c[0].as_pointer(), []):
            if b[4].get("label") == label:
                r = c[1]
                pos.update(x=r.x + int((b[0] + b[2]) / 2), y=r.y + int((b[1] + b[3]) / 2))
                print("TP button", label, pos, flush=True)
                return True
    print("TP no button", label, flush=True)
    return False


def click(label):
    def f():
        if not find(label):
            return
        W().event_simulate(type="MOUSEMOVE", value="NOTHING", x=pos["x"], y=pos["y"])
        W().event_simulate(type="LEFTMOUSE", value="PRESS", x=pos["x"], y=pos["y"])
        W().event_simulate(type="LEFTMOUSE", value="RELEASE", x=pos["x"], y=pos["y"])
    return f


def view_xy():
    """A point over the main viewport, so the 3D view key maps answer."""
    from blenda4d import topbar
    area, region, _sp = topbar.main_view(bpy.context)
    return region.x + region.width // 2, region.y + region.height // 2


def key(k):
    def f():
        x, y = view_xy()
        W().event_simulate(type="MOUSEMOVE", value="NOTHING", x=x, y=y)
        W().event_simulate(type=k, value="PRESS", x=x, y=y)
        W().event_simulate(type=k, value="RELEASE", x=x, y=y)
    return f


def om_click(name):
    def f():
        x, y = ui.om_region().x + 200, ui.row_y(ui.row_index(name))
        ui.ev("MOUSEMOVE", "NOTHING", x, y)
        ui.ev("LEFTMOUSE", "PRESS", x, y)
        ui.ev("LEFTMOUSE", "RELEASE", x, y)
    return f


res = []


def check(what, want):
    def f():
        got = wm.b4d_am_subject
        ok = got == want
        res.append(ok)
        print("TP", "ok  " if ok else "FAIL", what, "subject:", repr(got), flush=True)
    return f


def active(want):
    def f():
        from blenda4d import bars
        got = bars.active_tool(bpy.context)
        ok = got == want
        res.append(ok)
        print("TP", "ok  " if ok else "FAIL", "active tool:", got, "want:", want, flush=True)
    return f


N = lambda k: [lambda: None] * k

ui.PLAN += [
    # --- the general tools column (the Layout base): its buttons go through the column's own tool switch
    lambda: bpy.ops.mesh.primitive_cube_add(),                     # a plain mesh, not a Blenda primitive
    lambda: setattr(bpy.context.object, "name", "TPCube"),
    lambda: ui.select("TPCube"),
    lambda: bpy.ops.object.mode_set(mode="EDIT"),
    *N(3),
    click("Bevel"), *N(2),
    check("Bevel picked in the general column", "TOOL:builtin.bevel"),
    active("builtin.bevel"),
    lambda: ui.shot("toolpage_bevel"),
    om_click("TPCube"), *N(2),                                     # the Object Manager click leaves Edit Mode
    check("clicking the object in the Object Manager", ""),
    lambda: ui.shot("toolpage_object"),
    # --- the Modeling layout's column: its buttons go through modeltools.use
    lambda: bpy.ops.blenda4d.layout_use(name="Modeling"),
    *N(10),
    lambda: ui.select("TPCube"),
    lambda: bpy.ops.object.mode_set(mode="EDIT"),
    *N(3),
    click("Extrude (Extrude Region)"), *N(2),
    check("Extrude picked in the Modeling column", "TOOL:builtin.extrude_region"),
    active("builtin.extrude_region"),
    lambda: ui.shot("toolpage_extrude"),
    click("Move"), *N(2),
    check("Move picked (transformation tools covered too)", "TOOL:builtin.move"),
    active("builtin.move"),
    lambda: ui.shot("toolpage_move"),
    click("Rectangle Selection (Select Box)"), *N(2),
    check("Rectangle Selection picked (selection tools covered too)", "TOOL:builtin.select_box"),
    active("builtin.select_box"),
    lambda: ui.shot("toolpage_select"),
    key("M"), *N(1), key("S"), *N(2),
    check("M then S (the modelling keys)", "TOOL:builtin.bevel"),
    active("builtin.bevel"),
    lambda: ui.shot("toolpage_mkeys"),
    # the stale-clearing timer: a live tool keeps its subject, a replaced one loses it
    lambda: bpy.app.timers.register(toolpage._clear_stale, first_interval=0.1),
    *N(2),
    check("the timer keeps a live tool's subject", "TOOL:builtin.bevel"),
    key("SPACE"), *N(2),                                   # the key map picks the selection tool directly
    lambda: [a.tag_redraw() for a in W().screen.areas], *N(2),
    check("a tool picked without Blenda's own operators clears the subject", ""),
    active("builtin.select_box"),
    lambda: ui.shot("toolpage_cleared"),
    lambda: print("TP", "PASS" if res and all(res) else "FAILED", flush=True),
    done,
    lambda: bpy.ops.wm.quit_blender(),
]
