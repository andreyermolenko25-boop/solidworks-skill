"""Rebuild a Fusion 360 Gallery *assembly* in SolidWorks, part by part, and check it.

Each body (STEP, in its component's coordinates) becomes its own SolidWorks part file; every
occurrence is then inserted into a new assembly at its world transform (nested occurrence
transforms composed down the tree). Checks: total volume, and each part's centre of mass
against the reference values in assembly.json.

Usage: python f360_asm.py <assembly_dir> [--keep-open]
Units in the JSON are cm; SolidWorks uses m.
"""
import json
import os
import sys

import swlib as s

CM = 0.01
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "models", "f360asm")


def vec(d):
    return (d["x"], d["y"], d["z"])


class Xf:
    """Rigid transform: world = o + R^T-style basis (x_axis, y_axis, z_axis are images of e1..e3)."""

    def __init__(self, axes=((1, 0, 0), (0, 1, 0), (0, 0, 1)), origin=(0, 0, 0)):
        self.axes = tuple(tuple(a) for a in axes)
        self.o = tuple(origin)

    @classmethod
    def from_json(cls, t):
        return cls((vec(t["x_axis"]), vec(t["y_axis"]), vec(t["z_axis"])), vec(t["origin"]))

    def apply(self, p):
        return tuple(self.o[i] + sum(p[k] * self.axes[k][i] for k in range(3)) for i in range(3))

    def then(self, parent):
        """This transform followed by `parent` (child local -> parent -> world)."""
        axes = tuple(tuple(sum(a[k] * parent.axes[k][i] for k in range(3)) for i in range(3))
                     for a in self.axes)
        return Xf(axes, parent.apply(self.o))


def walk(tree, occs, parent=Xf(), out=None):
    """Yield (occurrence_uuid, world Xf) for every occurrence in the designer's tree."""
    out = [] if out is None else out
    for uuid, children in tree.items():
        occ = occs.get(uuid)
        xf = Xf.from_json(occ["transform"]).then(parent) if occ else parent
        if occ:
            out.append((uuid, xf))
        walk(children, occs, xf, out)
    return out


def body_parts(sw, adir, body_ids, cache):
    """STEP -> SLDPRT once per body. Returns {body_id: path}."""
    os.makedirs(cache, exist_ok=True)
    paths = {}
    for bid in body_ids:
        dst = os.path.abspath(os.path.join(cache, bid + ".SLDPRT"))
        if not os.path.exists(dst):
            part = s.import_step(sw, os.path.abspath(os.path.join(adir, bid + ".step")))
            part.SaveAs3(dst, 0, s.SW_SAVE_SILENT)
            sw.CloseDoc(part.GetTitle())
        paths[bid] = dst
    return paths


def build(sw, adir, log=print, parts_dir=None, prepare=None, suffix=""):
    """prepare(sw, paths, placed), if given, runs after the part files exist and before the
    assembly is made (f360_mates.py adds joint reference geometry there).
    placed / comps_sw items: (body_id, Xf, label, occurrence_uuid or None for root[, component])."""
    data = json.load(open(os.path.join(adir, "assembly.json"), encoding="utf-8"))
    occs, comps = data["occurrences"], data["components"]
    placed = []  # (body_id, Xf, label)
    # Bodies hang off occurrences (occ["bodies"]: {body_id: {is_visible}}) and off the root.
    for bid, info in (data["root"].get("bodies") or {}).items():
        if info.get("is_visible", True):
            placed.append((bid, Xf(), "root", None))
    for uuid, xf in walk(data["tree"]["root"], occs):
        occ = occs[uuid]
        if not occ.get("is_visible", True):
            continue
        for bid, info in (occ.get("bodies") or {}).items():
            if info.get("is_visible", True):
                placed.append((bid, xf, occ["name"], uuid))
    name = os.path.basename(os.path.normpath(adir))
    paths = body_parts(sw, adir, sorted({p[0] for p in placed}), parts_dir or os.path.join(WORK, name, "parts"))
    if prepare:
        prepare(sw, paths, placed)
    asm = s.new_assembly(sw)
    comps_sw = []
    for bid, xf, label, uuid in placed:
        rot = tuple(c for axis in xf.axes for c in axis)  # rows = images of the basis vectors
        c = s.add_component(asm, paths[bid], rotation=rot, translation=tuple(x * CM for x in xf.o))
        comps_sw.append((bid, xf, label, uuid, c))
        log(f"  + {label} ({bid[:8]})")
    asm.SaveAs3(os.path.abspath(os.path.join(WORK, name, name + suffix + ".SLDASM")), 0, s.SW_SAVE_SILENT)
    return asm, data, comps_sw


def compare(asm, data, comps_sw):
    """Total volume vs reference, and the worst centre-of-mass offset over all parts (cm)."""
    mp = s.mass_props(asm)
    vol = mp["volume"] / CM**3
    bodies = data["bodies"]
    want = sum(bodies[bid]["physical_properties"]["volume"] for bid, *_ in comps_sw)
    worst = 0.0
    for bid, xf, label, _, c in comps_sw:
        ref = bodies.get(bid, {}).get("physical_properties", {}).get("center_of_mass")
        if not ref:
            continue
        want_com = xf.apply(vec(ref))  # body COM is stored in component space
        got = c.GetModelDoc2().Extension.CreateMassProperty().CenterOfMass
        got_world = Xf((c.Transform2.ArrayData[0:3], c.Transform2.ArrayData[3:6],
                        c.Transform2.ArrayData[6:9]), c.Transform2.ArrayData[9:12]).apply(got)
        d = max(abs(got_world[i] / CM - want_com[i]) for i in range(3))
        worst = max(worst, d)
    rel = abs(vol - want) / want if want else float("nan")
    return {"volume": vol, "volume_ref": want, "vol_rel": rel, "com_worst_cm": worst}


def main():
    adir = sys.argv[1]
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    try:
        asm, data, comps_sw = build(sw, adir)
        r = compare(asm, data, comps_sw)
    finally:  # also on an error, or the next run cannot open parts of the same name
        if "--keep-open" not in sys.argv:
            ses.close_new()
    # 0.01 cm: STEP -> SolidWorks conversion moves centres of mass by up to ~0.006 cm (worst of 32)
    ok = r["vol_rel"] < 1e-3 and r["com_worst_cm"] < 1e-2
    print("OK" if ok else "MISMATCH", {k: round(v, 6) if isinstance(v, float) else v for k, v in r.items()})
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

