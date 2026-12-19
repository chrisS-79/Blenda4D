# Blenda 4D — the brief for AI coding assistants and contributors

Blenda 4D is a Blender add-on (folder `blenda4d/`, GPL-3.0-or-later) that gives plain Blender 5.2 LTS and later a
motion-design layout: a command bar, tool and create columns, an Object Manager, an Attribute Manager that always shows
what is selected, a Material Manager, an Asset Browser, a timeline and saved layouts, all drawn with Blender's own UI
elements. Its original author handed it to the community; there is no maintainer team. Read this whole file before
changing anything, then pick an item from `ROADMAP.md`.

## Rules

- Use Blender's UI elements and icons (rows, fields, buttons, menus, lists) wherever they fit. A new feature that needs
  something Blender has no element for may draw its own (the Variations manager, `variations_ui.py`): written in your
  own code, drawn from simple shapes, coloured from the theme, never copied from another program. Blender's own icons
  recoloured by group (`blenda4d/icons/`, made by `tools/tint_icons.py`, see its NOTICE.md)
  are the one exception: cyan shapes and splines, green generators, violet deformers, pink cloners, pale lavender scene
  objects. The Modern interface style's pictures in `blenda4d/icons_modern/` (the switch, the designer's icon set; see
  `MODERN_UI.md`) are the other.
- The interface style (`style.py`): Classic is the default; Modern is a skin over the same layout. Never move,
  reorder, add or remove a button for Modern; Classic must look exactly as before (compare screenshots).
- None of Blender's own editor layout shows while Blenda mode is on; everything is a Blenda panel in a role area
  (`roles.py`).
- The Blenda 4D | Blender switch must restore everything it changes (tool settings, theme, keymap, layout).
- Plain Blender only: no patched builds, no compiled code.
- Write everything in your own words: names, tooltips, comments and docs. Use plain, common 3D terms (Sweep, Lathe,
  Extrude, Bend, Null, Spline) and describe features by what they do. Never copy wording, data, ids, icons or other
  assets from any other software, and keep other products and companies out of the code, docs and interface. Where a
  Blender feature does the work, name it in parentheses in the tooltip only:
  "Soft Selection (Proportional Editing in Blender): ...".
- Never lose the user's work: test every file-load or file-replace path on a copy; anything a list lets the user order
  must keep that order after saving and reopening.
- Never write into the user's real asset library while testing (Blender's default User Library is
  `~/Documents/Blender/Assets` even with a scratch config): point the library at a scratch folder in tests.
- An extension may go online only when `bpy.app.online_access` is on (see `sky_resolution.py`).

## How the add-on is built

- `__init__.py` registers `settings` and `switch`. `switch.py` turns Blenda mode on and off: it registers the modules in
  `switch.MODE`, builds the "Blenda 4D" workspace (`build.py`) and restores everything on the way out.
- **Role areas** (`roles.py`): every manager is a Properties editor whose hidden tab flags say which manager it is.
  Panels subclass `roles.RolePanel` and set `role = "OBJECTS"` (etc.). `build.py` splits the window into these areas.
- **Feature modules plug in through `kinds.py`** and are listed in `kinds.FEATURES`; each lives in its own file, so most
  work touches one file. From a module's `register()`:
  - `kinds.add(kind, label, icon, create=fn, tabs=[...], pages={...})`: an object kind (stored as `ob["b4d_type"]`)
    with its Attribute Manager tabs and pages and the function that makes one;
  - `kinds.create_button(group, label, kind)`: a button in the create column (`bars.CREATE_GROUPS`);
  - `kinds.menu_item("Create", label, kind)`: a main menu entry;
  - `kinds.panel(role, fn)`, `kinds.view_page(name, fn)`, `kinds.resolver(fn)`: take over a manager, a viewport page,
    or give plain Blender objects a kind.
- `managers.py`: Object Manager (rows, stripes, drag to re-parent, tag buttons), Attribute Manager (tabs and pages),
  Material Manager and Asset Browser panels. `bars.py`: command bar, tool and create columns, viewport header.
  `menus.py`: the main menus. `theme.py`: Blenda's theme. `layouts.py`: saved layouts.
- Engines are Geometry Nodes groups named "Blenda ..." (`primitives.py`, `generators_nodes.py`, `deformers_nodes.py`);
  settings live on the object, so files keep working with the add-on switched off.
- Property names start with `b4d_`, operators with `blenda4d.`, classes with `BLENDA4D_`.

## Testing

**ALWAYS DO A VISUAL CHECK (Joseph, Dec 5 2026).** Blenda is a UI/UX product. Nothing is done (feature, fix or test)
until you have looked at screenshots of the real UI, reached through the real menus and clicks: the Object Manager rows,
the Attribute Manager page, and the viewport in Solid and Rendered, with the object selected and unselected. Headless
checks are extra and never replace this: in December every headless check passed while stray Object Manager rows and a
grey haze in the Rendered viewport were on screen.

- Always in a separate plain Blender (never someone's working session), with `BLENDER_USER_CONFIG` pointing at a
  scratch folder:
  - `tools/try_ui.py` builds a sample scene, switches the layout off and on and takes screenshots
    (`B4D_OUT=<folder> B4D_STEPS=shot Blender --factory-startup --window-geometry 100 60 1700 1000 --python tools/try_ui.py`);
  - `tools/tests/<module>_engine.py` are headless checks (`Blender -b --factory-startup --python ...`),
    `tools/tests/<module>_ui.py` drive the real UI in a window.
- Every row on a page must change something; check it in the evaluated geometry or a small render.
- Look at a screenshot of every UI change before calling it done, and compare it with the approved look below.
  `bpy.ops.screen.screenshot` shows the frame before the latest change: call
  `bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)` first. Pop-up menus never appear in it.
- Release ONLY with `tools/release.sh <version>`, from a clean main whose manifest has the new version and with the
  notes in `dist/notes-<version>.md`. It builds the zip from the commit, tests installing it in fresh Blender 5.3 and
  5.2, pushes main and the tag, makes the GitHub release, puts the zip on blenda4d.com's update list and deploys it,
  then checks what people actually get. Never release by hand: Blenda's update check reads
  https://blenda4d.com/extensions/index.json, not GitHub, so a release that skips the site reaches nobody (1.0.5 did,
  Dec 10, 2026). `tools/release.sh <version> --check` checks a release at any time.

## The approved look

Compare every screenshot against these before calling UI work done:
- `docs/mockups/drawn_cube.png`: Standard layout, a cube selected, Material Manager open between the viewport and the
  create column.
- `docs/mockups/drawn_cloner.png`, `docs/mockups/drawn_light.png`: the Attribute Manager follows the selection.
- `docs/mockups/drawn_ab_home.png`, `docs/mockups/drawn_ab_mats.png`: Asset Browser, Home page and Materials tab.
- `docs/mockups/drawn_layout_menu.png`: the Layout dropdown.
- `docs/mockups/drawn_ui.html`: the page that draws them (open with `?sel=cube|cloner|light` and `&ab=home|mats`; `&cm=1` draws the proposed Coordinate Manager strip under the Attribute Manager and its show/hide button at the foot of the create column, issue #29: shown, the Object Manager gives up the space and the Attribute Manager keeps its height and moves up).
