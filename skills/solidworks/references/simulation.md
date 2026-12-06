# Mass and strength (`swlib.mass_props`, `sim_beam.py`)

## Mass

Assign a library material (`"material": "AISI 1020"` in a part spec, or
`doc.SetMaterialPropertyName2("", "SOLIDWORKS Materials.sldmat", name)`), rebuild, then
`swlib.mass_props(doc)` → volume (m³), area (m²), centre of mass (m), mass (kg), density.
It uses `Extension.CreateMassProperty2`: version 1 ignores the material (density 1, mass =
volume) and silently gives wrong masses.

## Static study (SolidWorks Simulation add-in)

`sim_beam.run_static(sw, doc, fixed_faces, load_faces, force_N, mesh_mm=None)`:

1. `simulation(sw)` loads the add-in if needed and returns `ICosmosWorks` (typed from
   `cosworks.tlb`; late binding is not enough here).
2. `CreateNewStudy3(name, 0 static, 0 solid mesh)`.
3. `AddRestraint(0 fixed, faces)`; `AddForce3(normal, …, total force, faces)` — the force is the
   **total**, spread over the faces.
4. Mesh: high quality (second-order elements). Default size = a quarter of the thinnest box
   side. `CreateMesh` takes the size in the **model's length unit**, not metres: passing 0.0025
   on a mm part asked for 0.0025 mm elements and SolidWorks meshed for over 20 minutes (no dialog,
   just busy). `GetDefaultElementSizeAndTolerance` cannot be called from Python (Type mismatch on
   its output doubles).
5. `RunAnalysis`, then results. `GetMinMaxStress(component, 0 nodal, step 1, None, units, 0)`
   returns `([node_min, min, node_max, max], err)`; units 0 = N/m², 3 = N/mm².
   `GetMinMaxDisplacement(…, 2 = metres)`, `GetMinMaxFactorOfSafety`.

Always run it in its own process with a time limit; if SolidWorks stays busy, kill and restart it.

## Verified against beam theory

Cantilever 200 × 20 × 10 mm, AISI 1020, fixed end face, 100 N spread over the top face:

| | SolidWorks | theory | difference |
|---|---|---|---|
| tip deflection | 0.2982 mm | F L³ / 8EI = 0.300 mm | 0.6 % |
| max von Mises (root) | 30.24 MPa | 3FL / bh² = 30.0 MPa | 0.8 % |
| mass | 0.316 kg | 7900 · 40 000 mm³ = 0.316 kg | 0 |
| min factor of safety | 11.6 | 351.6 MPa yield / 30.2 | consistent |

The peak stress at a fixed face is a singularity (it grows as the mesh gets finer), so compare
it with theory loosely and judge strength a little away from the clamp.

## Reporting to the user

State the load case (where it is fixed, where and how much force), the material, the mesh size,
then max stress, max displacement and the minimum factor of safety. A factor of safety below
about 1.5–2 for static loads is a warning; say what was not modelled (fatigue, contact, welds).

## Flow

SOLIDWORKS Flow Simulation is installed with this licence but not driven from scripts yet.
