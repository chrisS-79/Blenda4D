# GH #119: while Blenda mode is on, Rectangle, Live and Lasso Selection pick elements behind other geometry too,
# and the "Only Select Visible Elements" row on the tool's page (Attribute Manager) restricts them to what is
# visible. Drives the real UI in a window: drags over a sphere in Edit Mode (through vs. visible-only), a hidden
# object in Object Mode, the pass-through in Pose Mode, the tool page row, the key maps put back on the switch
# off, and Ctrl+Z after a drag. Run with:
#   BLENDER_USER_CONFIG=<scratch> B4D_OUT=<folder> Blender --factory-startup --enable-event-simulate \
#       --window-geometry 100 60 1700 1000 --python tools/tests/selecttools_ui.py
import importlib.util
import math
import os

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["B4D_STEPS"] = ""
spec = importlib.util.spec_from_file_location("try_ui", os.path.join(ROOT, "tools", "try_ui.py"))
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)

from blenda4d import switch, toolcol, topbar  # noqa: E402

done = ui.PLAN.pop()
W = lambda: bpy.context.window_manager.windows[0]
G = {}
res = []


def log(*a):
    print("ST", " ".join(str(x) for x in a), flush=True)


def vr():
    """The main viewport: (window, area, region, space)."""
    area, region, sp = topbar.main_view(bpy.context)
    return W(), area, region, sp


def N(k):
    return [lambda: None] * k


def check(what, ok, extra=""):
    res.append(bool(ok))
    log("ok  " if ok else "FAIL", what, extra)


def project(coords):
    """World-space points -> region pixels (points behind the view dropped)."""
    from bpy_extras import view3d_utils
    _win, _area, region, sp = vr()
    rv3d = sp.region_3d
    out = []
    for co in coords:
        p = view3d_utils.location_3d_to_region_2d(region, rv3d, co)
        if p is not None:
            out.append((p.x, p.y))
    return out


def rect_of(pts, pad):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def sphere_co():
    ob = bpy.data.objects["STSphere"]
    return [ob.matrix_world @ v.co for v in ob.data.vertices]


def sphere_rect(pad):
    return rect_of(project(sphere_co()), pad)


def obj_rect(name, pad):
    from mathutils import Vector
    ob = bpy.data.objects[name]
    return rect_of(project([ob.matrix_world @ Vector(c) for c in ob.bound_box]), pad)


def bone_rect(pad):
    arm = bpy.data.objects["STArm"]
    pb = arm.pose.bones[0]
    return rect_of(project([arm.matrix_world @ pb.head, arm.matrix_world @ pb.tail]), pad)


def frame_all():
    """Frame every object in the main view (the operator does the view math; writing view_distance by hand
    leaves the projection matrix stale within the tick)."""
    win, area, region, _sp = vr()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.view3d.view_all(center=False)


def path_points(a, b, n=12, warm=6):
    """Points from a to b: the first `warm` steps are 2px each, so the drag threshold is crossed right at the
    press (the tool key map invokes the operator where the threshold is crossed, not at the press), then even
    steps the rest of the way."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L
    pts = [(x0, y0)]
    for i in range(1, warm + 1):
        pts.append((x0 + ux * 2.0 * i, y0 + uy * 2.0 * i))
    rest = max(L - 2.0 * warm, 0.0)
    for i in range(1, n + 1):
        t = 2.0 * warm + rest * i / n
        pts.append((x0 + ux * t, y0 + uy * t))
    return pts


def box_path(rect):
    x0, y0, x1, y1 = rect
    return path_points((x0, y0), (x1, y1))


def circle_path():
    x0, y0, x1, y1 = sphere_rect(0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    half = (x1 - x0) / 2 + 30
    return path_points((cx - half, cy), (cx + half, cy), n=16)


def lasso_path():
    x0, y0, x1, y1 = sphere_rect(30)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    return [(cx + rx * math.cos(2 * math.pi * i / 11), cy + ry * math.sin(2 * math.pi * i / 11))
            for i in range(12)]


def drag(points, shot=None):
    """Plan steps: press at points[0], move through the middle points, [screenshot], release at the last.
    points is a callable, evaluated when the drag runs (fresh projection)."""
    def begin():
        win, _area, region, _sp = vr()
        pts0 = points()
        pts = [(region.x + int(x), region.y + int(y)) for x, y in pts0]
        G["drag"] = pts
        log("drag from", pts[0], "to", pts[-1], "(%d points)" % len(pts))
        win.event_simulate("MOUSEMOVE", "NOTHING", x=pts[0][0], y=pts[0][1])
        win.event_simulate("LEFTMOUSE", "PRESS", x=pts[0][0], y=pts[0][1])
        for x, y in pts[1:-1]:
            win.event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)

    def end():
        win, _area, _region, _sp = vr()
        x, y = G["drag"][-1]
        win.event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)
        win.event_simulate("LEFTMOUSE", "RELEASE", x=x, y=y)

    steps = [begin]
    if shot:
        steps.append(lambda: ui.shot(shot))
    steps.append(end)
    return steps


def verts_sel():
    import bmesh
    bm = bmesh.from_edit_mesh(bpy.data.objects["STSphere"].data)
    return sum(1 for v in bm.verts if v.select)


def deselect_verts():
    import bmesh
    ob = bpy.data.objects["STSphere"]
    bm = bmesh.from_edit_mesh(ob.data)
    for v in bm.verts:
        v.select = False
    bmesh.update_edit_mesh(ob.data)


def sel_objects():
    return sorted(o.name for o in bpy.context.view_layer.objects if o.select_get())


def read_verts(what, lo, hi):
    def step():
        n = verts_sel()
        check(what, lo <= n <= hi, "selected: %d (want %d..%d)" % (n, lo, hi))
    return step


def read_objects(what, want):
    def step():
        got = sel_objects()
        check(what, got == want, "selected: %s want: %s" % (got, want))
    return step


def set_tool(name):
    def step():
        win, area, region, _sp = vr()
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.wm.tool_set_by_id(name=name)
        log("tool:", bpy.context.workspace.tools.from_space_view3d_mode(bpy.context.mode, create=False).idname)
    return step


def s_wait_stable(tries=[60]):
    """Re-inserts itself until the main view's projection stops changing: the workspace build moves the view
    while it runs, and every rect is measured against the view that is actually on screen."""
    key = tuple((round(x), round(y)) for x, y in project([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]))
    if G.get("stable") == key:
        log("view stable")
        return
    G["stable"] = key
    tries[0] -= 1
    if tries[0] > 0:
        ui.PLAN.insert(ui._i[0] + 1, s_wait_stable)
    else:
        log("view never settled")


def sphere_setup():
    """A fresh 482-vert sphere in Edit Mode, framed front view, Select Box tool active, nothing selected."""
    bpy.ops.object.mode_set(mode="OBJECT")
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1.0, location=(0.0, 0.0, 0.0))
    ob = bpy.context.object
    ob.name = "STSphere"
    frame_all()
    bpy.ops.object.mode_set(mode="EDIT")
    deselect_verts()
    win, area, region, _sp = vr()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
    log("sphere verts:", len(ob.data.vertices), "rect:", [round(v) for v in sphere_rect(0)])


def s_start():
    log("mode on:", switch.is_on(), "keyconfig:", bpy.context.window_manager.keyconfigs.active.name)
    sphere_setup()
    kc = bpy.context.window_manager.keyconfigs.active
    for km in kc.keymaps:
        if km.name.startswith("3D View Tool: Select Box"):
            log("keymap:", km.name, [i.idname for i in km.keymap_items][:2])
    addon = bpy.context.window_manager.keyconfigs.addon
    for km in addon.keymaps:
        if km.name.startswith("3D View Tool: Select Box"):
            log("addon watch:", km.name, [(i.idname, i.active) for i in km.keymap_items])
    log("option default:", bpy.context.scene.b4d_only_visible)


def s_option(on):
    def step():
        bpy.context.scene.b4d_only_visible = on
        log("option set to", on)
    return step


def s_deselect_verts():
    deselect_verts()


def s_deselect_objects():
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)


def s_object_setup():
    """Two spheres, one directly behind the other from the eye, a cube off to the side and a hidden cube above
    it. Framed while all are visible, then the hidden one is hidden."""
    from mathutils import Vector
    bpy.ops.object.mode_set(mode="OBJECT")
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    win, area, region, sp = vr()
    rot = sp.region_3d.view_rotation
    right = rot @ Vector((1.0, 0.0, 0.0))
    up = rot @ Vector((0.0, 1.0, 0.0))
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1.0, location=(0.0, 0.0, 0.0))
    bpy.context.object.name = "STFront"
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1.0, location=(0.0, 0.0, -6.0))
    bpy.context.object.name = "STBehind"          # re-placed exactly behind STFront below
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=right * 4.5)
    bpy.context.object.name = "STSide"
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=right * 4.5 + up * 3.5)
    bpy.context.object.name = "STHidden"
    frame_all()
    rv = sp.region_3d
    forward = rv.view_rotation @ Vector((0.0, 0.0, -1.0))
    front = bpy.data.objects["STFront"].matrix_world.translation
    if rv.view_perspective == "ORTHO":
        away = forward
    else:
        eye = rv.view_location - forward * rv.view_distance
        away = (front - eye).normalized()
    bpy.data.objects["STBehind"].location = front + away * 6.0
    bpy.data.objects["STHidden"].hide_set(True)
    s_deselect_objects()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.wm.tool_set_by_id(name="builtin.select_box")


def s_log_rects():
    rects = {n: [round(v) for v in obj_rect(n, 0)] for n in ("STFront", "STBehind", "STSide", "STHidden")}
    log("rects:", rects)
    f, s, h = obj_rect("STFront", 0), obj_rect("STSide", 0), obj_rect("STHidden", 0)
    log("front/side overlap:", not (f[2] < s[0] or s[2] < f[0] or f[3] < s[1] or s[3] < f[1]),
        "side/hidden overlap:", not (s[2] < h[0] or h[2] < s[0] or s[3] < h[1] or h[3] < s[1]))


def s_pose_setup():
    from math import radians
    bpy.ops.object.mode_set(mode="OBJECT")
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.ops.object.armature_add(location=(0.0, 0.0, 0.0))
    arm = bpy.context.object
    arm.name = "STArm"
    arm.rotation_euler = (0.0, 0.0, radians(90.0))     # the bone lies along X, seen from the front
    bpy.context.view_layer.update()
    frame_all()
    bpy.ops.object.mode_set(mode="POSE")
    win, area, region, _sp = vr()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
    log("mode:", bpy.context.mode, "bone rect:", [round(v) for v in bone_rect(0)])


def s_pose_read():
    arm = bpy.data.objects["STArm"]
    got = arm.pose.bones[0].select
    check("pose mode: the drag passes through to Blender's own select (bone picked)", got,
          "bone selected: %s" % got)


def quarter_path():
    """A box over one quarter of the sphere: a first gesture whose selection a later Ctrl+Z must restore."""
    x0, y0, x1, y1 = sphere_rect(30)
    return path_points((x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2))


def s_ctrl_z():
    win, _area, region, _sp = vr()
    x, y = region.x + region.width // 2, region.y + region.height // 2
    win.event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)
    win.event_simulate("Z", "PRESS", x=x, y=y, ctrl=True)
    win.event_simulate("Z", "RELEASE", x=x, y=y, ctrl=True)
    win.event_simulate("LEFT_CTRL", "RELEASE", x=x, y=y)   # the ctrl kwarg latches; let go of it explicitly


def s_undo_read():
    """Ctrl+Z must restore the first drag's exact selection: one gesture is one undo step."""
    n = verts_sel()
    check("Ctrl+Z after the drag restores the previous gesture's selection (one step per gesture)",
          n == G.get("undo_first"), "selected: %s, first drag had: %s" % (n, G.get("undo_first")))


def s_toolpage():
    bpy.ops.object.mode_set(mode="OBJECT")
    pos = {}
    for c in toolcol.columns(W()):
        for b in toolcol._layout(W()).get(c[0].as_pointer(), []):
            if b[4].get("label") == "Rectangle Selection (Select Box)":
                r = c[1]
                pos.update(x=r.x + int((b[0] + b[2]) / 2), y=r.y + int((b[1] + b[3]) / 2))
    if not pos:
        check("tool page: the tools column button was found", False)
        return
    W().event_simulate("MOUSEMOVE", "NOTHING", x=pos["x"], y=pos["y"])
    W().event_simulate("LEFTMOUSE", "PRESS", x=pos["x"], y=pos["y"])
    W().event_simulate("LEFTMOUSE", "RELEASE", x=pos["x"], y=pos["y"])


def s_toolpage_read():
    got = bpy.context.window_manager.b4d_am_subject
    check("tool page: picking Rectangle Selection shows its page", got == "TOOL:builtin.select_box", repr(got))


def s_restore():
    switch.set_mode(False)


def s_restored():
    wm = bpy.context.window_manager
    bad = []
    for kc in wm.keyconfigs:
        for km in kc.keymaps:
            if km.name.startswith("3D View Tool: Select"):
                for i in km.keymap_items:
                    if i.idname.startswith("blenda4d.select_"):
                        bad.append((kc.name, km.name, i.idname))
    check("switch off: the key maps point at Blender's operators again", not bad, str(bad))
    addon = wm.keyconfigs.addon
    muted = [(km.name, i.idname) for km in (addon.keymaps if addon else [])
             for i in km.keymap_items if i.idname == "blenda4d.box_watch" and not i.active]
    check("switch off: no muted watch is left behind", not muted, str(muted))
    check("switch off: the option property is gone", not hasattr(bpy.types.Scene, "b4d_only_visible"))
    check("switch off: the operators are unregistered", not hasattr(bpy.types, "BLENDA4D_OT_select_box"))
    log("keyconfig now:", wm.keyconfigs.active.name if wm.keyconfigs.active else None)


ui.PLAN += [
    *N(14),                                                       # the Blenda workspace builds itself
    s_wait_stable, *N(2),
    s_start, *N(2),
    # --- rectangle: through the geometry by default, visible-only with the option on
    *drag(lambda: box_path(sphere_rect(30)), shot="selecttools_box_drag"), *N(8),
    read_verts("rectangle drag picks through the geometry (all 482 verts)", 482, 482),
    s_option(True), s_deselect_verts, *N(1),
    *drag(lambda: box_path(sphere_rect(30))), *N(8),
    read_verts("option on: the same drag picks only the visible front", 1, 481),
    s_option(False),
    # --- live (circle): paints along the drag, through vs. visible-only
    set_tool("builtin.select_circle"), s_deselect_verts, *N(1),
    *drag(circle_path, shot="selecttools_circle_drag"), *N(8),
    read_verts("live selection paints through the geometry", 1, 482),
    lambda: G.__setitem__("circle_through", verts_sel()),
    s_option(True), s_deselect_verts, *N(1),
    *drag(circle_path), *N(8),
    lambda: check("option on: live selection paints less (visible only)",
                  0 < verts_sel() < G["circle_through"],
                  "selected: %d through: %d" % (verts_sel(), G["circle_through"])),
    s_option(False),
    # --- lasso: a loop around the whole sphere
    set_tool("builtin.select_lasso"), s_deselect_verts, *N(1),
    *drag(lasso_path, shot="selecttools_lasso_drag"), *N(8),
    read_verts("lasso loop picks through the geometry (all 482 verts)", 482, 482),
    s_option(True), s_deselect_verts, *N(1),
    *drag(lasso_path), *N(8),
    read_verts("option on: the same loop picks only the visible front", 1, 481),
    s_option(False),
    # --- object mode: the occluded sphere is picked through by default, and left out when only visible
    # elements are picked (depth-tested); a hidden object cannot be selected at all
    s_object_setup, *N(2), s_log_rects, *N(1),
    *drag(lambda: box_path(obj_rect("STFront", 25))), *N(8),
    read_objects("object mode, option off: the drag takes the occluded sphere too",
                 ["STBehind", "STFront"]),
    s_deselect_objects, s_option(True), *N(1),
    *drag(lambda: box_path(obj_rect("STFront", 25))), *N(8),
    read_objects("object mode, option on: the occluded sphere is left out (depth-tested)", ["STFront"]),
    s_option(False), s_deselect_objects, *N(1),
    *drag(lambda: box_path(obj_rect("STHidden", 25))), *N(8),
    read_objects("object mode: a hidden object cannot be selected at all", []),
    s_deselect_objects, s_option(True), *N(1),
    *drag(lambda: box_path(obj_rect("STSide", 25))), *N(8),
    read_objects("object mode, option on: a visible cube in the open is picked", ["STSide"]),
    s_option(False), s_deselect_objects, *N(1),
    *drag(lambda: box_path(obj_rect("STSide", 25))), *N(8),
    read_objects("object mode, option off: the same cube is picked as usual", ["STSide"]),
    # --- pose mode: not one of Blenda's modes, the drag goes straight back to Blender
    s_pose_setup, *N(2),
    *drag(lambda: box_path(bone_rect(25))), *N(8),
    s_pose_read,
    # --- undo: one step per gesture, the selection captured with it
    sphere_setup, *N(2),
    *drag(quarter_path), *N(8),
    lambda: G.__setitem__("undo_first", verts_sel()),
    read_verts("undo probe: the first drag selected part of the sphere", 1, 481),
    *drag(lambda: box_path(sphere_rect(30))), *N(8),
    read_verts("undo probe: the second drag selected all 482 verts", 482, 482),
    s_ctrl_z, *N(8),
    s_undo_read,
    # --- the tool's page in the Attribute Manager carries the option row
    s_toolpage, *N(3),
    s_toolpage_read,
    lambda: ui.shot("selecttools_toolpage"),
    # --- the switch off puts everything back
    s_restore, *N(10),
    s_restored,
    lambda: log("PASS" if res and all(res) else "FAILED", "(%d checks)" % len(res)),
    done,
    lambda: bpy.ops.wm.quit_blender(),
]


def _watchdog():
    log("WATCHDOG: timeout, quitting")
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(_watchdog, first_interval=240.0)
log("boot: script loaded")
