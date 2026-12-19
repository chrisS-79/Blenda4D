# SPDX-License-Identifier: GPL-3.0-or-later
"""Which Modern picture each object, create button, tool and command bar button shows. Modern only: in Classic none of
this is read (style.pic answers None), so Classic keeps its tinted Blender icons.

The pictures are blenda4d/icons_modern/set/<name>.png. Most are Bluerei's (Marden Blake), kept under his own file
names (p_cube, g_sweep, bend...) so a new version of his set drops in as it is; the few he has not drawn yet were drawn
for Blenda after his style and start with a family letter (s_ spline, m_ MoGraph, e_ effector, d_ deformer,
v_ volume, l_ light, env_ environment, pt_ particles, c_ command bar, t_ tool). See icons_modern/NOTICE.md and MODERN_UI.md."""

# --- objects, by Blenda kind (kinds.py) or primitive kind (the b4d_type of a Blenda primitive) ----------------------
KIND = {
    # primitives
    "cube": "p_cube", "cylinder": "p_cylinder", "plane": "p_plane", "cyc": "p_backdrop", "disc": "p_disc",
    "sphere": "p_sphere", "capsule": "p_capsule", "cone": "p_cone", "figure": "p_figure", "landscape": "p_landscape",
    "oiltank": "p_oiltank", "pyramid": "p_pyramid", "platonic": "p_platonic", "tube": "p_tube", "torus": "p_torus",
    "bezier": "p_bezier", "relief": "g_relief", "teapot": "p_teapot",
    # splines
    "spline": "spline", "circle": "s_circle", "rectangle": "s_rectangle", "arc": "s_arc", "star": "s_star",
    "nside": "s_polygon", "fourside": "s_four_sided", "helix": "s_helix", "flower": "s_flower", "cogwheel": "s_cogwheel",
    "profile": "s_profile", "cycloid": "s_cycloid", "formula": "s_formula",
    # generators
    "subdivision": "g_subdivision_surface", "extrude": "g_extrude", "lathe": "g_lathe", "loft": "g_loft",
    "sweep": "g_sweep", "boolean": "g_boolean", "connect": "g_connect", "symmetry": "g_symmetry",
    "instance": "g_instance", "array": "g_array", "remesh": "g_remesh", "reduce": "g_polygon_reduction",
    "metaball": "g_metaball",
    # MoGraph
    "cloner": "mograph", "matrix": "m_matrix", "fracture": "m_fracture", "voronoi": "m_voronoi", "tracer": "m_tracer",
    "moinstance": "m_moinstance", "mospline": "m_mospline", "motext": "m_motext",
    # deformers
    "bend": "bend", "bulge": "bulge", "shear": "shear", "taper": "taper", "twist": "twist", "lattice": "ffd",
    "shrinkwrap": "shrink_wrap", "smooth": "smoothing", "displace": "displacer", "wave": "d_wave", "bevel": "bevel",
    "polyfx": "d_polyfx", "moextrude": "d_moextrude",
    # effectors
    "fx_plain": "e_plain", "fx_random": "e_random", "fx_shader": "e_shader", "fx_step": "e_step", "fx_delay": "e_delay",
    "fx_target": "e_target", "fx_time": "e_time", "fx_formula": "e_formula", "fx_inherit": "e_inherit",
    "fx_pushapart": "e_pushapart", "fx_reeffector": "e_reeffector", "fx_sound": "e_sound", "fx_spline": "e_spline",
    "fx_volume": "e_volume", "fx_group": "e_group",
    # fields
    "fd_linear": "linear_field", "fd_sphere": "f_spherical", "fd_box": "f_box", "fd_cylinder": "f_cylinder",
    "fd_cone": "f_cone", "fd_capsule": "f_capsule", "fd_torus": "f_torus", "fd_radial": "f_radial",
    "fd_random": "f_random",
    # lights
    "light": "light", "spot_light": "l_spot", "target_light": "l_target", "area_light": "l_area", "pbr_light": "l_pbr",
    "ies_light": "l_ies", "infinite_light": "l_infinite", "sun_light": "l_sun",
    # particles (pt_ pictures: drawn for Blenda in a coral family of their own)
    "pt_emitter": "pt_emitter", "pt_meshemitter": "pt_meshemitter", "pt_splineemitter": "pt_splineemitter",
    "pt_group": "pt_group", "pt_gravity": "pt_gravity", "pt_turbulence": "pt_turbulence", "pt_friction": "pt_friction",
    "pt_colormapper": "pt_colormapper", "pt_datamapper": "pt_datamapper", "pt_spin": "pt_spin", "pt_kill": "pt_kill",
    "pt_collide": "pt_collide", "pt_wind": "pt_wind", "pt_rotation": "pt_rotation", "pt_attractor": "pt_attractor",
    "pt_fieldforce": "pt_fieldforce", "pt_timecondition": "pt_timecondition", "pt_fieldcondition": "pt_fieldcondition", "pt_effect": "pt_effect",
    "pt_flock": "pt_flock", "pt_followspline": "pt_followspline", "pt_vortex": "pt_vortex", "pt_surfaceflow": "pt_surfaceflow",
    "pt_spawn": "pt_spawn", "pt_hitmarks": "pt_hitmarks",
    # volumes (v_ pictures in the volume greens)
    "volshaper": "v_shaper", "volskin": "v_skin", "volfilter": "v_filter",
    # environment
    "sky": "environment", "physical_sky": "environment", "floor": "env_floor",
}

# Blender objects Blenda has no kind for, by object type (lights by their light type)
TYPE = {"MESH": "p_empty_polygon", "CURVE": "spline", "FONT": "text", "EMPTY": "null", "CAMERA": "camera", "VOLUME": "volume",
        "META": "g_metaball", "LATTICE": "ffd"}
LIGHT = {"POINT": "light", "SPOT": "l_spot", "AREA": "l_area", "SUN": "l_sun"}

# create buttons (and the menu bar's create menus) that have no kind: by their label
LABEL = {
    "Null": "null", "Bezier Curve": "spline", "Circle": "s_circle", "NURBS Curve": "s_nurbs_curve",
    "NURBS Circle": "s_nurbs_circle", "Path": "s_path", "Text": "text", "MoText": "m_motext",
    "Mesh to Volume": "volume", "Volume to Mesh": "v_mesher", "Background": "env_background", "Camera": "camera",
    "Area Light": "l_area", "Point Light": "light", "Spot Light": "l_spot", "Sun Light": "l_sun", "Sky": "environment",
    "Floor": "env_floor", "Cloner": "mograph",
}

# tools, by the tool icon name Blenda draws them with (bars.TOOL_ICONS, modeltools)
TOOL = {
    "ops.generic.select_box": "t_sel_rect", "ops.generic.select_circle": "t_sel_brush",
    "ops.generic.select_lasso": "t_sel_lasso", "ops.transform.translate": "t_move", "ops.transform.rotate": "t_rotate",
    "ops.transform.resize": "t_scale", "ops.mesh.extrude_region_move": "t_extrude", "ops.mesh.inset": "t_inset",
    "ops.mesh.bevel": "t_bevel", "ops.curve.pen": "t_spline_pen", "ops.curve.draw": "t_sketch",
    "ops.mesh.knife_tool": "t_knife", "ops.gpencil.draw": "t_doodle", "ops.view3d.ruler": "t_measure",
    "ops.generic.cursor": "t_cursor", "ops.mesh.polybuild_hover": "t_poly_pen",
}

# the command bar (bars.palette_groups, topbar.groups)
COMMAND = {
    "undo": "undo", "redo": "redo", "assets": "t_asset_browser", "select": "t_sel_rect",
    "lock_x": "t_lock_x", "lock_y": "t_lock_y", "lock_z": "t_lock_z",
    "lock_x_off": "t_lock_x_off", "lock_y_off": "t_lock_y_off", "lock_z_off": "t_lock_z_off",
    "points": "points", "edges": "edges", "polygons": "polygons", "model": "model",
    "axis": "object_axes", "snap": "snap", "workplane": "grid", "soft": "c_soft", "symmetry": "c_symmetry",
    "solo": "c_solo", "render_view": "render_view", "render": "render", "render_settings": "render_settings", "renderer": "renderer",
    "materials": "material_manager", "preferences": "c_preferences",
    "coords": "t_coord",                                      # the Coordinate Manager's show/hide button (issue #29)
    "camera_tag": "camera_tag", "camera_tag_off": "camera_tag_off",     # the Object Manager's look-through switch
}

TAG = {                                                # a tag's own Modern picture (om_menu.TAGS key); others: Blender's icon
    "VIBRATE": "tg_vibrate",
}


def for_object(ob):
    """The picture name for object `ob`, or None."""
    from . import kinds
    k = kinds.kind_of(ob) or ob.get("b4d_type")
    if k in KIND:
        return KIND[k]
    if ob.type == "LIGHT":
        return LIGHT.get(getattr(ob.data, "type", ""), "light")
    return TYPE.get(ob.type)


def for_entry(label, props=None):
    """The picture name for a create button or menu entry: by its kind when it has one, else by its label."""
    k = (props or {}).get("kind") if isinstance(props, dict) else None
    return KIND.get(k) or LABEL.get(label)
