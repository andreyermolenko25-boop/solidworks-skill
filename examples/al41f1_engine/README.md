# AL-41F1 turbofan at 1:20, built by the skill

A worked example of the skill: a display model of the Saturn AL-41F1 ("izdeliye 117"), the
afterburning turbofan of the Su-57, with spools that turn and a thrust-vectoring nozzle that
swivels to its limit. Every part and the assembly are built by the scripts in this folder
through the SOLIDWORKS API; nothing was drawn by hand.

![The engine assembly, quarter cut away](pictures/engine_isometric.png)

It is a **scale model from open data**, not engineering data. The published numbers below fix
the size and the layout: 4990 mm from the inlet face to the nozzle exit (the nose bullet stands
60 mm ahead of the inlet face), 1188 mm over the gearbox against the published 1180 mm.
Everything inside (stage positions, blade counts, chords, radii) is an engineering estimate on
the standard two-spool low-bypass turbofan layout.

## Parts

| Part | What it is | Moves |
|---|---|---|
| `ENG_case` | casing with a quarter cut away, front frame with nose bullet and 23 inlet guide vanes, 4 fan stator rows, splitter and 12 bypass struts, stiffening rings, accessory gearbox, spherical socket for the nozzle | fixed |
| `ENG_stators` | 9 HP-compressor stator rows on their shroud rings and the core casing | fixed |
| `ENG_hot` | diffuser, annular combustor with 24 injectors, turbine guide vanes, turbine casing and rear frame, exhaust cone, afterburner liner, flame holders, spray-bar ring | fixed |
| `ENG_lp` | low-pressure spool: 4 fan stages, shaft, 1 LP turbine stage with tip shroud | turns about the engine axis |
| `ENG_hp` | high-pressure spool: 9 compressor stages on a drum, 1 HP turbine stage | turns about the engine axis, on its own |
| `ENG_nozzle` | swivel ball, 16 convergent and 16 divergent flaps, throat ring, outer fairing flaps | swivels ±16° about its swivel axis |

Each part is one solid body. A blade row is one lofted blade patterned round the axis, about
1,600 blades and vanes in all. Sections are airfoils (NACA four-digit thickness, parabolic
camber). Rotor blades are twisted by the free-vortex law tan β(r) = (r / r_hub) tan β_hub
(three sections); stator vanes change stagger linearly from hub to tip; struts are straight.

## Assembly and mates

`ENG_AL41F1.SLDASM`: case, stators and hot section fixed; each spool on a revolute (axis
coincident + plane coincident), so it turns freely; the nozzle on a revolute about its swivel
axis plus a **limit angle mate**. The limit mate measures the nozzle's Top plane against an
assembly plane through the swivel axis turned 45° about it: the angle reads 45° at neutral and
29°…61° covers −16°…+16°. Measured against a plane at 0° the mate would be ambiguous (an angle
between planes has no sign, so +16° and −16° read the same).

## Checks (last run)

| Check | Result |
|---|---|
| Each part one solid body | 6 / 6 |
| Interference between the six parts (touching not counted) | none |
| LP spool set to +37° (component transform), rebuilt | stays at +37.0°, origin on the axis (0, 0, 0); the HP spool does not move (0.0°) |
| HP spool then set to −23°, rebuilt | stays at −23.0°, origin on the axis; the LP spool stays at +37.0° |
| Nozzle limit mate | `MateLimitPlanarAngleDim`, 45° nominal, 29°…61° |
| Nozzle dragged +10° | +10.0° |
| Nozzle dragged +30° | stops at +16.0° (32 steps taken, 28 refused) |
| Nozzle dragged −30° | stops at −16.0° (32 steps taken, 28 refused) |
| Back to neutral, rebuilt | 0.0° |

| Part | Volume (model, cm³) | Box (model, mm) |
|---|---|---|
| `ENG_case` | 28.89 | 209.3 × 55.3 × 53.0 (with the gearbox) |
| `ENG_stators` | 2.09 | 39.3 × Ø31.2 |
| `ENG_hot` | 13.30 | 110.5 × Ø46.8 |
| `ENG_lp` | 19.99 | 114.7 × Ø46.6 |
| `ENG_hp` | 16.14 | 68.0 × Ø34.5 |
| `ENG_nozzle` | 5.38 | 45.0 × Ø49.0 |

The limit is tested by dragging, the way a user does it: `IAssemblyDoc.GetDragOperator()` solves
the mates at every step. Setting a component's transform and rebuilding does not test a limit,
because the rebuild puts the part back at the mate's stored angle.

## Run it

SOLIDWORKS running, from this folder:

    python engine.py      # the six parts, each in its own process, plus a picture of each
    python assembly.py    # ENG_AL41F1.SLDASM with its mates
    python check.py       # interference, spools, nozzle limit, pictures (JSON on stdout)

Parts and the assembly go to `models/` (not in git). On a laptop with SOLIDWORKS 2025 SP2
Student Edition the parts took 24 minutes (the bladed parts are the slow ones: each blade row
is a loft and a circular pattern), the assembly 4.5 minutes, the checks 36 seconds.

## Published data used

| What | Value | Source |
|---|---|---|
| Length | 4990 mm | [ru.wikipedia AL-41F1](https://ru.wikipedia.org/wiki/АЛ-41Ф1) |
| Fan (inlet) diameter | 932 mm | [en.wikipedia Saturn AL-31](https://en.wikipedia.org/wiki/Saturn_AL-31) |
| Maximum diameter (with accessories) | 1180 mm | ru.wikipedia AL-41F1 |
| Stages | 4-stage fan, 9-stage HP compressor, 1 + 1 turbine stages, afterburner | ru / en.wikipedia |
| Nozzle | axisymmetric, vectoring ±16° (all-aspect on the real engine; the model swivels in one plane) | ru.wikipedia AL-41F1 |
| Layout | generic two-spool low-bypass turbofan | [File:Turbofan operation lbp.svg](https://commons.wikimedia.org/wiki/File:Turbofan_operation_lbp.svg), K. Aainsqatsi, CC BY-SA 4.0 |

No free cutaway drawing of the AL-31F / AL-41F1 exists on Wikimedia Commons, so the inside is the
generic layout sized to these numbers.

## Files

| File | |
|---|---|
| `engine.py` | the six parts (dimensions in full-size mm, `E()` applies 1:20) |
| `enginelib.py` | sketches, revolves, lofts, patterns, airfoils, pictures, part runner |
| `asmlib.py` | assembly references, revolute and limit angle mates |
| `assembly.py` | the engine assembly |
| `check.py` | interference, spool and nozzle checks, pictures |
| `pictures/` | pictures from the last run: the assembly from five views (`engine_*.png`) and each part (`part_*.png`) |
