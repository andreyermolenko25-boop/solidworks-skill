"""Checks and pictures for the engine assembly ENG_TURBOFAN.SLDASM.

- interference between all parts (touching does not count);
- the LP spool set to +37 deg and then the HP spool to -23 deg (component transform, rebuild):
  each keeps its angle and stays on the axis, and turning the LP spool leaves the HP spool;
- the limit angle mate of the nozzle (type, components, nominal / minimum / maximum);
- the nozzle dragged +10 deg must get there, dragged +30 / -30 deg must stop at +16 / -16;
- pictures of the assembly.

Limits are tested with the assembly's drag operator (IAssemblyDoc.GetDragOperator), which
solves the mates at every step like a drag in the UI. Setting Component2.Transform2 and
rebuilding does not test a limit: the rebuild puts the part back at the limit mate's stored
(nominal) angle. For a free revolute (the spools) there is no stored angle, so a transform is
kept.

    python check.py            prints the results as JSON
"""
import json
import math
import os
import time

import enginelib as L
import asmlib as A
import engine as G
from assembly import NOZZLE_LIMIT

s = L.s
import asm_check  # noqa: E402  (skills/solidworks/scripts, on the path through enginelib)

PIC = os.path.join(L.HERE, "pictures")
MM = 0.001


def open_asm(sw, name):
    doc = s.ensure_loaded(sw, os.path.join(L.OUT, name + ".SLDASM"))
    s._activate(sw, doc)
    return doc


def comps(asm):
    return {c.Name2: c for c in asm.GetComponents(True)}


def turn(sw, comp, axis, pivot_mm, deg):
    """Rotate a component about a world axis through a point (mm), by setting its transform."""
    a = comp.Transform2.ArrayData
    rows = [list(a[0:3]), list(a[3:6]), list(a[6:9])]   # images of the local axes
    t = list(a[9:12])
    R = A.rot_axis(axis, deg)
    rows = [list(A.apply(R, r)) for r in rows]
    p = [x * MM for x in pivot_mm]
    t = [p[i] + A.apply(R, [t[k] - p[k] for k in range(3)])[i] for i in range(3)]
    comp.Transform2 = s.make_transform(sw, tuple(v for r in rows for v in r), tuple(t))


def angle_about(comp, ref_rows, axis):
    """Rotation of the component's frame relative to ref_rows about axis (degrees)."""
    a = comp.Transform2.ArrayData
    rows = [a[0:3], a[3:6], a[6:9]]
    # pick a local axis not along the rotation axis and measure its turn in the plane
    for k in range(3):
        if abs(A.dot(ref_rows[k], A.norm(axis))) < 0.9:
            u, v = ref_rows[k], rows[k]
            break
    n = A.norm(axis)
    cr = A.cross(u, v)
    return math.degrees(math.atan2(A.dot(cr, n), A.dot(u, v)))


def drag_turn(sw, asm, comp, axis, pivot_mm, deg, step=0.5):
    """Turn a component about a world axis through a point (mm) the way a user drags it: the
    drag operator solves all mates, limit mates included, at every step. Relative steps of at
    most `step` deg; with IsDragSpecific a step the mates do not allow is refused and the part
    stays where it was. Returns (steps accepted, steps refused)."""
    if abs(deg) < 1e-6:
        return 0, 0
    mu = sw.GetMathUtility()
    n = max(1, int(math.ceil(abs(deg) / step - 1e-9)))
    x = mu.CreateTransformRotateAxis(mu.CreatePoint(s.darr([v * MM for v in pivot_mm])),
                                     mu.CreateVector(s.darr(A.norm(axis))), math.radians(deg / n))
    op = asm.GetDragOperator()
    if op is None or not op.AddComponent(comp, False):
        raise RuntimeError(f"drag operator: cannot add {comp.Name2}")
    op.CollisionDetectionEnabled = False
    op.DynamicClearanceEnabled = False
    op.TransformType = 1             # axial rotation
    op.DragMode = 2                  # relaxation, as in the API help example
    op.UseAbsoluteTransform = False  # every Drag() is one relative step
    op.IsDragSpecific = True         # refuse a forbidden step instead of a partial move
    if not op.BeginDrag():
        raise RuntimeError("BeginDrag failed")
    ok = bad = 0
    try:
        for _ in range(n):
            if op.Drag(x):
                ok += 1
            else:
                bad += 1
    finally:
        op.EndDrag()
    return ok, bad


def limit_test(sw, asm, name, axis, piv, tries, expect):
    """Drag a component by each angle in tries (deg about axis through piv, model mm) from its
    neutral position; it must end at the try clamped to expect = (lowest, highest) turn. The
    part is dragged back after each try and the assembly rebuilt at the end."""
    c = comps(asm)[name]
    ref = [c.Transform2.ArrayData[3 * k:3 * k + 3] for k in range(3)]
    got = {}
    for deg in tries:
        ok, bad = drag_turn(sw, asm, comps(asm)[name], axis, piv, deg)
        a = angle_about(comps(asm)[name], ref, axis)
        want = min(max(deg, expect[0]), expect[1])
        drag_turn(sw, asm, comps(asm)[name], axis, piv, -a)
        back = angle_about(comps(asm)[name], ref, axis)
        got[str(deg)] = {"deg": round(a, 2), "want": want, "ok": abs(a - want) < 0.6,
                         "steps_ok_refused": [ok, bad], "back_deg": round(back, 2)}
    asm.EditRebuild3()
    got["after_rebuild_deg"] = round(angle_about(comps(asm)[name], ref, axis), 2)
    return got


def limit_mates(asm):
    """Mate type names in the assembly (counts) and every limit angle mate: feature and type
    name, the components it joins, nominal / minimum / maximum angle (deg) from
    IAngleMateFeatureData (IsAdvancedMate marks a limit mate)."""
    types, out = {}, []
    for f in A.mate_features(asm):
        t = f.GetTypeName2()
        types[t] = types.get(t, 0) + 1
        try:
            d = f.GetDefinition()
            if d is None or not d.IsAdvancedMate:
                continue
            ang, lo, hi = (math.degrees(v) for v in (d.Angle, d.MinimumAngle, d.MaximumAngle))
        except Exception:  # noqa: BLE001 - not an angle mate: no IsAdvancedMate / angles
            continue
        m = f.GetSpecificFeature2()
        names = []
        for i in range(m.GetMateEntityCount()):
            rc = m.MateEntity(i).ReferenceComponent
            names.append(rc.Name2 if rc is not None else "")
        out.append({"feature": f.Name, "type": t, "components": names,
                    "angle_deg": round(ang, 3), "min_deg": round(lo, 3), "max_deg": round(hi, 3)})
    return {"types": types, "limit_angle_mates": out}


def pictures(doc, stem, views=("*Isometric", "*Front", "*Top", "*Right", "*Trimetric")):
    os.makedirs(PIC, exist_ok=True)
    done = []
    for v in views:
        path = os.path.join(PIC, f"{stem}_{v.strip('*').lower()}.png")
        if L.picture(doc, path, v):
            done.append(os.path.basename(path))
    return done


def check_engine(sw):
    asm = open_asm(sw, "ENG_TURBOFAN")
    out = {"interference": asm_check.interference(asm)}
    cs = comps(asm)
    find = lambda stem: next(c for n, c in cs.items() if n.startswith(stem))
    # spools: set the LP spool to +37 deg, then the HP spool to -23 deg (component transform,
    # rebuild); each must keep its own angle and stay on the axis, and turning one must not
    # move the other
    names = {stem: find(stem).Name2 for stem in ("ENG_lp", "ENG_hp")}
    refs = {stem: [comps(asm)[n].Transform2.ArrayData[3 * k:3 * k + 3] for k in range(3)]
            for stem, n in names.items()}
    ang = lambda stem: round(angle_about(comps(asm)[names[stem]], refs[stem], (1, 0, 0)), 3)
    turn(sw, comps(asm)[names["ENG_lp"]], (1, 0, 0), (0, 0, 0), 37.0)
    asm.EditRebuild3()
    hp_after_lp = ang("ENG_hp")
    turn(sw, comps(asm)[names["ENG_hp"]], (1, 0, 0), (0, 0, 0), -23.0)
    asm.EditRebuild3()
    for stem in names:
        out[stem] = {"turned_deg": ang(stem),
                     "origin_mm": [round(v, 6) for v in A.comp_origin(comps(asm)[names[stem]])]}
    out["ENG_hp"]["after_lp_turn_deg"] = hp_after_lp
    out["limit_mates"] = limit_mates(asm)
    piv = (G.E(G.NOZ_PIVOT), 0, 0)   # swivel axis: engine Z through x = NOZ_PIVOT (model mm)
    out["nozzle_limit"] = limit_test(sw, asm, find("ENG_nozzle").Name2, (0, 0, 1), piv,
                                     (10.0, 30.0, -30.0), (-NOZZLE_LIMIT, NOZZLE_LIMIT))
    out["pictures"] = pictures(asm, "engine")
    return out


def main():
    sw = s.connect()
    ses = s.Session(sw)
    t = time.time()
    try:
        res = check_engine(sw)
    finally:
        ses.close_new()
    res["seconds"] = round(time.time() - t)
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
