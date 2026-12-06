# Assemblies (`f360_asm.py`, `f360_mates.py`)

## Part by part

1. Every distinct body is its own `.SLDPRT`, modelled in its own coordinates.
2. A new assembly; each occurrence goes in with `swlib.add_component(asm, path, transform)`.
   `AddComponent5` alone puts the *bounding-box centre* at the given point, so the helper always
   sets `Transform2` afterwards. Nested occurrences: compose the transforms down the tree.
3. Check placement before mating: total volume and every component's centre of mass against the
   expected values (`f360_asm.py` does this; tolerance 0.01 cm on the centre of mass).
4. Fix exactly one component (the root body, or one per otherwise free group); float the rest
   and let mates hold them.

## Joints → mates

The mates are made between reference geometry that the script adds to each part file: planes
through the joint origin, an axis as a plane–plane intersection, a point as axis ∩ plane.

| joint | mates | free DOF left |
|---|---|---|
| rigid | 2 plane pairs coincident + side one's origin point on side two's third plane | 0 |
| revolute | axis collinear + one perpendicular plane pair | rotation |
| slider | 2 plane pairs | translation |
| cylindrical | axis collinear | rotation + translation |
| ball | point coincident | 3 rotations |

Rules learned the hard way:

- Joint frame axes: Z = primary, X = secondary, Y = tertiary. Make them orthonormal before
  using them (data frames are sometimes slightly skewed).
- Use the frame of **side one for both parts**, written in each part's own coordinates. The two
  sides' frames often differ by the joint offset or a flip; one frame makes every mate exactly
  satisfied at the assembled position.
- Set plane-mate alignment explicitly (aligned / anti-aligned from the world normals), never
  "closest": closest flips the moment a part has moved.
- Do not use a Lock mate for rigid joints: it records the *current* relative position, so it
  does not pull a moved part back.
- Do not repeat a constraint. Two coincident plane pairs already fix the rotation; a third pair
  repeats it, and when the copies differ by a hair SolidWorks calls it over-defined. In 21737
  the joint frame was tilted 5.9e-8 rad: `plane_point_normal` snapped it to an axis in one part
  (whose axes lined up with it) and not in the other. A point on a plane fixes the last
  translation without touching the rotation.
- `AddMate5` error 5 = over-defined. It still creates the mate and every later mate then also
  reports 5. Stop and report it; skipping the mate leaves the joint loose.
- In a batch, run each assembly in its own process and close what a killed or crashed run left
  open (`f360_asm_batch.py` does): a process closes only its own documents, and left-over parts
  keep their titles, so the next run's copies of the same parts fail to open (`OpenDoc6`
  error 65536). That, not the assemblies, was why batches lost assemblies that passed alone.

## The test that matters

Mates that are satisfied at the start prove nothing. `f360_mates.py` moves every free component
(rotation 3–8°, shift ±3 mm), rebuilds, and measures every joint's error: each must close again
to < 1e-5 m. Only then is the assembly reported OK.

## Results (Fusion 360 Gallery Assembly, 32 assemblies)

Last run 2026-12-06, one batch each, no reruns (`f360_asm_batch.py`, 300 s limit):

- Placement by transforms (`f360_asm.py`): 32 / 32 OK, every part's centre of mass within
  0.006 cm; slowest 79 s.
- Mates + perturbation test (`f360_mates.py`): 32 / 32 close again; slowest 114 s (22832,
  89 mates). 21737 passes since rigid joints use a point on a plane for the last constraint.
- Earlier batches lost 2–8 assemblies that passed when rerun alone, and hit the 180 s limit:
  mostly the left-over documents (see the rules above; reproduced: `OpenDoc6` 65536 after a
  failed run), once another client driving the same SolidWorks, not the assemblies.
