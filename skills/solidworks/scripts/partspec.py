"""Build a part from a dimensioned description (what one reads off a drawing), feature by feature.

The spec is JSON, all lengths in mm, angles in degrees. Every sketch lies on a plane given by a
normal axis and an offset ("on": "Z=0", "Y=12.5", "X=-3") or on a body face ("on": "+Z face",
the outermost planar face whose normal is +Z). Sketch points are 2D in the plane's natural axes:
    normal Z -> (x, y)     normal Y -> (x, z)     normal X -> (y, z)
so a drawing's front view (XY), top view (XZ) and side view (YZ) map directly.

Features:
  {"type": "extrude", "on": "Z=0", "sketch": [...], "depth": 10,
   "dir": "+"|"-"|"mid", "cut": false, "through": false}
  {"type": "revolve", "on": "Z=0", "sketch": [...], "axis": [[x1,y1],[x2,y2]], "angle": 360,
   "cut": false}
  {"type": "hole", "on": "+Z face", "at": [[x,y], ...], "d": 6, "depth": 10 | "through"}
  {"type": "fillet", "r": 2, "edges": EDGES}
  {"type": "chamfer", "d": 1, "edges": EDGES}
  {"type": "shell", "t": 2, "open": ["+Z face", ...]}
  {"type": "pattern", "feature": 2, "kind": "linear", "dir": "X", "n": 4, "spacing": 20,
                      ["dir2": "Y", "n2": 2, "spacing2": 15]}
  {"type": "pattern", "feature": 2, "kind": "circular", "axis": "Z", "n": 6, "angle": 360}
Sketch items:
  {"rect": [cx, cy, w, h]}   {"circle": [cx, cy, d]}   {"poly": [[x,y],...]} (closed)
  {"slot": [x1, y1, x2, y2, w]}
EDGES: "all" | {"on": "+Z face"} | {"parallel": "Z"} | {"circular": true} (combine as a list = AND)

Size dimensions are added to the sketches, so a drawing made from the part shows them.
    python partspec.py spec.json [out.SLDPRT] [--keep-open]
"""
import json
import math
import os
import sys

import swlib as s

MM = 0.001
AX = {"X": 0, "Y": 1, "Z": 2}
IN_PLANE = {2: (0, 1), 1: (0, 2), 0: (1, 2)}
SW_SOLID_BODY = 0


def world(normal_i, offset, uv):
    p = [0.0, 0.0, 0.0]
    p[normal_i] = offset
    a, b = IN_PLANE[normal_i]
    p[a], p[b] = uv[0], uv[1]
    return tuple(x * MM for x in p)


# ---------- topology helpers ----------
def bodies(doc):
    return list(doc.GetBodies2(SW_SOLID_BODY, True) or ())


def faces(doc):
    return [f for b in bodies(doc) for f in (b.GetFaces() or ())]


def edges(doc):
    return [e for b in bodies(doc) for e in (b.GetEdges() or ())]


def planar_face(doc, sel):
    """'+Z face' -> (face, offset mm): outermost planar face with that outward normal."""
    sign = 1 if sel[0] == "+" else -1
    i = AX[sel[1].upper()]
    best = None
    for f in faces(doc):
        srf = f.GetSurface()
        if not srf.IsPlane():
            continue
        n = f.Normal  # outward normal of the face
        if abs(n[i] - sign) > 1e-9:
            continue
        box = f.GetBox()
        pos = box[i] if sign < 0 else box[i + 3]
        if best is None or sign * pos > sign * best[1]:
            best = (f, pos)
    if best is None:
        raise RuntimeError(f"no planar face {sel}")
    return best[0], best[1] / MM


def edge_points(e):
    c = e.GetCurve()
    p = e.GetCurveParams2()  # start xyz, end xyz, t0, t1, ...
    a, b = p[0:3], p[3:6]
    tm = (p[6] + p[7]) / 2
    mid = c.Evaluate2(tm, 0)[0:3] if hasattr(c, "Evaluate2") else [(a[i] + b[i]) / 2 for i in range(3)]
    return a, b, mid, c


def match_edges(doc, rule):
    rules = rule if isinstance(rule, list) else [rule]
    out = []
    for e in edges(doc):
        a, b, mid, c = edge_points(e)
        keep = True
        for r in rules:
            if r == "all":
                continue
            if "on" in r:
                f, pos = planar_face(doc, r["on"])
                i = AX[r["on"][1].upper()]
                keep &= abs(a[i] / MM - pos) < 1e-6 and abs(b[i] / MM - pos) < 1e-6 \
                    and abs(mid[i] / MM - pos) < 1e-6
            if "parallel" in r:
                i = AX[r["parallel"]]
                d = [b[k] - a[k] for k in range(3)]
                L = math.sqrt(sum(x * x for x in d))
                keep &= c.IsLine() and L > 0 and abs(abs(d[i]) / L - 1) < 1e-9
            if "circular" in r:
                keep &= bool(c.IsCircle()) == bool(r["circular"])
        if keep:
            out.append(e)
    if not out:
        raise RuntimeError(f"no edges match {rule}")
    return out


# ---------- sketches ----------
def open_on(sw, doc, on):
    """Open a sketch on 'Z=5' (plane) or '+Z face'. Returns (normal index, offset mm, SketchFrame)."""
    doc.ClearSelection2(True)
    if on.endswith("face"):
        f, off = planar_face(doc, on.split()[0])
        f.Select4(False, s.select_data(doc, 0))
        i = AX[on[1].upper()]
    else:
        ax, val = on.split("=")
        i, off = AX[ax.strip().upper()], float(val)
        n = [0, 0, 0]
        n[i] = 1
        s.plane_point_normal(doc, world(i, off, (0, 0)), tuple(n))
    sk = s.open_sketch(doc)
    return i, off, s.SketchFrame(sw, sk)


def draw(doc, items, i, off, sf, dims=True):
    sm = doc.SketchManager
    sm.AddToDB = True
    p2 = lambda uv: sf.to_2d(world(i, off, uv))[:2]
    made = []
    for it in items:
        if "rect" in it:
            cx, cy, w, h = it["rect"]
            c = [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2),
                 (cx - w / 2, cy + h / 2)]
            segs = [s.retry(lambda a=c[k], b=c[(k + 1) % 4]: sm.CreateLine(*p2(a), 0, *p2(b), 0))
                    for k in range(4)]
            made.append(("rect", segs, it))
        elif "circle" in it:
            cx, cy, d = it["circle"]
            a = p2((cx, cy))
            seg = s.retry(lambda: sm.CreateCircleByRadius(a[0], a[1], 0, d / 2 * MM))
            made.append(("circle", [seg], it))
        elif "poly" in it:
            pts = it["poly"]
            segs = [s.retry(lambda a=pts[k], b=pts[(k + 1) % len(pts)]: sm.CreateLine(*p2(a), 0, *p2(b), 0))
                    for k in range(len(pts))]
            made.append(("poly", segs, it))
        elif "slot" in it:
            x1, y1, x2, y2, w = it["slot"]
            a, b = p2((x1, y1)), p2((x2, y2))
            seg = sm.CreateSketchSlot(0, 0, w * MM, a[0], a[1], 0, b[0], b[1], 0, 0, 0, 0, 1, False)
            made.append(("slot", [seg], it))
        else:
            raise ValueError(f"unknown sketch item {it}")
    sm.AddToDB = False
    if dims:
        seen_d = set()
        for kind, segs, it in made:
            if kind == "circle":  # one diameter per size: four equal holes get one callout
                if it["circle"][2] in seen_d:
                    continue
                seen_d.add(it["circle"][2])
            try:
                dimension(doc, kind, segs, it, p2)
            except Exception:
                pass  # dimensions are for the drawing; geometry is already exact
        try:
            locate_circles(doc, made, p2)
        except Exception:
            pass
    return made


def locate_circles(doc, made, p2):
    """Position dimensions of circle centres from the sketch origin (see locate_points)."""
    circles = [(segs[0], it["circle"]) for kind, segs, it in made if kind == "circle"]
    locate_points(doc, [(seg.GetCenterPoint2(), p2((c[0], c[1]))) for seg, c in circles])


def locate_points(doc, pts):
    """Dimensions locating sketch points [(SketchPoint, (u, v) in sketch metres)] from the sketch
    origin: one horizontal dimension per distinct u and one vertical per distinct v (sketch axes),
    so a hole pattern is located once. Needs the sketch open for editing."""
    if not pts:
        return
    lo_y = min(q[1] for _, q in pts)
    lo_x = min(q[0] for _, q in pts)
    done_x, done_y = set(), set()
    for pt, (x, y) in pts:
        for axis, val, done in (("h", x, done_x), ("v", y, done_y)):
            key = round(val, 7)
            if abs(val) < 1e-7 or key in done:
                continue
            done.add(key)
            doc.ClearSelection2(True)
            if not pt.Select4(False, s.NOTHING):
                continue
            if not doc.Extension.SelectByID2("Point1@Origin", "EXTSKETCHPOINT", 0, 0, 0, True, 0,
                                             s.NOTHING, 0):
                return
            if axis == "h":
                doc.AddHorizontalDimension2(val / 2, lo_y - 0.008 - 0.004 * len(done), 0)
            else:
                doc.AddVerticalDimension2(lo_x - 0.008 - 0.004 * len(done), val / 2, 0)
    doc.ClearSelection2(True)


def dimension(doc, kind, segs, it, p2):
    """Size dimensions (width/height of rectangles, circle diameters), placed beside the geometry."""
    if kind == "rect":
        cx, cy, w, h = it["rect"]
        for seg, (u, v) in ((segs[0], (cx, cy - h / 2 - 0.15 * h - 3)),
                            (segs[1], (cx + w / 2 + 0.15 * w + 3, cy))):
            doc.ClearSelection2(True)
            seg.Select4(False, s.NOTHING)
            q = p2((u, v))
            doc.AddDimension2(q[0], q[1], 0)
    elif kind == "circle":
        cx, cy, d = it["circle"]
        doc.ClearSelection2(True)
        segs[0].Select4(False, s.NOTHING)
        q = p2((cx + d * 0.7 + 2, cy + d * 0.7 + 2))
        doc.AddDimension2(q[0], q[1], 0)
    doc.ClearSelection2(True)


# ---------- features ----------
def extrude(doc, sf, i, ft, first_body):
    depth = ft.get("depth", 10) * MM
    through = ft.get("through", False)
    cut = ft.get("cut", False)
    d = ft.get("dir", "-" if cut else "+")
    fm = doc.FeatureManager
    s.close_sketch_and_select(doc)
    n = [0, 0, 0]
    n[i] = 1
    same = sum(sf.normal[k] * n[k] for k in range(3)) > 0  # sketch normal along +axis?
    if d == "mid":
        sd, t1, reverse = True, s.SW_END_MIDPLANE, False
    else:
        sd, t1 = True, (s.SW_END_THROUGH_ALL if through else s.SW_END_BLIND)
        want_plus = d == "+"
        reverse = want_plus != same
        if cut:
            reverse = not reverse  # a cut goes against the sketch normal by default
    if cut:
        f = fm.FeatureCut4(sd, False, reverse, t1, 0, depth, 0, False, False, False, False, 0, 0,
                           False, False, False, False, False, True, True, True, True, False,
                           0, 0, False, False)
    else:
        f = fm.FeatureExtrusion3(sd, False, reverse, t1, 0, depth, 0, False, False, False, False,
                                 0, 0, False, False, False, False, True, True, True, 0, 0, False)
    if f is None:
        raise RuntimeError(f"extrude failed: {ft}")
    return f


def revolve(sw, doc, sf, i, off, ft):
    a, b = ft["axis"]
    sm = doc.SketchManager
    p2 = lambda uv: sf.to_2d(world(i, off, uv))[:2]
    pa, pb = p2(a), p2(b)
    sm.AddToDB = True
    cl = sm.CreateCenterLine(pa[0], pa[1], 0, pb[0], pb[1], 0)
    sm.AddToDB = False
    if cl is None:
        raise RuntimeError("centerline failed")
    s.close_sketch_and_select(doc)
    ang = math.radians(ft.get("angle", 360))
    cut = ft.get("cut", False)
    f = doc.FeatureManager.FeatureRevolve2(True, True, False, cut, False, False, 0, 0, ang, 0,
                                           False, False, 0, 0, 0, 0, 0, True, True, True)
    if f is None:
        raise RuntimeError(f"revolve failed: {ft}")
    return f


def select_list(doc, items, mark=0):
    doc.ClearSelection2(True)
    for e in items:
        e.Select4(True, s.select_data(doc, mark))


def fillet(doc, ft):
    select_list(doc, match_edges(doc, ft.get("edges", "all")), 1)
    r = ft["r"] * MM
    f = doc.FeatureManager.FeatureFillet3(195, r, 0, 0, 0, 0, 0, s.NOTHING, s.NOTHING, s.NOTHING)
    if f is None:
        raise RuntimeError(f"fillet failed: {ft}")
    return f


def chamfer(doc, ft):
    select_list(doc, match_edges(doc, ft.get("edges", "all")), 0)
    d = ft["d"] * MM
    # angle-distance 45 deg (= equal distance); type 16 (equal distance) made no chamfer
    f = doc.FeatureManager.InsertFeatureChamfer(4, 1, d, math.radians(45), 0, 0, 0, 0)
    if f is None:
        raise RuntimeError(f"chamfer failed: {ft}")
    return f


def shell(doc, ft):
    doc.ClearSelection2(True)
    for sel in ft.get("open", []):
        planar_face(doc, sel.split()[0])[0].Select4(True, s.select_data(doc, 0))
    doc.InsertFeatureShell(ft["t"] * MM, ft.get("outward", False))  # on ModelDoc2, not FeatureManager
    f = s.last_feature(doc, "Shell")
    if f is None:
        raise RuntimeError(f"shell failed: {ft}")
    return f


def axis_entity(doc, name):
    """A reference axis along X/Y/Z through the origin (made once, reused)."""
    feat_name = f"Axis_{name}"
    for f in s.features(doc):
        if f.Name == feat_name:
            return f
    front, top, right = s.ref_planes(doc)
    pair = {"X": (front, top), "Y": (front, right), "Z": (top, right)}[name]
    doc.ClearSelection2(True)
    s.select(doc, pair[0], "PLANE", True)
    s.select(doc, pair[1], "PLANE", True)
    if not doc.InsertAxis2(True):
        raise RuntimeError("axis failed")
    f = s.last_feature(doc, "RefAxis")
    f.Name = feat_name
    return f


def pattern(doc, ft, made):
    # Make the axes BEFORE clearing the selection: InsertAxis2 leaves the new axis selected with
    # mark 0, a second select of it does not re-mark it, and the pattern then returns None.
    # Marks: direction 1 = 1, direction 2 = 2, seed feature = 4.
    src = made[ft["feature"]].Name
    fm = doc.FeatureManager
    axes = [axis_entity(doc, ft[k]).Name for k in ("dir", "dir2", "axis") if ft.get(k)]
    doc.ClearSelection2(True)
    if ft.get("kind", "linear") == "linear":
        s.select(doc, axes[0], "AXIS", True, 1)
        if ft.get("dir2"):
            s.select(doc, axes[1], "AXIS", True, 2)
        s.select(doc, src, "BODYFEATURE", True, 4)
        n2 = ft.get("n2", 1)
        f = fm.FeatureLinearPattern5(ft["n"], ft["spacing"] * MM, n2, ft.get("spacing2", 0) * MM,
                                     ft.get("flip", False), ft.get("flip2", False), "", "",
                                     False, False, False, False, False, False, False, False,
                                     False, False, 0, 0, False, False)
    else:
        s.select(doc, axes[0], "AXIS", True, 1)
        s.select(doc, src, "BODYFEATURE", True, 4)
        ang = math.radians(ft.get("angle", 360))
        f = fm.FeatureCircularPattern5(ft["n"], ang, False, "", False, True, False, False, False,
                                       False, 1, 0, "", False)
        if f is None:  # seen returning None where version 4 worked
            doc.ClearSelection2(True)
            s.select(doc, axes[0], "AXIS", True, 1)
            s.select(doc, src, "BODYFEATURE", True, 4)
            f = fm.FeatureCircularPattern4(ft["n"], ang, False, "", False, True, False)
    if f is None:
        raise RuntimeError(f"pattern failed: {ft}")
    return f


def hole(sw, doc, ft):
    items = [{"circle": [x, y, ft["d"]]} for x, y in ft["at"]]
    i, off, sf = open_on(sw, doc, ft["on"])
    draw(doc, items, i, off, sf)
    through = ft.get("depth") == "through"
    sign = 1 if ft["on"][0] == "+" else -1
    return extrude(doc, sf, i, {"depth": 0 if through else ft["depth"], "through": through,
                                "cut": True, "dir": "-" if sign > 0 else "+"}, False)


# ---------- Hole Wizard, sweep, loft, mirror ----------
# Argument vectors and enum values for HoleWizard5, InsertProtrusionSwept4, InsertProtrusionBlend
# and InsertMirrorFeature2 follow hjbaard/SolidWorks-MCP (MIT), checked again here by volume.

WIZARD = {  # kind -> (swWzdGeneralHoleTypes_e, ISO fastener type)
    "clearance": (2, 144),    # ISO 273 screw clearance
    "counterbore": (0, 139),  # ISO 4762 socket head cap screw
    "countersink": (1, 140),  # ISO 10642 countersunk socket screw
    "tapped": (4, 147),       # ISO tapped hole, cosmetic thread
}
FITS = {"close": 0, "normal": 1, "loose": 2}
SW_WZD_ISO = 8
SW_SEL_FACES = 2


def _wizard_values(kind, fit, through):
    """Value1..Value12 of HoleWizard5; -1 = take it from the standard table. A plain hole through
    all fails unless its unused values are 0; a tapped hole needs the cosmetic-thread value."""
    if kind == "tapped":
        return [-1.0] * 6 + [1.0, 1.0 if through else 0.0] + [-1.0] * 4
    if kind == "clearance":
        return [float(fit)] + [0.0 if through else -1.0] * 11
    return [-1.0, -1.0, -1.0, float(fit)] + [-1.0] * 8


def sub_features(f):
    out, sub = [], f.GetFirstSubFeature()
    while sub is not None:
        out.append(sub)
        sub = sub.GetNextSubFeature()
    return out


def wizard(sw, doc, ft):
    """ISO hole(s) from the Hole Wizard at every point of "at" on a planar face."""
    kind = ft.get("kind", "clearance")
    if kind not in WIZARD:
        raise ValueError(f"wizard kind must be one of {sorted(WIZARD)}")
    sel = ft["on"].split()[0]
    face, off = planar_face(doc, sel)
    i = AX[sel[1].upper()]
    n = [0.0, 0.0, 0.0]
    n[i] = 1.0 if sel[0] == "+" else -1.0
    p0 = world(i, off, ft["at"][0])
    start = [p0[k] + n[k] * 0.001 for k in range(3)]  # a ray from just above the face picks it
    doc.ClearSelection2(True)
    if not doc.Extension.SelectByRay(*start, *(-x for x in n), 0.0002, SW_SEL_FACES, False, 0, 0):
        raise RuntimeError(f"could not pick {ft['on']} at {ft['at'][0]}")
    through = ft.get("depth", "through") == "through"
    htype, fastener = WIZARD[kind]
    f = doc.FeatureManager.HoleWizard5(
        htype, SW_WZD_ISO, fastener, ft["size"], s.SW_END_THROUGH_ALL if through else s.SW_END_BLIND,
        -1.0, -1.0 if through else ft["depth"] * MM, -1.0,
        *_wizard_values(kind, FITS[ft.get("fit", "normal")], through),
        "", False, False, True, False, False, False)
    if f is None:
        raise RuntimeError(f"Hole Wizard made no {kind} {ft['size']} hole (ISO size like 'M5'?)")
    # The wizard drops its point where the face was picked (~0.04 mm off), alone in a position
    # sketch: put it exactly at the first point and add the other points to the same sketch.
    pos = next((sf for sf in sub_features(f) if sf.GetTypeName2() == "ProfileFeature"), None)
    if pos is None:
        raise RuntimeError("Hole Wizard feature has no position sketch")
    doc.ClearSelection2(True)
    pos.Select2(False, 0)
    doc.EditSketch()
    sm = doc.SketchManager
    sk = sm.ActiveSketch
    sf = s.SketchFrame(sw, sk)
    pts = sk.GetSketchPoints2()
    u, v = sf.to_2d(p0)[:2]
    pts[0].SetCoords(u, v, 0)
    placed = [(pts[0], (u, v))]
    sm.AddToDB = True
    for at in ft["at"][1:]:
        u, v = sf.to_2d(world(i, off, at))[:2]
        placed.append((sm.CreatePoint(u, v, 0), (u, v)))
    sm.AddToDB = False
    # dimensions locating the holes from the sketch origin: the part is fully dimensioned and
    # the drawing takes them from it (coordinates alone would leave the holes unlocated there)
    try:
        locate_points(doc, placed)
    except Exception:
        pass  # dimensions are for the drawing; the points are already exact
    sm.InsertSketch(True)
    doc.EditRebuild3()
    return f


def _sketch_feature(doc):
    """Close the active sketch and return its feature."""
    doc.SketchManager.InsertSketch(True)
    doc.ClearSelection2(True)
    return s.last_feature(doc, "ProfileFeature")


def _path(doc, pts2, bend, p2):
    """Open polyline through pts2 (sketch 2D of the plane's uv points); corners rounded with bend
    (mm) by tangent arcs, so a sweep can follow it."""
    sm = doc.SketchManager
    q = [p2(p) for p in pts2]
    r = bend * MM
    if len(q) > 2 and r <= 0:
        raise ValueError("a path with corners needs 'bend' > 0")
    starts, ends, arcs = [q[0]], [], []
    for k in range(1, len(q) - 1):
        a, b, c = q[k - 1], q[k], q[k + 1]
        d1 = [b[0] - a[0], b[1] - a[1]]
        d2 = [c[0] - b[0], c[1] - b[1]]
        l1, l2 = math.hypot(*d1), math.hypot(*d2)
        d1 = [x / l1 for x in d1]
        d2 = [x / l2 for x in d2]
        turn = d1[0] * d2[1] - d1[1] * d2[0]  # > 0: left turn (counter-clockwise)
        theta = math.acos(max(-1.0, min(1.0, d1[0] * d2[0] + d1[1] * d2[1])))
        t = r * math.tan(theta / 2)
        if t > min(l1, l2) / 2 + 1e-12:
            raise ValueError(f"bend {bend} mm does not fit the corner at point {k}")
        e = (b[0] - d1[0] * t, b[1] - d1[1] * t)
        s2 = (b[0] + d2[0] * t, b[1] + d2[1] * t)
        side = 1 if turn > 0 else -1
        ctr = (e[0] - d1[1] * r * side, e[1] + d1[0] * r * side)
        ends.append(e)
        starts.append(s2)
        arcs.append((ctr, e, s2, side))
    ends.append(q[-1])
    sm.AddToDB = True
    length = 0.0
    for a, b in zip(starts, ends):
        if s.retry(lambda a=a, b=b: sm.CreateLine(a[0], a[1], 0, b[0], b[1], 0)) is None:
            raise RuntimeError("path line failed")
        length += math.hypot(b[0] - a[0], b[1] - a[1])
    for ctr, e, s2, side in arcs:
        if sm.CreateArc(ctr[0], ctr[1], 0, e[0], e[1], 0, s2[0], s2[1], 0, side) is None:
            raise RuntimeError("path arc failed")
        ang = math.acos(max(-1.0, min(1.0, ((e[0] - ctr[0]) * (s2[0] - ctr[0]) + (e[1] - ctr[1]) * (s2[1] - ctr[1])) / r ** 2)))
        length += r * ang
    sm.AddToDB = False
    return length / MM


def sweep(sw, doc, ft):
    """Boss sweep of a profile sketch (or a round section "d") along a polyline path."""
    path = ft["path"]
    i, off, sf = open_on(sw, doc, path["on"])
    p2 = lambda uv: sf.to_2d(world(i, off, uv))[:2]
    ft["_path_length_mm"] = _path(doc, path["points"], path.get("bend", 0), p2)
    path_f = _sketch_feature(doc)
    prof_f = None
    if "profile" in ft:
        pi, poff, psf = open_on(sw, doc, ft["profile"]["on"])
        draw(doc, ft["profile"]["sketch"], pi, poff, psf, dims=False)
        prof_f = _sketch_feature(doc)
    doc.ClearSelection2(True)
    if prof_f is not None:
        prof_f.Select2(True, 1)
    path_f.Select2(True, 4)
    round_d = ft.get("d", 0) * MM
    f = doc.FeatureManager.InsertProtrusionSwept4(
        False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0, 0, True, True, True, 0.0, True,
        prof_f is None, round_d, 0)
    if f is None:
        raise RuntimeError("sweep failed: profile must cross the path's start, path must not fold")
    return f


def loft(sw, doc, ft):
    """Boss loft through closed sections on planes, in order. Start each section at the matching
    corner (or use circles) so the loft does not twist."""
    feats = []
    for sec in ft["sections"]:
        i, off, sf = open_on(sw, doc, sec["on"])
        draw(doc, sec["sketch"], i, off, sf, dims=False)
        feats.append(_sketch_feature(doc))
    doc.ClearSelection2(True)
    for f in feats:
        f.Select2(True, 1)
    f = doc.FeatureManager.InsertProtrusionBlend(False, False, False, 1.0, 0, 0, 0.0, 0.0, False, False,
                                                 False, 0.0, 0.0, 0, True, True, True)
    if f is None:
        raise RuntimeError("loft failed: are the sections closed and apart from each other?")
    return f


def mirror(sw, doc, ft, made):
    """Mirror earlier features (indices in "features") or, without them, the whole body, about the
    plane "X=0" / "Y=5" / ... (made if it is not a default plane)."""
    ax, val = ft["plane"].split("=")
    i, d = AX[ax.strip().upper()], float(val)
    nrm = [0, 0, 0]
    nrm[i] = 1
    plane = s.plane_point_normal(doc, world(i, d, (0, 0)), tuple(nrm))
    seeds = [made[k] for k in ft.get("features", [])]
    doc.ClearSelection2(True)
    if seeds:
        for f in seeds:
            f.Select2(True, 1)
    else:
        bodies(doc)[0].Select2(False, s.select_data(doc, 256))
    plane.Select2(True, 2)
    f = doc.FeatureManager.InsertMirrorFeature2(not seeds, False, not seeds, False, 0)
    if f is None:
        raise RuntimeError("mirror failed (a body mirror needs the plane on a face of the body)")
    return f


INPUT_DIM_ON_CREATE = 10  # swInputDimValOnCreate: an APPLICATION toggle; on, AddDimension2
# opens a modal "Modify" box and the API call blocks until someone closes it


def build(sw, spec, log=print, hook=None):
    """hook(stage, n, ft, doc, feature) is called with stage "before" (feature None) and "after"
    around every feature; the agent overlay uses it to show where each step happens."""
    old = sw.GetUserPreferenceToggle(INPUT_DIM_ON_CREATE)
    sw.SetUserPreferenceToggle(INPUT_DIM_ON_CREATE, False)
    try:
        return _build(sw, spec, log, hook)
    finally:
        sw.SetUserPreferenceToggle(INPUT_DIM_ON_CREATE, old)


def _build(sw, spec, log=print, hook=None):
    doc = s.new_part(sw)
    made = []
    for n, ft in enumerate(spec["features"]):
        t = ft["type"]
        if hook:
            hook("before", n, ft, doc, None)
        if t in ("extrude", "revolve"):
            i, off, sf = open_on(sw, doc, ft["on"])
            draw(doc, ft["sketch"], i, off, sf)
            f = extrude(doc, sf, i, ft, not made) if t == "extrude" else revolve(sw, doc, sf, i, off, ft)
        elif t == "hole":
            f = hole(sw, doc, ft)
        elif t == "fillet":
            f = fillet(doc, ft)
        elif t == "chamfer":
            f = chamfer(doc, ft)
        elif t == "shell":
            f = shell(doc, ft)
        elif t == "pattern":
            f = pattern(doc, ft, made)
        elif t == "wizard":
            f = wizard(sw, doc, ft)
        elif t == "sweep":
            f = sweep(sw, doc, ft)
        elif t == "loft":
            f = loft(sw, doc, ft)
        elif t == "mirror":
            f = mirror(sw, doc, ft, made)
        else:
            raise ValueError(f"unknown feature type {t}")
        if ft.get("name"):
            f.Name = ft["name"]
        made.append(f)
        log(f"  {n}: {t} -> {f.Name}")
        if hook:
            hook("after", n, ft, doc, f)
    if spec.get("material"):
        doc.SetMaterialPropertyName2("", "SOLIDWORKS Materials.sldmat", spec["material"])
    doc.EditRebuild3()
    return doc


def main():
    spec = json.load(open(sys.argv[1], encoding="utf-8"))
    sw = s.connect()
    doc = build(sw, spec)
    mp = s.mass_props(doc)
    print({"volume_mm3": round(mp["volume"] / MM ** 3, 3), "area_mm2": round(mp["area"] / MM ** 2, 3),
           "box_mm": [round(x / MM, 3) for x in s.part_box(doc)]})
    if len(sys.argv) > 2 and not sys.argv[2].startswith("--"):
        print("saved", doc.SaveAs3(os.path.abspath(sys.argv[2]), 0, s.SW_SAVE_SILENT))
    if "--keep-open" not in sys.argv:
        s.connect().CloseDoc(doc.GetTitle())


if __name__ == "__main__":
    main()
