---
name: solidworks
description: Drive SOLIDWORKS (2025, Windows) from Python over its COM API to model parts feature by feature, assemble them with real mates, make norm-checked technical drawings (ISO, PN-EN ISO, ASME) with a signed title block, export STEP/STL/PDF/DXF, check interference and bills of materials, and run mass-property and Simulation checks. Use when the user wants something built, assembled, drawn, weighed or load-checked in SolidWorks, including from a photo or a dimensioned drawing.
---

# SolidWorks

Everything here was run and checked on SOLIDWORKS 2025 SP2 (Student Edition) with Python 3 +
pywin32. Scripts live in `scripts/`; read `references/` for the part you are doing.

## Before anything

1. SolidWorks must already be running. Connect with `swlib.connect()`. **Never start a second
   instance** (no `open_application`, no launching the exe while one runs). On a new machine,
   run `python scripts/selftest.py` first: it checks templates and builds small parts against
   hand calculations.
2. **Never close the user's documents.** Never call `CloseAllDocuments`. Start with
   `ses = swlib.Session(sw)` and end with `ses.close_new()`: it closes only documents this
   process made or opened (and what they reference), even with another script in the same
   SolidWorks. Close single documents with `sw.CloseDoc(doc.GetTitle())` on ones you made.
3. Use `swlib.Com` objects (what `connect()` returns): late binding otherwise *runs* zero-argument
   methods when you only read a name. Methods with output arguments (`Save3`, `AddMate5`,
   `SaveAs3` on the extension, `Get6`…) go through `swlib.typed(obj, "IInterface")`.
4. Before a drawing: ask the user which norm (ISO / PN-EN ISO / ASME) and keep it for the whole job
   (`references/drawings-and-norms.md`).
5. For long runs, keep the PC from locking and run each model in its own process with a timeout
   (`f360_asm_batch.py` shows how); a modal dialog in SolidWorks blocks the API silently.

## Build a part — feature by feature, never all at once

Write the part as a spec (`references/partspec.md`) and build it with `partspec.py`:
sketch on a plane or a face → extrude / revolve / hole → fillet / chamfer / shell → patterns,
plus ISO Hole Wizard holes (clearance, counterbore, countersink, tapped), sweeps, lofts and
mirrors.
Each step is one SolidWorks feature, named, so the tree reads like the design intent and a
failing step is obvious. Check volume, area and bounding box after building
(`swlib.mass_props`, `swlib.part_box`).

- From a **dimensioned drawing**: read every dimension into the spec, keep the drawing's datum
  as the sketch origin, build, then compare the part's overall sizes with the drawing.
- From a **photo** (no dimensions): ask for one real dimension **of a named feature of one
  part** (not the size of the whole picture); measure ratios along the image's axes (an
  isometric view keeps one scale on all three axes), write the spec, build, and show the user
  the result with the assumed sizes listed so they can correct them. Thin features (thickness,
  small steps) are the least reliable: ask for them.
- Undimensioned sizes on a drawing: measure them on the image at the sheet scale; say which
  depths (blind / through) you assumed when there are no hidden lines.
  `references/photo-and-drawing-to-model.md` has the measuring rules and the exam results.

## Assemble — part by part, with mates

Each part is its own `.SLDPRT`; insert with `swlib.add_component` (it always sets the exact
transform: `AddComponent5` alone puts the *bounding-box centre* at the point). Then mate:
`f360_mates.py` turns joints into SolidWorks mates through reference planes/axes/points it adds
to the parts (rigid = 3 plane pairs, revolute = axis + plane, slider = 2 planes, cylindrical =
axis, ball = point). Test mates by moving every free part and rebuilding: each joint must close
again (`references/assemblies.md`).

## Export and assembly checks

`export.export(sw, doc, "out.step")` writes STEP, IGES, Parasolid, STL, 3MF, DXF, DWG (and PDF
from a drawing) and fails unless the file really appeared; STL keeps the model's coordinates.
`asm_check.interference(asm)` lists overlapping components with the overlap volume (touching is
fine); `asm_check.bom(asm)` counts components by file with their mass. Report both for any
assembly you hand over.

## Drawing, title block, signatures

`drawing.py <part> <norm> fields.json --pdf` then `check_drawing.py <drawing>`; do not hand over a
drawing that fails a check, and **look at the `.PNG` it writes** before handing it over (the
checker cannot judge whether dimensioning is complete or readable). Ask the user for the names
of creator / checker / approver; never invent them. For a good drawing, put hole-sketch origins
on a real edge or corner of the part, so dimensions run from a visible datum, and make holes
with the Hole Wizard: the drawing then uses SolidWorks' own hole callout ("4 x ⌀6,6 THRU ALL").
Let SolidWorks make what it can (views, model dimensions, hole callouts); never edit a model
dimension's text from a drawing, it changes the part.

## Mass and strength

`swlib.mass_props(doc)` (set a material first; it uses `CreateMassProperty2`, version 1 ignores
the material). `sim_beam.py` runs a static study through the
Simulation add-in and is checked against beam theory; reuse `run_static()` for real parts and
report the factor of safety with the load case stated (`references/simulation.md`).

## Show what each agent does

`scripts/overlay/agent_overlay.py` draws a coloured, labelled cursor per agent over the screen
(click-through, never moves the real mouse). Agents call
`Cursor("Agent 1").to_model(sw, doc, xyz, "Extrude 10 mm")` before each step (labels can be
in any language).

## Hard-won traps (read `references/api-traps.md`)

- The first `InsertSketch` in a new part is swallowed: `swlib.new_part` burns it.
- A cut goes against the sketch normal by default; a boss goes along it.
- `GetPartBox` counts sketches and planes: use body boxes (`swlib.part_box`).
- Patterns: make reference axes *before* clearing the selection, then select with marks.
- Simulation mesh size is in the model's length unit, not metres.
- Drawings: SolidWorks re-scales the sheet when the first view goes in; sheet sketch geometry is
  multiplied by the sheet scale; `View.Position` is the model origin, not the view centre.
- `swInputDimValOnCreate` is an application setting: if on, `AddDimension2` opens a modal box and
  the script hangs; `partspec.build` switches it off and back.
