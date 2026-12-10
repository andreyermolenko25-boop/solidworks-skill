"""The engine assembly ENG_TURBOFAN.SLDASM.

  casing, stators, hot section   fixed
  LP and HP spools               revolute mates about the engine axis: each turns freely and
                                 on its own
  nozzle                         revolute about its swivel axis (engine Z through x = NOZ_PIVOT)
                                 with a limit angle mate of +-16 deg

    python assembly.py
"""
import os
import time

import enginelib as L
import asmlib as A
import engine as G

s = L.s
OUT = L.OUT
NAMES = ["ENG_case", "ENG_stators", "ENG_hot", "ENG_lp", "ENG_hp", "ENG_nozzle"]
NOZZLE_LIMIT = 16.0


def part(name):
    return os.path.join(OUT, name + ".SLDPRT")


def fix_component(asm, comp):
    asm.ClearSelection2(True)
    comp.Select4(False, s.NOTHING, False)
    asm.FixComponent()
    asm.ClearSelection2(True)


def build_engine(sw):
    piv = G.E(G.NOZ_PIVOT)
    for n in NAMES:
        extra = {"SWIVEL": ("X", piv, 1)} if n in ("ENG_case", "ENG_nozzle") else None
        A.ensure_axes(sw, part(n), extra=extra)
    asm = s.new_assembly(sw)
    comps = {n: s.add_component(asm, part(n)) for n in NAMES}
    for n in ("ENG_case", "ENG_stators", "ENG_hot"):
        fix_component(asm, comps[n])
    planes = s.ref_planes(comps["ENG_case"].GetModelDoc2())   # Front, Top, Right
    case = comps["ENG_case"]
    for n in ("ENG_lp", "ENG_hp"):   # spools: engine axis + the Right plane (x = 0)
        A.revolute(asm, comps[n], "Axis_X", planes[2], "Axis_X", planes[2], parent=case)
    # nozzle: swivel axis (Z through the pivot), Front planes together. Limit +-16 deg: the
    # nozzle's Top plane against an assembly plane through the swivel axis turned 45 deg about
    # it, so the angle reads 45 at neutral and 29..61 covers -16..+16. Top against Top (0,
    # limit 0..16) would be unsigned: neutral would sit on the lower limit and on the kink of
    # |turn|, where +16 and -16 read the same.
    noz = comps["ENG_nozzle"]
    A.revolute(asm, noz, "SWIVEL", planes[0], "SWIVEL", planes[0], parent=case)
    ng = A.apply(A.rot_axis((0, 0, 1), 45.0), (0, 1, 0))
    ref45 = A.Ground(asm, "N").plane((piv, 0, 0), ng)
    A.mate(asm, (noz, planes[1]), (None, ref45), A.MATE_ANGLE, A.ALIGN_ALIGNED,
           angle=45.0, lo=45.0 - NOZZLE_LIMIT, hi=45.0 + NOZZLE_LIMIT)
    asm.EditRebuild3()
    return asm


def save_asm(sw, asm, name):
    path = os.path.join(OUT, name + ".SLDASM")
    asm.EditRebuild3()
    err = asm.SaveAs3(path, 0, s.SW_SAVE_SILENT)
    if err != 0:
        raise RuntimeError(f"save {name}: {err}")
    return path


def main():
    sw = s.connect()
    ses = s.Session(sw)
    try:
        t = time.time()
        asm = build_engine(sw)
        print("engine assembly", save_asm(sw, asm, "ENG_TURBOFAN"), f"{time.time() - t:.0f} s")
    finally:
        ses.close_new()


if __name__ == "__main__":
    main()
