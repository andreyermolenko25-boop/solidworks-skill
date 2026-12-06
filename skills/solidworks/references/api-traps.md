# SolidWorks API traps (Python + pywin32, SOLIDWORKS 2025)

Each was hit for real and is handled in `scripts/swlib.py` or the script named.

| Symptom | Cause | Fix |
|---|---|---|
| `'str' object is not callable`, or an action happens when you only read a name | pywin32 late binding property-gets unknown names; SolidWorks runs zero-argument *methods* on a property get | `swlib.Com` proxy: knows methods vs properties from `sldworks.tlb` (`sw_members.json`) |
| `Type mismatch` on `Save3`, `AddMate5`, `GetErrorCode2`, `Get6`, `ActivateDoc3`, `OpenDoc6` | output (ByRef) arguments | `swlib.typed(obj, "IModelDoc2")` etc. (gen_py, made from the tlb file) |
| `Type mismatch` passing `None` | a null object must be `VT_DISPATCH` | pass `swlib.NOTHING` |
| `CreateLine` / `CreatePoint` return None; circles land on the Front plane | the first `InsertSketch` in a `NewDocument` part is swallowed | `swlib.new_part` warms up; `open_sketch` checks `ActiveSketch` and retries |
| Extrude returns None | the sketch must be selected after closing it | `swlib.close_sketch_and_select` |
| Cut goes the wrong way | a cut's default direction is against the sketch normal | invert `reverse` for cuts |
| Three-point `InsertRefPlane` returns None; a 3D-sketch line exactly along Z fails | API quirks | axis-aligned offset planes; for other normals a 3D line + perpendicular plane (`plane_point_normal`) |
| Bounding box too large | `GetPartBox` counts sketches and planes | `swlib.part_box` (body boxes) |
| STEP opens as an assembly | neutral-import mapping preference | `swlib.import_step` sets pref 579 = 2 (multibody part) and restores it |
| Component lands off by half its size | `AddComponent5` places the bounding-box centre | always set `Transform2` (`swlib.add_component`) |
| `AddComponent5` returns None | file not loaded / relative path | absolute path, `ensure_loaded`, re-activate the assembly |
| Script hangs, SolidWorks "responding" | a modal dialog (e.g. "Modify" from `AddDimension2`) | turn off `swInputDimValOnCreate` (application toggle 10, `sw.SetUserPreferenceToggle`, not the document's); find dialogs with `EnumWindows` (class `#32770`) and close with `WM_COMMAND IDOK` |
| SolidWorks crashed re-importing a STEP it had imported before | unknown (access violation in mfc140u) | import once, cache the `.SLDPRT`, copy the cache |
| Killing a script's shell closed SolidWorks | SolidWorks was started as a child of that shell | start it on its own (`Start-Process` in a command that ends) |
| A Lock mate does not pull a moved part back | Lock records the current relative position | use two coincident plane pairs and a point on a plane for rigid joints |
| One plane mate reported over-defined, then every later mate too (assembly 21737) | a third plane pair repeated the rotation two pairs had fixed, and the copies differed by 5.9e-8 rad: `plane_point_normal` snaps a normal within 1e-9 of an axis in one part and not in another | never repeat a constraint: rigid = 2 plane pairs + a point on a plane; if error 5 still comes, stop and report, do not skip the mate |
| `OpenDoc6` returns error 65536 for a part that exists | a document with the same title is open: left by a run that was killed or crashed (a process closes only its own documents) | close left-over documents between batch runs (`f360_asm_batch.py`); close in `finally`, not only on success |
| `FeatureLinearPattern5` / `FeatureCircularPattern5` return None, selection looks right | `InsertAxis2` leaves the new axis selected with mark 0; selecting it again (append) does not change the mark | make reference geometry first, then `ClearSelection2`, then select with marks (axis 1, seed feature 4) |
| Chamfer feature made, volume unchanged | `InsertFeatureChamfer` type 16 | type 1 (angle–distance, 45°) |
| Mass equals volume (density 1) though a material is assigned | `Extension.CreateMassProperty` (version 1) ignores the material | `CreateMassProperty2` (`swlib.mass_props`) |
| Simulation `CreateMesh` keeps SolidWorks busy for 20+ minutes, no dialog | element size is in the model's length unit; metres on a mm part = tiny elements | convert with the document's `swUnitsLinear` (pref 47) |
| Locked screen during a long batch | windows work stalls; more crashes | keep the PC awake and unlocked for batches |
| "The object invoked has disconnected from its clients" at random, even on a plain box | another script was driving the same SolidWorks and closing documents | one client at a time; `swlib.Session` closes only its own documents; `last_feature` restarts a walk that hits a disconnected object |
| Hole Wizard hole ~0.04 mm off the asked point | `HoleWizard5` drills where the face was picked | edit its position sketch and set the point's coordinates (`partspec.wizard`) |
| Hole Wizard through-all plain hole fails, or a tapped hole cuts garbage | Value1..12 | plain hole: unused values 0; tapped: -1 with cosmetic-thread value 1 (`partspec._wizard_values`) |
| A "4×" put on a hole dimension in a drawing shows up in the part (and the part gets saved) | dimensions inserted from the model share their text with the part | never edit a model dimension's text from a drawing; make holes with the Hole Wizard and use SolidWorks' hole callout (`AddHoleCallout2`), which counts the holes itself (`drawing.hole_callouts`) |
| `Annotation.Select3` on a model dimension in a drawing returns False | it does not pick inserted model dimensions | `SelectByID2("D1@Sketch4@<model>@<view>", "DIMENSION", …)` |
| Drawing-only dimensions and hole callouts are grey; drawing-only dimensions show "6.6" on an ISO drawing | driven items have their own colour; drawing-only dimensions ignore the separator option (hole callouts and model dimensions follow it) | `Annotation.Color = 0`; prefer model dimensions and hole callouts |
| Hole Wizard holes come into the drawing unlocated | `InsertModelAnnotations3` leaves the position-sketch dimensions out | add `swInsertHoleWizardLocationDimensions` (131072) to the types; `partspec.wizard` dimensions the points from the sketch origin |
| SolidWorks "Not Responding" at the start of a run, CPU busy, COM calls hang | the PC locked during the run | keep it awake; end and restart SolidWorks (unsaved work is lost: ask first) |
