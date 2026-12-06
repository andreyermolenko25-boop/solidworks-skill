"""Check a SolidWorks drawing against the norm profile it was made for (norms/profiles.json).

Reads the drawing itself, not what the agent meant to do: sheet size, projection method, scale,
drafting standard, units, decimal marker, title-block fields (required, format, length),
signatures (creator / approval, and checker where the profile has one), projection symbol and
frame presence. Exit code 0 only when every check passes.

    python check_drawing.py <drawing.SLDDRW> [--profile ISO]   (default: NORM_PROFILE in the file)
"""
import os
import re
import sys

import swlib as s
from drawing import load_profile, sheet_sizes, title_block_cells, MM, PREF_DIM_STANDARD, PREF_UNITS_LINEAR, \
    PREF_SEPARATOR_CHAR, STD

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def props(doc):
    cpm = doc.Extension.CustomPropertyManager("")
    names = cpm.GetNames() or ()
    out = {}
    t = s.typed(cpm, "ICustomPropertyManager")
    for n in names:
        r = t.Get6(n, False, "", "", False, False)
        out[n] = r[2] if isinstance(r, tuple) else ""
    return out


def sheet_notes(doc):
    """Texts of the notes on the sheet (not inside views)."""
    texts = []
    v = doc.GetFirstView()
    n = v.GetFirstNote() if v else None
    while n:
        texts.append(n.GetText())
        n = n.GetNext()
    return texts


def check(doc, profile_key=None):
    pr = props(doc)
    key = profile_key or pr.get("NORM_PROFILE")
    if not key:
        return [("profile", False, "no NORM_PROFILE in the drawing and none given")]
    p = load_profile(key)
    res = []
    ok = lambda name, cond, detail="": res.append((name, bool(cond), detail))
    ok("profile recorded", pr.get("NORM_PROFILE") == key, f"file says {pr.get('NORM_PROFILE')!r}")

    sheet = doc.GetCurrentSheet()
    sp = sheet.GetProperties2()  # paper, template, scale1, scale2, firstAngle, width, height, ...
    W, H, first = sp[5], sp[6], bool(sp[4])
    sizes = sheet_sizes(p)
    match = [n for n, (w, h, _) in sizes.items() if abs(w - W) < 0.5 * MM and abs(h - H) < 0.5 * MM]
    ok("sheet size from the norm", match, f"{W / MM:.1f}x{H / MM:.1f} mm")
    ok("projection method", first == (p["projection"] == "first_angle"),
       "first angle" if first else "third angle")
    sc = f"{sp[2]:g}:{sp[3]:g}"
    allowed = p.get("scales_allowed")
    ok("scale allowed", (sc in allowed) if allowed else True, sc)
    ok("scale in title block matches sheet", pr.get("NORM_scale") == sc, f"{pr.get('NORM_scale')} vs {sc}")

    std = doc.Extension.GetUserPreferenceInteger(PREF_DIM_STANDARD, 0)
    want = STD.get(p.get("solidworks_drafting_standard", "ISO"), 2)
    ok("drafting standard", std == want, f"{std} (want {want})")
    if p.get("units") == "mm":
        ok("units mm", doc.Extension.GetUserPreferenceInteger(PREF_UNITS_LINEAR, 0) == 0)
    # an application option in SolidWorks, not saved in the drawing: drawing.py records the marker
    # it exported with (SLDDRW + PDF) as NORM_decimal_marker
    sep = pr.get("NORM_decimal_marker")
    want_sep = "," if p.get("decimal_marker") == "comma" else "."
    ok("decimal marker used for export", sep == want_sep, repr(sep))

    notes = sheet_notes(doc)
    for f in p["fields"]:
        k = f["key"]
        v = pr.get("NORM_" + k, "")
        if f.get("required"):
            ok(f"field {k} filled", v.strip(), repr(v))
            ok(f"field {k} on the sheet", any(v and v in t for t in notes), f["label"])
        if v and f.get("max_chars"):
            ok(f"field {k} length <= {f['max_chars']}", len(v) <= f["max_chars"], v)
        if v and k.startswith("date"):
            ok(f"field {k} format YYYY-MM-DD", DATE.match(v), v)
        if f.get("required") and f["key"] != "title":
            ok(f"label {f['label']!r} on the sheet", any(f["label"] == t for t in notes))
    for role in ("creator", "approval_person") + (("checker",) if any(
            f["key"] == "checker" for f in p["fields"]) else ()):
        name = pr.get("NORM_" + role, "")
        date = pr.get(f"NORM_{role}_date") or pr.get("NORM_date_of_issue", "")
        ok(f"signature {role}", name and any(name in t for t in notes) and DATE.match(date)
           and any(date in t for t in notes), f"{name} {date}")

    # views: dimensioned, inside the frame, clear of the title block and of each other
    # (added after a drawing passed every other check with no dimensions and a view on the frame)
    margin_l = p.get("frame_margin_mm", {}).get("filing_edge_left", 20) * MM
    margin = p.get("frame_margin_mm", {}).get("other_edges", 10) * MM
    _, tbw, tbh = title_block_cells(p, W)
    tb = (W - margin - tbw, margin, W - margin, margin + tbh)
    boxes, n_dims = [], 0
    v = doc.GetFirstView().GetNextView()
    stray = []
    while v:
        n_dims += v.GetDisplayDimensionCount()
        for dd in (v.GetDisplayDimensions() or ()):
            x, y = tuple(dd.GetAnnotation().GetPosition())[:2]
            if not (margin_l < x < W - margin and margin < y < H - margin) or \
                    (tb[0] < x < tb[2] and tb[1] < y < tb[3]):
                stray.append(f"{x / MM:.0f},{y / MM:.0f}")
        boxes.append((v.Name, tuple(v.GetOutline())))
        v = v.GetNextView()
    ok("views exist", boxes, f"{len(boxes)} views")
    ok("dimensions on the views", n_dims > 0, f"{n_dims} dimensions (completeness is not checked)")
    ok("dimension texts inside the frame, off the title block", not stray, " ".join(stray))
    over = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    for name, bx in boxes:
        inside = bx[0] >= margin_l and bx[1] >= margin and bx[2] <= W - margin and bx[3] <= H - margin
        ok(f"{name} inside the frame", inside, ", ".join(f"{c / MM:.0f}" for c in bx))
        ok(f"{name} clear of the title block", not over(bx, tb))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            ok(f"{boxes[i][0]} / {boxes[j][0]} do not overlap", not over(boxes[i][1], boxes[j][1]))

    # frame and projection symbol: sketch geometry on the sheet
    sk = doc.GetFirstView().GetSketch() if doc.GetFirstView() else None
    n_lines = n_circ = 0
    for seg in (sk.GetSketchSegments() or ()) if sk else ():
        t = seg.GetType()
        n_lines += t == 0
        n_circ += t == 1
    ok("frame and title block drawn", n_lines >= 8, f"{n_lines} lines")
    if p.get("projection_symbol_required"):
        ok("projection symbol", n_circ >= 2, f"{n_circ} circles")
    return res


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Polish labels on a cp1252 console
    path = os.path.abspath(sys.argv[1])
    key = sys.argv[sys.argv.index("--profile") + 1] if "--profile" in sys.argv else None
    sw = s.connect()
    was_open = sw.GetOpenDocumentByName(path) is not None
    doc = s.ensure_loaded(sw, path)
    res = check(doc, key)
    if not was_open:  # leave SolidWorks as it was (drawings of the same name clash when open)
        sw.CloseDoc(doc.GetTitle())
    bad = [r for r in res if not r[1]]
    for name, good, detail in res:
        print(("PASS " if good else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    print(f"\n{len(res) - len(bad)}/{len(res)} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
