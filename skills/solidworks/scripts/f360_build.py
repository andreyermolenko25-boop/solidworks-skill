"""Rebuild a Fusion 360 Gallery reconstruction JSON (sketch + extrude) as a SolidWorks part
and compare volume / area / bounding box with the reference values stored in the JSON.

Usage: python f360_build.py <file.json> [out_dir] [--keep-open]
Fusion units are centimeters; the SolidWorks API uses meters.
"""
import json
import math
import os
import sys

import swlib as s

CM = 0.01


def vec(d):
    return (d["x"], d["y"], d["z"])


def add(a, b):
    return tuple(a[i] + b[i] for i in range(3))


def mul(a, k):
    return tuple(x * k for x in a)


def dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


class Frame:
    """Fusion sketch transform: local (x, y, z) in cm -> world in meters."""

    def __init__(self, t, z_offset_cm=0.0):
        self.o = vec(t["origin"])
        self.x, self.y, self.z = vec(t["x_axis"]), vec(t["y_axis"]), vec(t["z_axis"])
        self.o = add(self.o, mul(self.z, z_offset_cm))

    def world(self, p):
        lx, ly, lz = p
        w = add(self.o, add(mul(self.x, lx), add(mul(self.y, ly), mul(self.z, lz))))
        return mul(w, CM)


def arc_mid(c):
    """Midpoint of a Fusion Arc3D: the start point turned by half the sweep about the normal
    (Fusion arcs run counter-clockwise about their normal)."""
    ctr, n = vec(c["center_point"]), vec(c["normal"])
    r = tuple(a - b for a, b in zip(vec(c["start_point"]), ctr))
    t = (c["end_angle"] - c["start_angle"]) / 2
    cross = (n[1] * r[2] - n[2] * r[1], n[2] * r[0] - n[0] * r[2], n[0] * r[1] - n[1] * r[0])
    k = dot(n, r) * (1 - math.cos(t))
    return tuple(ctr[i] + r[i] * math.cos(t) + cross[i] * math.sin(t) + n[i] * k for i in range(3))


SNAP_CM = 1e-5  # ends closer than this are one point; SolidWorks cannot draw shorter curves


def clean_loop(loop):
    """Make a Fusion profile loop drawable as a closed SolidWorks contour.
    - Ends closer than SNAP_CM become one point and curves shorter than that are dropped
      (103198: an 80 nm line left a gap SolidWorks does not close).
    - Curves with a free end are dropped, again and again: Fusion keeps a slit that runs into a
      region (102760: a line across a ring, a line joining two holes) as a profile edge; it has
      no area, but in a SolidWorks sketch it leaves an open contour and the extrude fails."""
    reps = []

    def snap(p):
        for r in reps:
            if max(abs(r[a] - p[a]) for a in "xyz") < SNAP_CM:
                return r
        reps.append(p)
        return p

    curves = []
    for c in loop["profile_curves"]:
        if c["type"] == "Circle3D":
            curves.append(c)
            continue
        c = dict(c, start_point=snap(c["start_point"]), end_point=snap(c["end_point"]))
        if c["start_point"] is c["end_point"]:
            continue  # shorter than SNAP_CM
        curves.append(c)
    while True:
        ends = {}
        for c in curves:
            if c["type"] != "Circle3D":
                for k in ("start_point", "end_point"):
                    ends[id(c[k])] = ends.get(id(c[k]), 0) + 1
        keep = [c for c in curves if c["type"] == "Circle3D"
                or (ends[id(c["start_point"])] > 1 and ends[id(c["end_point"])] > 1)]
        if len(keep) == len(curves):
            return dict(loop, profile_curves=curves)
        curves = keep


class Unsupported(Exception):
    pass


def param(extent):
    if extent["type"] not in ("DistanceExtentDefinition", "SymmetricExtentDefinition"):
        raise Unsupported(f"extent {extent['type']}")
    taper = extent.get("taper_angle", {}).get("value", 0.0)
    if abs(taper) > 1e-9:
        raise Unsupported("taper angle")
    return extent["distance"]["value"]


def start_offset(feat):
    st = feat["start_extent"]
    if st["type"] == "ProfilePlaneStartDefinition":
        return 0.0
    if st["type"] == "OffsetStartDefinition":
        return st["offset"]["value"]
    raise Unsupported(f"start {st['type']}")


def draw_loops(sw, doc, frame, loops):
    """Draw profile loops into a new sketch on a plane matching the Fusion sketch frame."""
    s.plane_point_normal(doc, frame.world((0, 0, 0)), frame.z)
    sm = doc.SketchManager
    sf = s.SketchFrame(sw, s.open_sketch(doc))
    # Orientation: does SolidWorks' sketch normal agree with Fusion's z axis?
    same_side = dot(sf.normal, frame.z) > 0
    def to2d(p):
        q = sf.to_2d(frame.world(p))
        if abs(q[2]) > 1e-7:  # the point must lie in the sketch plane
            raise RuntimeError(f"profile point off the sketch plane by {q[2]:.3g} m")
        return q

    seen = set()

    def key(c):
        """Identity of a curve by geometry, so an edge shared by two profiles is drawn once.
        An arc also needs its midpoint: the two arcs that split a circle at the same two points
        share ends, centre and radius (109225: the long arc was taken for the short one and
        skipped, the profile stayed open and the extrude returned None)."""
        pts = [c.get(k) for k in ("start_point", "end_point", "center_point") if k in c]
        coords = sorted(tuple(round(p[a], 6) for a in "xyz") for p in pts[:2]) + \
            [tuple(round(p[a], 6) for a in "xyz") for p in pts[2:]]
        if c["type"] == "Arc3D":
            coords.append(tuple(round(v, 6) for v in arc_mid(c)))
        return (c["type"], tuple(coords), round(c.get("radius", 0), 6))

    sm.AddToDB = True
    try:
        for loop in loops:
            for c in clean_loop(loop)["profile_curves"]:
                t = c["type"]
                k = key(c)
                if k in seen:
                    continue
                seen.add(k)
                if t == "Line3D":
                    a = to2d(vec(c["start_point"]))
                    b = to2d(vec(c["end_point"]))
                    if s.retry(lambda: sm.CreateLine(a[0], a[1], 0, b[0], b[1], 0)) is None:
                        raise RuntimeError("CreateLine failed")
                elif t == "Circle3D":
                    ctr = to2d(vec(c["center_point"]))
                    sm.CreateCircleByRadius(ctr[0], ctr[1], 0, c["radius"] * CM)
                elif t == "Arc3D":
                    ctr = to2d(vec(c["center_point"]))
                    a = to2d(vec(c["start_point"]))
                    b = to2d(vec(c["end_point"]))
                    # Fusion arcs run CCW about their normal; map that into SolidWorks sketch space.
                    ccw = c["normal"]["z"] > 0
                    if not same_side:
                        ccw = not ccw
                    sm.CreateArc(ctr[0], ctr[1], 0, a[0], a[1], 0, b[0], b[1], 0, 1 if ccw else -1)
                else:
                    raise Unsupported(f"curve {t}")
    finally:
        sm.AddToDB = False
    drop_open_contours(doc)
    s.close_sketch_and_select(doc)
    return same_side


def drop_open_contours(doc):
    """Delete segments SolidWorks sees as an open contour. A slit that clean_loop cannot spot
    (103198: a line from a slot to the outline, ends shared with three curves) has no area in
    Fusion but makes the SolidWorks extrude fail."""
    sk = doc.SketchManager.ActiveSketch
    segs = [g for c in (sk.GetSketchContours() or []) if not c.IsClosed()
            for g in (c.GetSketchSegments() or [])]
    if not segs:
        return 0
    doc.ClearSelection2(True)
    for g in segs:
        g.Select4(True, s.NOTHING)
    doc.EditDelete()
    doc.ClearSelection2(True)
    return len(segs)


def extrude(doc, feat, same_side, first_body):
    op = feat["operation"]
    kind = feat["extent_type"]
    fm = doc.FeatureManager
    start, start_flip = 0.0, False  # offset start (swStartOffset = 3) when start > 0
    if kind == "OneSideFeatureExtentType":
        d1 = param(feat["extent_one"])
        sd, t1, t2 = True, s.SW_END_BLIND, s.SW_END_BLIND
        depth1, depth2 = abs(d1), 0.0
        reverse = (d1 < 0) == same_side  # reverse when the wanted direction opposes SW's normal
    elif kind == "SymmetricFeatureExtentType":
        d1 = param(feat["extent_one"])
        full = feat["extent_one"].get("is_full_length", True)  # False: distance is each side
        sd, t1, t2 = True, s.SW_END_MIDPLANE, s.SW_END_BLIND
        depth1, depth2 = abs(d1) * (1 if full else 2), 0.0
        reverse = False
    elif kind == "TwoSidesFeatureExtentType":
        # The body spans between the two end caps: side one at d1 along the profile normal, side
        # two at -d2 (AgainstDistance). With a negative d1 both caps lie on one side of the sketch
        # plane and the body does not touch it (41896: a union with the plane made it 3 % heavy),
        # so it becomes a one-direction extrude from an offset start.
        d1, d2 = param(feat["extent_one"]), param(feat["extent_two"])
        lo, hi = min(d1, -d2), max(d1, -d2)
        t1, t2 = s.SW_END_BLIND, s.SW_END_BLIND
        if lo < 0 < hi:
            sd, depth1, depth2 = False, hi, -lo
            reverse = not same_side  # direction 1 = +normal
        else:
            plus = lo >= 0
            sd, depth1, depth2 = True, hi - lo, 0.0
            reverse = plus != same_side
            start = (abs(lo) if plus else abs(hi)) * CM
            start_flip = reverse
    else:
        raise Unsupported(f"extent_type {kind}")
    depth1 *= CM
    depth2 *= CM

    if op in ("NewBodyFeatureOperation", "JoinFeatureOperation"):
        merge = op == "JoinFeatureOperation" or first_body
        f = fm.FeatureExtrusion3(sd, False, reverse, t1, t2, depth1, depth2,
                                 False, False, False, False, 0, 0,
                                 False, False, False, False,
                                 merge, True, True, 3 if start else 0, start, start_flip)
    elif op == "CutFeatureOperation":
        # A cut's default direction is opposite the sketch normal (into material); a boss's is along it.
        if kind != "SymmetricFeatureExtentType":
            reverse = not reverse
        f = fm.FeatureCut4(sd, False, reverse, t1, t2, depth1, depth2,
                           False, False, False, False, 0, 0,
                           False, False, False, False,
                           False, True, True, True, True, False,
                           3 if start else 0, start, start_flip, False)
    else:
        raise Unsupported(f"operation {op}")
    if f is None:
        raise RuntimeError(f"{op} {kind} returned None")
    return f


def build(sw, data, log=print):
    doc = s.new_part(sw)
    ents = data["entities"]
    order = []
    for step in data["sequence"]:
        if step["type"] == "ExtrudeFeature" and step["entity"] not in order:
            order.append(step["entity"])
    first_body = True
    for eid in order:
        feat = ents[eid]
        off = start_offset(feat)
        # One sketch + one feature per profile. Tried: all profiles of a sketch in one feature.
        # That loses volume when one profile sits inside another (SolidWorks makes the inner
        # loop a hole). Cost of per-profile: a multi-profile NewBody becomes several touching
        # bodies, so volume stays exact but surface area counts the shared faces.
        for pref in feat["profiles"]:
            sk = ents[pref["sketch"]]
            frame = Frame(sk["transform"], off)
            loops = sk["profiles"][pref["profile"]]["loops"]
            same_side = draw_loops(sw, doc, frame, loops)
            f = extrude(doc, feat, same_side, first_body)
            log(f"  {feat['name']}: {feat['operation']} -> {f.Name}")
        if feat["operation"] != "CutFeatureOperation":
            first_body = False
    doc.ForceRebuild3(False)
    return doc


def compare(doc, data):
    ref = data["properties"]
    mp = s.mass_props(doc)
    box = s.part_box(doc)
    got = {
        "volume": mp["volume"] / CM**3,
        "area": mp["area"] / CM**2,
        "bbox_min": tuple(x / CM for x in box[:3]),
        "bbox_max": tuple(x / CM for x in box[3:]),
    }
    want = {
        "volume": ref["volume"],
        "area": ref["area"],
        "bbox_min": vec(ref["bounding_box"]["min_point"]),
        "bbox_max": vec(ref["bounding_box"]["max_point"]),
    }
    rel = abs(got["volume"] - want["volume"]) / max(abs(want["volume"]), 1e-12)
    rel_a = abs(got["area"] - want["area"]) / max(abs(want["area"]), 1e-12)
    bdiff = max(abs(a - b) for a, b in zip(got["bbox_min"] + got["bbox_max"],
                                            want["bbox_min"] + want["bbox_max"]))
    ok = rel < 1e-3 and rel_a < 1e-3 and bdiff < 1e-3
    return ok, {"vol_rel": rel, "area_rel": rel_a, "bbox_abs_cm": bdiff, "got": got, "want": want}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep = "--keep-open" in sys.argv
    path = args[0]
    out_dir = args[1] if len(args) > 1 else None
    data = json.load(open(path, encoding="utf-8"))
    sw = s.connect()
    ses = s.Session(sw)
    name = os.path.splitext(os.path.basename(path))[0]
    print(name)
    try:
        doc = build(sw, data)
    except Unsupported as e:
        print("UNSUPPORTED", e)
        ses.close_new()
        return 2
    ok, info = compare(doc, data)
    print("OK" if ok else "MISMATCH", {k: (round(v, 6) if isinstance(v, float) else v)
                                       for k, v in info.items() if k not in ("got", "want")})
    if not ok:
        print("  got ", info["got"])
        print("  want", info["want"])
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        doc.SaveAs3(os.path.join(out_dir, name + ".SLDPRT"), 0, s.SW_SAVE_SILENT)
    if not keep:
        sw.CloseDoc(doc.GetTitle())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())








