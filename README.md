# mep-coordinator

pyRevit prototype: define **one typical corridor section**, mark the corridor in plan, and the tool places every service along it, round the corner, with elbows.

Current scope: **one corridor with straight runs and corners** (an L, a Z, …). Junctions (T / cross) are rejected for now; they are the next step.

## Install

1. Install [pyRevit](https://github.com/pyrevitlabs/pyRevit).
2. pyRevit tab → Settings → Custom Extension Directories → add the folder that contains `MEPCoordinator.extension` (the root of this repo) → Save & Reload.
3. A **MEPCoordinator** tab appears with **Corridor → Route Corridor**.

## Use

1. **Typical section**: copy `samples/typical_section.csv` and edit it (Excel is fine, save as CSV). One row per service, all in mm:

   | column | meaning |
   |---|---|
   | `id` | short code, written into each element's *Comments* as `MEPCoord\|<id>` |
   | `kind` | `duct`, `round_duct`, `pipe`, `tray`, `conduit` |
   | `system` / `type` | Revit system type / element type name. Blank or not found = first available (reported) |
   | `width`, `height` | rectangular size; for round kinds `width` = diameter, `height` blank |
   | `offset` | from the **reference wall** (the LEFT wall walking along the path): left edge for rectangular, centreline for round |
   | `elevation` | above the level: bottom for rectangular, centreline for round |
   | `slope` | optional fall along the path: `1:100`, `1%` or `0.01` |
   | `priority` | 1 = never moves … higher gives way first (kept for junction solving later) |

2. **Corridor**: in a plan view draw model lines along the corridor **centreline** (straight lines, touching end to end; gaps up to 10 mm are joined).
3. Click **Route Corridor**, pick the lines **starting with the line at the plant/riser end** and press Finish. You can flip direction in the next dialog.
4. Choose the CSV, enter the corridor clear width, and (if the active view has no level) the level.

The tool then:

- checks the typical section (outside the corridor, overlaps, clearance < 25 mm) and each corner (leg too short for a service to turn);
- creates native ducts / pipes / trays / conduits with the sizes from the CSV and connects each corner with an elbow from your routing preferences;
- keeps drainage falling at its slope along the whole run;
- creates a section view **MEPCoord A-A** across the first straight, looking along the path, so you can compare it with the typical section;
- on a re-run, offers to delete the elements it placed last time (found by the Comments tag).

Anything it could not do (an elbow that does not fit, a missing type) is listed in the pyRevit output window; the rest is still placed.

## Code layout

```
MEPCoordinator.extension/
  lib/mepcoord/
    geometry.py     chaining lines into a path, mitred offsets, slope     (no Revit)
    section.py      CSV reading and typical-section checks                (no Revit)
    layout.py       path + section -> 3D run per service, corner checks   (no Revit)
    revit_build.py  types, element creation, elbows, check section        (Revit API)
  MEPCoordinator.tab/Corridor.panel/RouteCorridor.pushbutton/script.py    UI flow
samples/typical_section.csv   the section from the concept mockup
tests/                        pytest for the no-Revit modules
```

All code is IronPython 2.7 / CPython 3 compatible (pyRevit's default engine is IronPython).

```
python -m pytest tests
```

## Known limits (prototype)

- Straight model lines only (no arcs); one corridor per run, no junctions yet.
- Elevations are fixed per service: no local drops or rises; no beam / soffit awareness.
- Elbows use the routing preferences of each type; if a leg is shorter than the fitting, the elbow is reported and skipped.
- No hangers yet.
