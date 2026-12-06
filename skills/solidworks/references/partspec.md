# Part specs (`scripts/partspec.py`)

A part is a list of features, each one SolidWorks feature. Lengths in mm, angles in degrees.

## Where a sketch lies

- `"on": "Z=0"` (or `Y=12.5`, `X=-3`): a plane perpendicular to that axis at that offset.
- `"on": "+Z face"`: the outermost planar face whose outward normal is +Z (also `-Z`, `+X`…).

Sketch coordinates are 2D in the plane's natural axes, so drawing views map directly:

| normal | sketch (u, v) | drawing view (first angle, ISO) |
|---|---|---|
| Z | (x, y) | front view |
| Y | (x, z) | top view (placed below the front view) |
| X | (y, z) | side view |

## Sketch items

`{"rect": [cx, cy, w, h]}`, `{"circle": [cx, cy, d]}`, `{"poly": [[x, y], …]}` (closed),
`{"slot": [x1, y1, x2, y2, w]}`. An item inside another becomes a hole in the profile.
Rectangles and circles get size dimensions, so a drawing of the part shows them.

## Features

```json
{"type": "extrude", "on": "Z=0", "sketch": [...], "depth": 10, "dir": "+|-|mid", "cut": false, "through": false}
{"type": "revolve", "on": "Z=0", "sketch": [...], "axis": [[0, 0], [0, 30]], "angle": 360, "cut": false}
{"type": "hole", "on": "+Z face", "at": [[x, y], ...], "d": 6, "depth": 10}      // or "through"
{"type": "fillet", "r": 2, "edges": EDGES}
{"type": "chamfer", "d": 1, "edges": EDGES}
{"type": "shell", "t": 2, "open": ["+Z face"]}
{"type": "pattern", "feature": 1, "kind": "linear", "dir": "X", "n": 3, "spacing": 20}
{"type": "pattern", "feature": 1, "kind": "circular", "axis": "Z", "n": 6, "angle": 360}
```

More features (argument patterns adapted from hjbaard/SolidWorks-MCP, MIT; see `NOTICE`):

```json
{"type": "wizard", "kind": "clearance|counterbore|countersink|tapped", "size": "M5",
 "on": "+Z face", "at": [[x, y], ...], "depth": "through" | 8, "fit": "close|normal|loose"}
{"type": "sweep", "d": 10, "path": {"on": "Z=0", "points": [[0, 0], [50, 0], [50, 40]], "bend": 10}}
{"type": "sweep", "profile": {"on": "X=0", "sketch": [...]}, "path": {"on": "Z=0", "points": [[0, 0], [50, 0]]}}
{"type": "loft", "sections": [{"on": "Z=0", "sketch": [...]}, {"on": "Z=30", "sketch": [...]}]}
{"type": "mirror", "plane": "X=0", "features": [1, 2]}     // without "features": the whole body
```

- `wizard`: SolidWorks' own ISO tables (ISO 273 clearance, ISO 4762 counterbore, ISO 10642
  countersink, tapped with a cosmetic thread). All points go in one Hole Wizard feature; the
  first point is put exactly where asked (the wizard alone lands ~0.04 mm off), and the points
  get dimensions from the sketch origin so drawings can locate them.
- `sweep`: `d` sweeps a round section; otherwise `profile` is a sketch that must cross the
  path's start, perpendicular to it. Path corners are rounded with `bend` (mm), which must fit.
- `loft`: sections in order; start them at matching corners (rectangles do) or the loft twists.
- `mirror`: a body mirror needs the plane on a face of the body (the halves must touch).

`EDGES`: `"all"`, `{"on": "+Z face"}`, `{"parallel": "Z"}`, `{"circular": true}`, or a list of
these (all must hold). `"feature"` in a pattern is the index of an earlier feature in the list.
Top-level `"material": "AISI 1020"` assigns a library material (mass, Simulation).

## Verified

`tests/test_partspec.py` builds each feature type and compares the volume with a value worked
out by hand (box, through and blind holes, mid-plane extrude, revolved cylinder and ring,
fillet on vertical edges, chamfer on the top edges, shell open at the top, linear and circular
patterns, four M5 Hole Wizard clearance holes, round and rectangular sweeps (Pappus), square and
round lofts (frustum), body and feature mirrors). All exact to 1e-6 except the round loft:
SolidWorks lofts two circles as a B-spline surface, 3.5e-5 below the exact cone.

## Order of work

Base solid first (largest extrude or revolve), then cuts and holes, then patterns, then
fillets and chamfers last (they consume edges other features need). One feature per step,
check after each when the shape is new to you.
