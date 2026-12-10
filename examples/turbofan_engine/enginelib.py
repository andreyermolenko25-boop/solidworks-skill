"""Building blocks for the turbofan example: sketches on offset planes, revolved profiles,
lofted blade sections, circular patterns, colours, pictures, and a runner that builds one part
in a fresh document and saves it.

All coordinates here are model millimetres (the 1:20 scale is applied by the callers).
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "skills", "solidworks", "scripts"))

import swlib as s  # noqa: E402
import partspec as P  # noqa: E402

MM = 0.001
SCALE = 20.0            # 1:20
OUT = os.path.join(HERE, "models")


# ---------------------------------------------------------------- sketches
def sketch(sw, doc, on):
    """Open a sketch on a plane given as 'X=12.5' (model mm). Returns a drawing context."""
    return P.open_on(sw, doc, on)


def _p2(ctx, uv):
    i, off, sf = ctx
    return sf.to_2d(P.world(i, off, uv))[:2]


def spline(doc, ctx, pts, closed=True):
    sm = doc.SketchManager
    sm.AddToDB = True
    data = []
    for uv in pts:
        q = _p2(ctx, uv)
        data += [q[0], q[1], 0.0]
    if closed:
        data += data[:3]
    sp = s.retry(lambda: sm.CreateSpline2(s.darr(data), True))
    sm.AddToDB = False
    if sp is None:
        raise RuntimeError("spline failed")
    return sp


def poly(doc, ctx, pts, closed=True):
    sm = doc.SketchManager
    sm.AddToDB = True
    n = len(pts)
    segs = []
    for k in range(n if closed else n - 1):
        a, b = _p2(ctx, pts[k]), _p2(ctx, pts[(k + 1) % n])
        segs.append(s.retry(lambda a=a, b=b: sm.CreateLine(a[0], a[1], 0, b[0], b[1], 0)))
    sm.AddToDB = False
    if any(x is None for x in segs):
        raise RuntimeError("polyline failed")
    return segs


def circle(doc, ctx, c, d):
    sm = doc.SketchManager
    sm.AddToDB = True
    q = _p2(ctx, c)
    r = s.retry(lambda: sm.CreateCircleByRadius(q[0], q[1], 0, d / 2 * MM))
    sm.AddToDB = False
    return r


def close(doc):
    return P._sketch_feature(doc)


# ---------------------------------------------------------------- shapes
def airfoil(chord, t_rel, m=10, camber=0.0):
    """Closed thin airfoil (x along the chord 0..chord, y thickness): the NACA four-digit
    thickness polynomial with an optional parabolic camber line, as polygon points."""
    up, lo = [], []
    for k in range(m + 1):
        x = (1 - math.cos(math.pi * k / m)) / 2  # cosine spacing
        yt = 5 * t_rel * (0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3
                          - 0.1036 * x ** 4) + 0.006 * x  # blunt TE: no tiny closing segment
        yc = camber * 4 * x * (1 - x)
        up.append((x * chord, (yc + yt) * chord))
        lo.append((x * chord, (yc - yt) * chord))
    pts = up[::-1] + lo[1:]
    return pts[:-1] if pts[0] == pts[-1] else pts


def rotate2(pts, ang_deg, about=(0.0, 0.0)):
    a = math.radians(ang_deg)
    c, sn = math.cos(a), math.sin(a)
    return [(about[0] + (u - about[0]) * c - (v - about[1]) * sn,
             about[1] + (u - about[0]) * sn + (v - about[1]) * c) for u, v in pts]


def shift(pts, du, dv):
    return [(u + du, v + dv) for u, v in pts]


def free_vortex_stagger(r, r_hub, beta_hub_deg):
    """Blade stagger at radius r for free-vortex flow, tan(beta(r)) = (r / r_hub) tan(beta_hub)
    (axial velocity constant, swirl proportional to 1 / r). Degrees."""
    return math.degrees(math.atan(r / r_hub * math.tan(math.radians(beta_hub_deg))))


# ---------------------------------------------------------------- features
def loft(sw, doc, sections, merge=True, closed=False):
    """sections: [(on, kind, pts)] with kind 'spline' | 'poly'. Returns the feature."""
    feats = []
    for on, kind, pts in sections:
        ctx = sketch(sw, doc, on)
        (spline if kind == "spline" else poly)(doc, ctx, pts)
        feats.append(close(doc))
    doc.ClearSelection2(True)
    for f in feats:
        f.Select2(True, 1)
    f = doc.FeatureManager.InsertProtrusionBlend(closed, True, False, 1.0, 0, 0, 0.0, 0.0, False,
                                                 False, False, 0.0, 0.0, 0, merge, True, True)
    if f is None:
        raise RuntimeError(f"loft failed ({len(sections)} sections starting {sections[0][0]})")
    return f


def extrude(sw, doc, on, kind, pts, depth, direction="mid", cut=False):
    """Extrude a 'circle' ([centre, diameter]), 'poly' or 'spline' sketch on plane `on`."""
    ctx = sketch(sw, doc, on)
    if kind == "circle":
        circle(doc, ctx, pts[0], pts[1])
    else:
        (spline if kind == "spline" else poly)(doc, ctx, pts)
    i, off, sf = ctx
    return P.extrude(doc, sf, i, {"depth": depth, "dir": direction, "cut": cut}, False)


def revolve_x(sw, doc, pts, angle=360.0, cut=False, merge=True):
    """Revolve a closed (x, r) profile drawn on Z=0 about the X axis (r = y >= 0)."""
    ctx = sketch(sw, doc, "Z=0")
    poly(doc, ctx, pts)
    sm = doc.SketchManager
    a, b = _p2(ctx, (min(p[0] for p in pts) - 1, 0)), _p2(ctx, (max(p[0] for p in pts) + 1, 0))
    sm.AddToDB = True
    cl = sm.CreateCenterLine(a[0], a[1], 0, b[0], b[1], 0)
    sm.AddToDB = False
    if cl is None:
        raise RuntimeError("centre line failed")
    s.close_sketch_and_select(doc)
    f = doc.FeatureManager.FeatureRevolve2(True, True, False, cut, False, False, 0, 0,
                                           math.radians(angle), 0, False, False, 0, 0, 0, 0, 0,
                                           merge, True, True)
    if f is None:
        raise RuntimeError("revolve failed")
    return f


def circular(doc, feats, n, axis="X", angle=360.0, equal=True):
    """Circular pattern of features (list) about a default axis."""
    ax = P.axis_entity(doc, axis).Name
    doc.ClearSelection2(True)
    s.select(doc, ax, "AXIS", True, 1)
    for f in feats:
        if not f.Select2(True, 4):
            raise RuntimeError("seed select failed")
    fm = doc.FeatureManager
    ang = math.radians(angle)
    f = fm.FeatureCircularPattern5(n, ang, False, "", False, equal, False, False, False, False, 1,
                                   0, "", False)
    if f is None:
        doc.ClearSelection2(True)
        s.select(doc, ax, "AXIS", True, 1)
        for f0 in feats:
            f0.Select2(True, 4)
        f = fm.FeatureCircularPattern4(n, ang, False, "", False, equal, False)
    if f is None:
        raise RuntimeError("circular pattern failed")
    return f


# ---------------------------------------------------------------- output
def colour(doc, rgb):
    """Part appearance colour (0..1 floats), applied to the whole part."""
    props = list(doc.MaterialPropertyValues or [rgb[0], rgb[1], rgb[2], 1, 1, 0.5, 0.4, 0, 0])
    props[0:3] = rgb
    doc.MaterialPropertyValues = s.darr(props)


def tight_box(doc):
    """Exact extremes of the solid bodies (GetBodyBox is loose on B-spline lofts), mm."""
    lo, hi = [1e9] * 3, [-1e9] * 3
    for b in P.bodies(doc):
        tb = s.typed(b, "IBody2")
        for i in range(3):
            d = [0.0, 0.0, 0.0]
            d[i] = 1.0
            p = tb.GetExtremePoint(d[0], d[1], d[2])
            q = tb.GetExtremePoint(-d[0], -d[1], -d[2])
            hi[i] = max(hi[i], p[1 + i] / MM)
            lo[i] = min(lo[i], q[1 + i] / MM)
    return [round(x, 2) for x in lo + hi]


def save(sw, doc, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + (".SLDPRT" if doc.GetType() == 1 else ".SLDASM"))
    doc.EditRebuild3()
    ok = doc.SaveAs3(path, 0, s.SW_SAVE_SILENT)
    if ok != 0:
        raise RuntimeError(f"save failed ({ok}): {path}")
    return path


def picture(doc, path, view="*Isometric"):
    """Shaded picture of the document from a named view, reference geometry hidden."""
    doc.Extension.SetUserPreferenceToggle(198, 0, True)   # swViewDisplayHideAllTypes
    doc.ClearSelection2(True)
    doc.ShowNamedView2(view, -1)
    doc.ViewZoomtofit2()
    doc.GraphicsRedraw2()
    ok = doc.SaveAs3(path, 0, s.SW_SAVE_SILENT)
    return ok == 0 and os.path.exists(path)


def report(doc, label):
    mp = s.mass_props(doc)
    return {"part": label, "bodies": len(P.bodies(doc)),
            "volume_cm3": round(mp["volume"] * 1e6, 2), "box_mm": tight_box(doc)}


def run_part(builder, name, colour_rgb=None, picture_path=None):
    """Build a part with builder(sw, doc) in a new document, save it under models/, report its
    bodies, volume and box, and optionally save an isometric picture."""
    sw = s.connect()
    old = sw.GetUserPreferenceToggle(P.INPUT_DIM_ON_CREATE)
    sw.SetUserPreferenceToggle(P.INPUT_DIM_ON_CREATE, False)
    ses = s.Session(sw)
    try:
        doc = s.new_part(sw)
        builder(sw, doc)
        if colour_rgb:
            colour(doc, colour_rgb)
        path = save(sw, doc, name)
        info = report(doc, name)
        info["path"] = path
        if picture_path:
            info["picture"] = picture(doc, picture_path)
        print(info, flush=True)
        return info
    finally:
        sw.SetUserPreferenceToggle(P.INPUT_DIM_ON_CREATE, old)
        ses.close_new()
