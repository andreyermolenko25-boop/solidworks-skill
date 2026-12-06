"""Norm-driven technical drawing of a part: sheet, projection, views, scale, frame, title block,
signatures, PDF. Everything that a norm fixes comes from norms/profiles.json; the agent asks the
user which profile to use once and passes the same key to every call (check_drawing.py enforces it).

The frame and the title block are drawn by this module (not taken from a SolidWorks sheet
format), so their geometry and fields follow the chosen norm exactly. Field values are also stored
as custom properties NORM_<key> so the checker and later edits can read them back.

    python drawing.py <part.SLDPRT> <profile ISO|PN-EN-ISO|ASME> <fields.json> [--pdf]

fields.json example (dates YYYY-MM-DD; signatures are name + date per role):
    {"title": "Wspornik", "identification_number": "WSP-001", "legal_owner": "Studio X",
     "creator": "A. Kowalski", "checker": "B. Nowak", "approval_person": "C. Wiśniewski",
     "date_of_issue": "2026-12-06", "document_type": "Rysunek wykonawczy",
     "material": "S235JR", "revision_index": "A"}
"""
import datetime
import math
import json
import os
import sys

import swlib as s

HERE = os.path.dirname(os.path.abspath(__file__))
NORMS = os.path.join(HERE, "..", "norms", "profiles.json")
MM = 0.001
INCH = 0.0254
PAPER_ISO = {"A4": 6, "A3": 8, "A2": 9, "A1": 10, "A0": 11}
PAPER_ANSI = {"A": 0, "B": 2, "C": 3, "D": 4, "E": 5}
TEMPLATE_NONE = 13
PREF_DIM_STANDARD, PREF_UNITS_LINEAR, PREF_DEC_PLACES = 13, 47, 49
PREF_USE_SYSTEM_SEPARATOR, PREF_SEPARATOR_CHAR = 82, 46
PREF_TRAILING_ZERO, TRAILING_ZERO_REMOVE = 15, 2  # swDetailingDimTrailingZero
ARRANGE = False  # SolidWorks auto-arrange laid a dimension across another view
STD = {"ISO": 2, "ANSI": 1}
AUTO_FIELDS = ("scale", "sheet_number", "number_of_sheets", "mass", "size")


# ---------- profiles ----------
def load_profile(key):
    data = json.load(open(NORMS, encoding="utf-8"))["profiles"]
    if key not in data:
        raise SystemExit(f"unknown norm profile {key!r}; choose one of {sorted(data)}")
    p = dict(data[key])
    if "inherits" in p:  # child overrides parent
        base = dict(data[p["inherits"]])
        base.update(p)
        p = base
    p["key"] = key
    fields = list(p.get("title_block_fields", []))
    known = {f["key"] for f in fields}
    fields += [f for f in p.get("extra_fields", []) if f["key"] not in known]
    labels = p.get("title_block_labels_pl")
    if labels:
        fields = [dict(f, label=labels.get(f["key"], f["label"])) for f in fields]
    p["fields"] = fields
    return p


def sheet_sizes(p):
    """{name: (width m, height m, paper enum)} for the profile, landscape."""
    if "sheets_mm" in p:
        return {n: (w * MM, h * MM, PAPER_ISO[n]) for n, (w, h) in p["sheets_mm"].items()}
    return {n: (w * INCH, h * INCH, PAPER_ANSI[n]) for n, (w, h) in p["sheets_in"].items()}


def ratio(sc):
    a, b = sc.split(":")
    return float(a) / float(b)


def scales(p):
    if "scales_allowed" in p:
        return sorted(p["scales_allowed"], key=ratio, reverse=True)
    return ["10:1", "5:1", "4:1", "2:1", "1:1", "1:2", "1:4", "1:5", "1:10", "1:20"]


# ---------- layout ----------
def title_block_cells(p, w):
    """Cells (x, y, width, height, field key) in metres from the block's lower-left corner.
    ISO 7200: at most 180 mm wide. Bands from the bottom: facts | signatures | identification | title."""
    W = min(p.get("title_block_max_width_mm", 180), 180) * MM
    r = 9 * MM
    keys = [f["key"] for f in p["fields"]]
    has = lambda k: k in keys
    cells = []
    # bottom band: document facts; above it the signatures in their own, wider band (sharing one
    # band, nine cells of 20 mm left no room for a name and a date under the label)
    facts = [k for k in ("document_type", "scale", "material", "mass", "size", "document_status")
             if has(k)]
    sig = [k for k in ("creator", "checker", "approval_person") if has(k)]
    if facts:
        cw = W / len(facts)
        cells += [(i * cw, 0, cw, r, k) for i, k in enumerate(facts)]
    y0 = r if facts else 0
    if sig:
        cw = W / len(sig)
        cells += [(i * cw, y0, cw, r, k) for i, k in enumerate(sig)]
        y0 += r
    # middle band: owner | id | revision | date | sheet
    row2 = [k for k in ("legal_owner", "identification_number", "revision_index",
                        "date_of_issue", "sheet_number", "cage_code") if has(k)]
    weights = {"legal_owner": 3, "identification_number": 3}
    tot = sum(weights.get(k, 1.4) for k in row2)
    x = 0.0
    for k in row2:
        cw = W * weights.get(k, 1.4) / tot
        cells.append((x, y0, cw, r, k))
        x += cw
    y0 += r
    # top band: title (+ supplementary title / tolerance block)
    row3 = [k for k in ("title", "supplementary_title", "tolerance_block") if has(k)]
    weights = {"title": 3, "supplementary_title": 2, "tolerance_block": 2}
    tot = sum(weights[k] for k in row3)
    x = 0.0
    for k in row3:
        cw = W * weights[k] / tot
        cells.append((x, y0, cw, 1.5 * r, k))
        x += cw
    return cells, W, y0 + 1.5 * r


CHAR_W = 0.75  # character width / text height, with margin (0.62 overflowed on exported PNGs)


def fit(text, cell_w, h, pad=2 * MM):
    """Largest height <= h at which text fits in the cell's width."""
    if not text:
        return h
    return min(h, (cell_w - pad) / (CHAR_W * len(text)))


# ---------- drawing primitives on the sheet ----------
class Sheet:
    """Lines, circles and notes on the sheet, in sheet metres. Sketch geometry on a sheet is drawn
    in MODEL space of the sheet, i.e. multiplied by the sheet scale (a 1:2 sheet drew the frame at
    half size), so geometry is divided by the scale; notes are not scaled."""

    def __init__(self, doc, scale=1.0):
        self.doc, self.sm, self.k = doc, doc.SketchManager, scale

    def line(self, x1, y1, x2, y2):
        k = self.k
        self.sm.CreateLine(x1 / k, y1 / k, 0, x2 / k, y2 / k, 0)

    def rect(self, x1, y1, x2, y2):
        for a in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)):
            self.line(*a)

    def circle(self, x, y, r):
        k = self.k
        self.sm.CreateCircleByRadius(x / k, y / k, 0, r / k)

    def text(self, s_, x, y, h):
        n = self.doc.CreateText2(s_, x, y, 0, h, 0)
        if n is None:
            raise RuntimeError(f"CreateText2 failed for {s_!r}")
        return n


def projection_symbol(sh, x, y, first_angle, h=10 * MM):
    """ISO 5456-2 projection symbol with lower-left at (x, y): a truncated cone seen from the front
    (trapezoid, small end on the LEFT in both methods) and from its left end (two circles).
    First angle: the left view goes to the right -> trapezoid, then circles.
    Third angle: the left view goes to the left  -> circles, then trapezoid.
    (Version 1 of this function had them swapped; the checker had passed it.)"""
    d1, d2, L = h, h / 2, 1.2 * h
    gap = 0.4 * h
    if first_angle:
        cone_x, circ_x = x, x + L + gap + d1 / 2
    else:
        circ_x, cone_x = x + d1 / 2, x + d1 + gap
    cy = y + h / 2
    small, big = cone_x, cone_x + L
    sh.line(big, cy - d1 / 2, big, cy + d1 / 2)
    sh.line(small, cy - d2 / 2, small, cy + d2 / 2)
    sh.line(big, cy + d1 / 2, small, cy + d2 / 2)
    sh.line(big, cy - d1 / 2, small, cy - d2 / 2)
    sh.circle(circ_x, cy, d1 / 2)
    sh.circle(circ_x, cy, d2 / 2)
    return L + gap + d1


# ---------- dimension placement ----------
ROW0, ROW = 8 * MM, 7 * MM  # first row of dimensions from the view, then spacing between rows


def dim_orientation(dd, k):
    """'h' (measures along x), 'v' (along y) or None (radius, diameter, angle). Linear dimensions
    report type 2 for both, so look at the extension lines: two vertical lines as far apart as
    the value (at sheet scale) make a horizontal dimension. (The dimension line itself is split
    around the text under ANSI, so its length is no guide.)"""
    t = dd.Type2
    if t == 11:
        return "h"
    if t == 12:
        return "v"
    if t != 2:
        return None
    want = dd.GetDimension2(0).SystemValue * k
    xs, ys = [], []
    data = dd.GetAnnotation().GetDisplayData()
    for i in range(data.GetLineCount()):
        ln = data.GetLineAtIndex3(i)
        x1, y1, x2, y2 = ln[4], ln[5], ln[7], ln[8]
        if abs(x2 - x1) < 1e-6 and abs(y2 - y1) > 1e-6:
            xs.append(x1)
        elif abs(y2 - y1) < 1e-6 and abs(x2 - x1) > 1e-6:
            ys.append(y1)
    near = lambda cs: any(abs(abs(p - q) - want) < 0.3 * MM for p in cs for q in cs)
    if near(xs):
        return "h"
    if near(ys):
        return "v"
    return None


def span(dd, ori, k=None):
    """Positions (mm, rounded) of a linear dimension's two extension lines along its direction."""
    data = dd.GetAnnotation().GetDisplayData()
    cs = []
    for i in range(data.GetLineCount()):
        ln = data.GetLineAtIndex3(i)
        x1, y1, x2, y2 = ln[4], ln[5], ln[7], ln[8]
        if ori == "h" and abs(x2 - x1) < 1e-6 and abs(y2 - y1) > 1e-6:
            cs.append(x1)
        if ori == "v" and abs(y2 - y1) < 1e-6 and abs(x2 - x1) > 1e-6:
            cs.append(y1)
    if k is not None:  # keep the pair that is as far apart as the value
        want = dd.GetDimension2(0).SystemValue * k
        pairs = [(p, q) for p in cs for q in cs if abs((q - p) - want) < 0.3 * MM]
        if pairs:
            cs = list(pairs[0])
    return tuple(sorted(set(round(c / MM, 1) for c in cs)))


def arrange_dims(vv, k, h_side, v_side, log=print):
    """Put a view's linear dimensions in rows outside it, smallest nearest (ISO 129-1 practice):
    horizontal ones above or below (h_side), vertical ones left or right (v_side). A second
    dimension with the same value and direction in the view is hidden as a duplicate."""
    o = vv.GetOutline()
    rows = {"h": [], "v": []}
    seen = set()
    radial = []
    for dd in (vv.GetDisplayDimensions() or ()):
        ori = dim_orientation(dd, k)
        if ori is None:
            radial.append(dd)
            continue
        val = round(dd.GetDimension2(0).SystemValue, 7)
        key = (ori, val, span(dd, ori, k))
        if key in seen:  # e.g. the same edge dimensioned in two sketches
            dd.GetAnnotation().Visible = 3  # swAnnotationHidden
            continue
        seen.add(key)
        rows[ori].append((val, dd))
    for ori, items in rows.items():
        items.sort(key=lambda t: t[0])
        for i, (val, dd) in enumerate(items):
            a = dd.GetAnnotation()
            x, y = tuple(a.GetPosition())[:2]
            off = ROW0 + ROW * i
            sp = span(dd, ori, k)
            mid = (sp[0] + sp[-1]) / 2 * MM if sp else None  # text centred between extension lines
            if ori == "h":
                y = o[1] - off if h_side == "below" else o[3] + off
                x = mid if mid is not None else x
            else:
                x = o[0] - off if v_side == "left" else o[2] + off
                y = mid if mid is not None else y
            a.SetPosition2(x, y, 0)
    # radius / diameter callouts: beyond the horizontal rows on the free side, to the right
    n_h = len(rows["h"])
    for i, dd in enumerate(radial):
        a = dd.GetAnnotation()
        y = (o[3] + ROW0 + ROW * (n_h + i)) if h_side == "above" else (o[1] - ROW0 - ROW * (n_h + i))
        a.SetPosition2(o[2] + ROW0, y, 0)


# ---------- main entry ----------
DIM_RADIAL, DIM_DIAMETER = 5, 6  # swDimensionType_e


def _cylinders(part):
    """[(radius m, axis origin, axis direction)] of the part's cylindrical faces."""
    out = []
    for b in part.GetBodies2(s.SW_SOLID_BODY, True) or ():
        for f in b.GetFaces() or ():
            srf = f.GetSurface()
            if srf.IsCylinder():
                c = srf.CylinderParams
                out.append((c[6], tuple(c[0:3]), tuple(c[3:6])))
    return out


def hole_callouts(sw, doc, views, part, log=print):
    """SolidWorks' own hole callout ("4× ⌀6,6 THRU", counted by SolidWorks) for every Hole Wizard
    feature, in the first view that sees its holes as circles. The callout belongs to the drawing
    and follows the part, which stays untouched. The part's own diameter dimension of those
    holes, if one was inserted, leaves the drawing. Returns the callouts made."""
    mu = sw.GetMathUtility()
    made = []
    f = part.FirstFeature()
    while f:
        if f.GetTypeName2() == "HoleWzd":
            cyl = []
            for face in f.GetFaces() or ():
                srf = face.GetSurface()
                if srf.IsCylinder():
                    c = srf.CylinderParams
                    cyl.append((c[6], tuple(c[0:3]), tuple(c[3:6])))
            if cyl:
                r, o, axis = min(cyl)  # the smallest bore: the clearance / tap drill
                for vv in views:
                    if vv is None:
                        continue
                    xf = vv.ModelToViewTransform
                    d = tuple(mu.CreateVector(s.darr(axis)).MultiplyTransform(xf).ArrayData)
                    if abs(d[2]) < 0.999 * math.sqrt(sum(x * x for x in d)):
                        continue  # seen from the side here
                    fx, fy = tuple(mu.CreatePoint(s.darr(o)).MultiplyTransform(xf).ArrayData)[:2]
                    R = r * vv.ScaleDecimal
                    doc.ActivateView(vv.Name)
                    doc.ClearSelection2(True)
                    # on the circle at 45°, clear of the centre-mark lines
                    if not doc.Extension.SelectByID2("", "EDGE", fx + R * 0.7071, fy + R * 0.7071, 0,
                                                     False, 0, s.NOTHING, 0):
                        log(f"  hole callout: could not pick the edge of {f.Name} in {vv.Name}")
                        continue
                    dd = doc.AddHoleCallout2(fx + 10 * MM, fy + 10 * MM, 0)
                    doc.ClearSelection2(True)
                    if dd is None:
                        log(f"  hole callout: SolidWorks made none for {f.Name} in {vv.Name}")
                        continue
                    dd.GetAnnotation().Color = 0  # black; SolidWorks draws callouts grey
                    _drop_model_diameters(doc, vv, 2 * r)
                    made.append(dd)
                    break
        f = f.GetNextFeature()
    return made


def _drop_model_diameters(doc, vv, d):
    """Remove from the drawing (not from the part) the model diameter dimensions of size d in vv.
    Annotation.Select3 does not pick model dimensions in a drawing; the name
    "D1@Sketch4@<model>@<view>" does."""
    model = os.path.splitext(os.path.basename(vv.GetReferencedModelName()))[0]
    for dd in vv.GetDisplayDimensions() or ():
        dim = dd.GetDimension2(0)
        if dd.Type2 != DIM_DIAMETER or abs(dim.SystemValue - d) > 1e-7 or dim.DrivenState != 2:
            continue  # 2 = driving: a model dimension
        doc.ClearSelection2(True)
        if doc.Extension.SelectByID2(f"{dim.FullName.rsplit('@', 1)[0]}@{model}@{vv.Name}",
                                     "DIMENSION", 0, 0, 0, False, 0, s.NOTHING, 0):
            doc.EditDelete()
    doc.ClearSelection2(True)


def tidy_round_dims(sw, vv, part, off=7 * MM):
    """Diameter and radius dimensions and hole callouts: the text pulled in next to its feature,
    just outside the view (SolidWorks leaves it far away, with a leader across the sheet). Never
    edit a model dimension's text here (a "4×" prefix): it is shared with the part, so the part
    would change. Hole patterns get their count from hole_callouts instead."""
    cyl = _cylinders(part)
    mu = sw.GetMathUtility()
    xf = vv.ModelToViewTransform
    ox0, oy0, ox1, oy1 = vv.GetOutline()
    cx, cy = (ox0 + ox1) / 2, (oy0 + oy1) / 2
    for dd in vv.GetDisplayDimensions() or ():
        t = dd.Type2
        if t not in (DIM_RADIAL, DIM_DIAMETER):
            continue
        r = dd.GetDimension2(0).SystemValue / (2 if t == DIM_DIAMETER else 1)
        same = [c for c in cyl if abs(c[0] - r) < 1e-7]
        # distinct axes: the origin moved to the point of its axis nearest the model origin
        axes = []
        for _, o, a in same:
            dot = sum(o[i] * a[i] for i in range(3))
            q = tuple(round(o[i] - dot * a[i], 7) for i in range(3))
            if q not in [x[0] for x in axes]:
                axes.append((q, o))
        if not axes:
            continue
        ann = dd.GetAnnotation()
        px, py = tuple(ann.GetPosition())[:2]
        # the feature this callout points at: the leader always runs to the edge the dimension
        # was made on, so take the projected axis whose circle a leader line ends on
        pts = [tuple(mu.CreatePoint(s.darr(o)).MultiplyTransform(xf).ArrayData)[:2] for _, o in axes]
        R = r * vv.ScaleDecimal
        ends = []
        data = ann.GetDisplayData()
        for i in range(data.GetLineCount()):
            ln = data.GetLineAtIndex3(i)
            ends += [(ln[4], ln[5]), (ln[7], ln[8])]
        if ends:
            fx, fy = min(pts, key=lambda q: min(abs(math.hypot(e[0] - q[0], e[1] - q[1]) - R)
                                                for e in ends))
        else:
            fx, fy = min(pts, key=lambda q: (q[0] - px) ** 2 + (q[1] - py) ** 2)
        dx, dy = fx - cx, fy - cy
        n = max((dx * dx + dy * dy) ** 0.5, 1e-9)
        dx, dy = dx / n, dy / n
        # walk outwards from the feature until outside the view outline, then a little more
        step, k_ = 1 * MM, 0
        x, y = fx, fy
        while ox0 <= x <= ox1 and oy0 <= y <= oy1 and k_ < 400:
            x, y, k_ = x + dx * step, y + dy * step, k_ + 1
        ann.SetPosition2(x + dx * off, y + dy * off, 0)
        # the anchor is outside, but the text may still reach back over the view (horizontal
        # text with a shoulder): move on until no corner of a text piece is inside
        m = 1 * MM
        for _ in range(40):
            data = ann.GetDisplayData()
            corners = []
            for i in range(data.GetTextCount()):
                tx, ty = tuple(data.GetTextPositionAtIndex(i))[:2]
                h = data.GetTextHeightAtIndex(i)
                corners += [(tx, ty), (tx, ty + h)]
            if not any(ox0 - m <= a <= ox1 + m and oy0 - m <= b <= oy1 + m for a, b in corners):
                break
            x, y = x + dx * step, y + dy * step
            ann.SetPosition2(x + dx * off, y + dy * off, 0)


def make_drawing(sw, part_path, profile_key, fields, out_dir=None, pdf=True, log=print,
                 auto_dims=False):
    p = load_profile(profile_key)
    part_path = os.path.abspath(part_path)
    part = s.ensure_loaded(sw, part_path)
    box = s.part_box(part)  # (xmin, ymin, zmin, xmax, ymax, zmax) m
    ext = [box[3] - box[0], box[4] - box[1], box[5] - box[2]]
    mp = s.mass_props(part)
    first = p["projection"] == "first_angle"
    margin_l = p.get("frame_margin_mm", {}).get("filing_edge_left", 20) * MM
    margin = p.get("frame_margin_mm", {}).get("other_edges", 10) * MM

    # Sheet and scale candidates, best first: smallest sheet, then largest scale, where the three
    # views roughly fit. The real test comes after the views and their dimensions are placed:
    # if anything sticks out of the frame, the next candidate is tried.
    cands = []
    for i, (name, (W, H, paper)) in enumerate(sorted(sheet_sizes(p).items(),
                                                     key=lambda kv: kv[1][0] * kv[1][1])):
        _, tbw, tbh = title_block_cells(p, W)
        usable_w, usable_h = W - margin_l - margin - 20 * MM, H - 2 * margin - tbh - 20 * MM
        for sc in scales(p):
            k = ratio(sc)
            need_w = (ext[0] + ext[2]) * k + 30 * MM
            need_h = (ext[1] + ext[2]) * k + 30 * MM
            if need_w <= usable_w and need_h <= usable_h and k * max(ext) >= 0.04 * min(W, H):
                cands.append((i, name, W, H, paper, sc))
    # Prefer the larger scale, allowing one sheet size up from the smallest sheet that fits (a
    # bracket at 1:1 on A3 reads better than at 1:2 on A4); then the rest as fallbacks.
    if cands:
        smallest = min(c[0] for c in cands)
        near = sorted((c for c in cands if c[0] <= smallest + 1), key=lambda c: (-ratio(c[5]), c[0]))
        cands = near + [c for c in cands if c not in near]
    cands = [c[1:] for c in cands]
    name, (W, H, paper) = max(sheet_sizes(p).items(), key=lambda kv: kv[1][0])
    cands.append((name, W, H, paper, scales(p)[-1]))

    comma = p.get("decimal_marker") == "comma"
    # The decimal marker for dimensions is an APPLICATION option (Tools > Options > System), not
    # stored in the drawing: set it for this drawing's export and put the user's back at the end.
    old_sep = (sw.GetUserPreferenceToggle(PREF_USE_SYSTEM_SEPARATOR),
               sw.GetUserPreferenceStringValue(PREF_SEPARATOR_CHAR))
    sw.SetUserPreferenceToggle(PREF_USE_SYSTEM_SEPARATOR, False)
    sw.SetUserPreferenceStringValue(PREF_SEPARATOR_CHAR, "," if comma else ".")

    for sname, W, H, paper, sc in cands:
        k = ratio(sc)
        log(f"  sheet {sname} {W / MM:.0f}x{H / MM:.0f} mm, scale {sc}, "
            f"{'first' if first else 'third'}-angle projection")
        tpl = sw.GetUserPreferenceStringValue(s.SW_PREF_TEMPLATE_DRAWING)
        doc = sw.NewDocument(tpl, 12, W, H)
        if doc is None:
            raise RuntimeError("NewDocument (drawing) failed")
        s.claim(doc)
        a, b = sc.split(":")
        doc.SetupSheet5("Sheet1", 12, TEMPLATE_NONE, float(a), float(b), first, "", W, H, "Default", True)
        std = p.get("solidworks_drafting_standard", "ISO")
        ext_ = doc.Extension
        ext_.SetUserPreferenceInteger(PREF_DIM_STANDARD, 0, STD.get(std, 2))
        if p.get("units", "mm") == "mm":
            ext_.SetUserPreferenceInteger(PREF_UNITS_LINEAR, 0, 0)

        # views
        views = (doc.Create1stAngleViews2(part_path) if first else doc.Create3rdAngleViews2(part_path))
        if not views:
            raise RuntimeError("standard views were not created")
        frame_x0, frame_y0 = margin_l, margin
        _, tbw, tbh = title_block_cells(p, W)
        area_y0 = frame_y0 + tbh + 10 * MM
        gap = 22 * MM  # room for the dimensions between views
        # Only the front view has an orientation name ("*Front"); projected views return "". Tell
        # them apart by where SolidWorks put them: same x as the front view = top view, same y = side.
        vfront = vtop = vside = None
        others = []
        v = doc.GetFirstView()  # the sheet itself
        v = v.GetNextView() if v else None
        while v:
            if "Front" in (v.GetOrientationName() or ""):
                vfront = v
            else:
                others.append(v)
            v = v.GetNextView()
        if vfront is None:
            raise RuntimeError("no front view")
        fx, fy = vfront.Position
        for vv in others:
            x, y = vv.Position
            if abs(x - fx) < abs(y - fy):
                vtop = vv
            else:
                vside = vv
        # SolidWorks re-scales the sheet when the first view goes in (system option "auto-scale"),
        # which silently undid the chosen scale: set it again, then tie every view to it
        doc.GetCurrentSheet().SetScale(float(a), float(b), True, False)
        for vv in (vfront, vtop, vside):
            if vv is not None:
                vv.UseSheetScale = True
        doc.EditRebuild3()
        got = doc.GetCurrentSheet().GetProperties2()
        if abs(got[2] / got[3] - k) > 1e-9:
            raise RuntimeError(f"sheet scale did not stick: {got[2]}:{got[3]}, wanted {sc}")
        # dimensions defined in the part. 8 (swInsertDimensions) alone inserted nothing: sketch
        # dimensions made by the API are not "marked for drawing", so add marked (32768) and
        # not-marked (524288) ones. Hole Wizard holes are located by their position sketch, whose
        # dimensions come only with swInsertHoleWizardLocationDimensions (131072); their size is
        # in the hole callout (hole_callouts), so not the profile dimensions (65536).
        doc.InsertModelAnnotations3(0, 8 | 32768 | 524288 | 131072, True, True, False, False)
        if auto_dims:  # parts without sketch dimensions (imported / rebuilt): let SolidWorks add them
            vv = doc.GetFirstView().GetNextView()
            while vv:
                doc.ActivateView(vv.Name)
                doc.ClearSelection2(True)
                doc.AutoDimension(1, 1, -1, 1, -1)  # all entities, baseline, below, baseline, left
                vv = vv.GetNextView()
            doc.ClearSelection2(True)
        # no trailing zeros ("50", not "50.00"); then let SolidWorks space the dimensions out
        ext_.SetUserPreferenceInteger(PREF_TRAILING_ZERO, 0, TRAILING_ZERO_REMOVE)
        doc.ClearSelection2(True)
        vv = doc.GetFirstView().GetNextView()
        while vv:
            for dd in (vv.GetDisplayDimensions() or ()):
                dd.GetAnnotation().Select3(True, s.NOTHING)
            vv = vv.GetNextView()
        if ARRANGE:
            doc.Extension.AlignDimensions(0, 0.0)  # swAlignDimensionType_AutoArrange
        doc.ClearSelection2(True)
        # rows of dimensions on the free side of each view (neighbours: first angle has the top view
        # below the front view, third angle above; the side view is always on the right)
        sides = {"front": ("above" if first else "below", "left"),
                 "top": ("below" if first else "above", "left"),
                 "side": ("above" if first else "below", "right")}
        for role, vv in (("front", vfront), ("top", vtop), ("side", vside)):
            if vv is not None:
                arrange_dims(vv, k, *sides[role], log=log)

        hole_callouts(sw, doc, (vfront, vtop, vside), part, log=log)
        for vv in (vfront, vtop, vside):
            if vv is not None:
                tidy_round_dims(sw, vv, part)

        # Layout from each view's FULL box: its outline plus its dimension texts (the outline alone
        # left dimensions on the title block). Top view below the front view (first angle) or above
        # it (third), side view to the right. View.Position is where the MODEL ORIGIN lands, not the
        # view's centre, and projected views move with the front view, so: move the front view, then
        # the top view vertically, the side view horizontally; repeat once to settle.
        pad = 3 * MM

        def full_box(vv):
            o = list(vv.GetOutline())
            for dd in (vv.GetDisplayDimensions() or ()):
                x, y = tuple(dd.GetAnnotation().GetPosition())[:2]
                o = [min(o[0], x - pad), min(o[1], y - pad), max(o[2], x + pad), max(o[3], y + pad)]
            return o

        def move(vv, dx, dy):
            px, py = vv.Position
            vv.Position = s.darr([px + dx, py + dy])

        left = frame_x0 + 6 * MM
        gap = 6 * MM
        for _ in range(2):
            fb = full_box(vfront)
            tb_ = full_box(vtop) if vtop else None
            if first:
                want_bottom = area_y0 + ((tb_[3] - tb_[1]) + gap if tb_ else 0)
            else:
                want_bottom = area_y0
            # the top view is aligned under/over the front view: the left edge is the leftmost of both
            move(vfront, left - min(fb[0], tb_[0] if tb_ else fb[0]), want_bottom - fb[1])
            fb = full_box(vfront)
            if vtop:
                tb_ = full_box(vtop)
                if first:
                    move(vtop, 0, (fb[1] - gap) - tb_[3])
                else:
                    move(vtop, 0, (fb[3] + gap) - tb_[1])
            if vside:
                sb = full_box(vside)
                move(vside, (fb[2] + gap) - sb[0], 0)

        # centre the group of views in the free area (projected views follow the front view);
        # the title block takes the lower right, so the area's x runs to its left edge when the
        # views fit there, else to the frame
        boxes = [full_box(vv) for vv in (vfront, vtop, vside) if vv is not None]
        gx0, gy0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        gx1, gy1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        dx = (frame_x0 + (W - margin)) / 2 - (gx0 + gx1) / 2
        dy = (area_y0 + (H - margin)) / 2 - (gy0 + gy1) / 2
        move(vfront, max(dx, frame_x0 + 6 * MM - gx0), max(dy, area_y0 - gy0))
        # does everything sit inside the frame, above the title block?
        boxes = [full_box(vv) for vv in (vfront, vtop, vside) if vv is not None]
        fits = all(bx[0] >= frame_x0 and bx[2] <= W - margin and bx[1] >= area_y0 - 5 * MM
                   and bx[3] <= H - margin for bx in boxes)
        if fits:
            break
        log(f"  does not fit on {sname} at {sc} (view boxes mm: "
            + "; ".join(",".join(f"{c / MM:.0f}" for c in bx) for bx in boxes)
            + f"; area x {frame_x0 / MM:.0f}-{(W - margin) / MM:.0f}, y {area_y0 / MM:.0f}-{(H - margin) / MM:.0f})")
        sw.CloseDoc(doc.GetTitle())
    else:
        raise RuntimeError("the views do not fit on any sheet of the norm")

    # values the drawing knows itself
    vals = dict(fields)
    vals["decimal_marker"] = "," if comma else "."
    vals.setdefault("scale", sc)
    vals.setdefault("sheet_number", "1/1")
    vals.setdefault("size", sname)
    vals.setdefault("date_of_issue", datetime.date.today().isoformat())
    if mp.get("mass"):
        vals.setdefault("mass", f"{mp['mass']:.3f} kg".replace(".", ",") if comma
                        else f"{mp['mass']:.3f} kg")

    # frame, title block, projection symbol: sketch geometry + notes on the sheet
    doc.EditSheet()
    sh = Sheet(doc, k)
    doc.SketchManager.AddToDB = True
    sh.rect(frame_x0, frame_y0, W - margin, H - margin)
    cells, tbw, tbh = title_block_cells(p, W)
    bx, by = W - margin - tbw, frame_y0
    sh.rect(bx, by, bx + tbw, by + tbh)
    label_of = {f["key"]: f["label"] for f in p["fields"]}
    h_label = 2.5 * MM if "lettering" in p else 0.1 * INCH
    h_value = 3.5 * MM if "lettering" in p else 0.12 * INCH
    for (x, y, w, hh, key) in cells:
        sh.rect(bx + x, by + y, bx + x + w, by + y + hh)
        lab = label_of.get(key, key)
        sh.text(lab, bx + x + 1 * MM, by + y + hh - 0.8 * MM, fit(lab, w, h_label))
        val = str(vals.get(key, "") or "")
        if key in ("creator", "checker", "approval_person") and val:
            # signature: name and date on one line, in the wide signature band
            date = vals.get(key + "_date", vals["date_of_issue"])
            line = f"{val}   {date}"
            sh.text(line, bx + x + 1 * MM, by + y + hh * 0.5, fit(line, w, h_value * 0.85))
        elif key == "title":
            sh.text(val, bx + x + 2 * MM, by + y + hh * 0.55,
                    fit(val, w, 5 * MM if "lettering" in p else 0.18 * INCH))
        elif val:
            sh.text(val, bx + x + 1 * MM, by + y + hh * 0.5, fit(val, w, h_value))
    # projection symbol just left of the title block's top band
    projection_symbol(sh, bx - 40 * MM, by + tbh - 14 * MM, first)
    if p.get("general_tolerance_default"):
        sh.text(p["general_tolerance_default"], bx - 40 * MM, by + 6 * MM, h_value)
    doc.SketchManager.AddToDB = False

    # machine-readable record of the norm and the fields
    cpm = doc.Extension.CustomPropertyManager("")
    cpm.Add3("NORM_PROFILE", 30, p["key"], 2)
    for kk, vv in vals.items():
        cpm.Add3("NORM_" + kk, 30, str(vv), 2)
    doc.EditRebuild3()

    out_dir = out_dir or os.path.dirname(part_path)
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(os.path.abspath(out_dir), os.path.splitext(os.path.basename(part_path))[0])
    t = s.typed(doc.Extension, "IModelDocExtension")
    r1 = t.SaveAs3(base + ".SLDDRW", 0, s.SW_SAVE_SILENT, None, None, 0, 0)
    out = {"drawing": base + ".SLDDRW", "sheet": sname, "scale": sc, "saved": r1}
    if pdf:
        r2 = t.SaveAs3(base + ".PDF", 0, s.SW_SAVE_SILENT, None, None, 0, 0)
        out.update(pdf=base + ".PDF", pdf_saved=r2)
    # a picture to look at before handing the drawing over (the checker cannot see overlaps)
    r3 = t.SaveAs3(base + ".PNG", 0, s.SW_SAVE_SILENT, None, None, 0, 0)
    out.update(png=base + ".PNG", png_saved=r3)
    sw.SetUserPreferenceToggle(PREF_USE_SYSTEM_SEPARATOR, old_sep[0])
    sw.SetUserPreferenceStringValue(PREF_SEPARATOR_CHAR, old_sep[1])
    return doc, out


def main():
    part, key, fields_path = sys.argv[1:4]
    fields = json.load(open(fields_path, encoding="utf-8"))
    sw = s.connect()
    doc, out = make_drawing(sw, part, key, fields, pdf="--pdf" in sys.argv)
    print(out)


if __name__ == "__main__":
    main()
