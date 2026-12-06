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
| rigid | 3 plane pairs coincident | 0 |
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
- `AddMate5` error 5 = over-defined. It still creates the mate and every later mate then also
  reports 5. Stop and report it; skipping the mate left the joint loose (assembly 21737,
  unsolved).

## The test that matters

Mates that are satisfied at the start prove nothing. `f360_mates.py` moves every free component
(rotation 3–8°, shift ±3 mm), rebuilds, and measures every joint's error: each must close again
to < 1e-5 m. Only then is the assembly reported OK.

## Results (Fusion 360 Gallery Assembly, 32 assemblies)

Last run 2026-12-06, after the TwoSides extrude fix:

- Placement by transforms (`f360_asm.py`): 32 / 32 OK, every part's centre of mass within
  0.006 cm. In the batch 30 passed; 21737 (file-open error) and 22832 (over the 180 s limit)
  passed when rerun alone. Before the fix it was 29 / 32.
- Mates + perturbation test (`f360_mates.py`): 31 / 32 close again; 21737 is the over-defined
  case above. In the batch 25 passed; 6 were lost to a SolidWorks disconnect or the 180 s limit
  and all 6 passed when rerun alone. Big assemblies (40+ mates) need a longer limit.
