"""Assembly API smoke test: STEP import, new assembly, insert components, place them by transform.
Uses models/t02/plate.STEP from t02_basic_part.py."""
import math
import os

import swlib as s

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "models", "t03")
os.makedirs(OUT, exist_ok=True)

sw = s.connect()
ses = s.Session(sw)  # the user's open documents are never closed
ses.close_new()

# 1. STEP import -> part
step = os.path.abspath(os.path.join(ROOT, "models", "t02", "plate.STEP"))
part = s.import_step(sw, step)
print("imported", part.GetTitle(), "volume mm3", round(s.mass_props(part)["volume"] * 1e9, 1))
part_path = os.path.join(OUT, "plate_imported.SLDPRT")
print("save", part.SaveAs3(part_path, 0, s.SW_SAVE_SILENT))
ses.close_new()

# 2. Assembly with two instances, the second moved and rotated
asm = s.new_assembly(sw)
c1 = s.add_component(asm, part_path)
rot90z = (0, -1, 0, 1, 0, 0, 0, 0, 1)  # rows of a 3x3 rotation, 90 deg about Z
c2 = s.add_component(asm, part_path, rotation=rot90z, translation=(0.2, 0.0, 0.05))
for c in (c1, c2):
    xf = c.Transform2.ArrayData
    print(c.Name2, "origin m", [round(x, 4) for x in xf[9:12]], "rot", [round(x, 3) for x in xf[:9]])
mp = s.mass_props(asm)
print("assembly volume mm3", round(mp["volume"] * 1e9, 1), "(2x plate)")
print("save asm", asm.SaveAs3(os.path.join(OUT, "two_plates.SLDASM"), 0, s.SW_SAVE_SILENT))
