"""Drawing-to-model exam, step 1: rebuild dataset parts, make an ISO drawing of each with
auto-dimensions, and export it as a PNG. Step 2 (a person or the agent) reads ONLY the PNG and
writes a part spec in drawing_exam_specs.py; drawing_exam.py then scores it against the truth.

    python tests/drawing_exam_prep.py <reconstruction json> ...

Prints nothing about the part except where the PNG is.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import swlib as s  # noqa: E402
import f360_build  # noqa: E402
import drawing  # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, "..", "..", "models", "drawing_exam"))
AUTODIM_ALL, BASELINE, BELOW, LEFT = 1, 1, -1, -1


def autodimension(doc):
    """Ordinate/baseline dimensions on every view (the rebuilt parts have no sketch dimensions)."""
    n = 0
    v = doc.GetFirstView().GetNextView()
    while v:
        doc.ActivateView(v.Name)
        doc.ClearSelection2(True)
        r = doc.AutoDimension(AUTODIM_ALL, BASELINE, BELOW, BASELINE, LEFT)
        n += v.GetDisplayDimensionCount()
        print(f"  {v.Name}: AutoDimension -> {r}, {v.GetDisplayDimensionCount()} dimensions")
        v = v.GetNextView()
    return n


def main():
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    os.makedirs(OUT, exist_ok=True)
    for path in sys.argv[1:]:
        name = os.path.splitext(os.path.basename(path))[0]
        ses.close_new()
        data = json.load(open(path, encoding="utf-8"))
        doc = f360_build.build(sw, data, log=lambda *_: None)
        part = os.path.join(OUT, name + ".SLDPRT")
        doc.SaveAs3(part, 0, s.SW_SAVE_SILENT)
        fields = {"title": "Exam part", "identification_number": name[:16], "legal_owner": "TEST",
                  "creator": "TEST", "approval_person": "TEST", "document_type": "Exam",
                  "sheet_number": "1", "mass": ""}  # no mass: with no material it gives the volume
        ddoc, out = drawing.make_drawing(sw, part, "ISO", fields, os.path.join(OUT, name), pdf=False,
                                         log=lambda *a: None, auto_dims=True)
        t = s.typed(ddoc.Extension, "IModelDocExtension")
        old = (sw.GetUserPreferenceToggle(drawing.PREF_USE_SYSTEM_SEPARATOR),
               sw.GetUserPreferenceStringValue(drawing.PREF_SEPARATOR_CHAR))
        sw.SetUserPreferenceToggle(drawing.PREF_USE_SYSTEM_SEPARATOR, False)
        sw.SetUserPreferenceStringValue(drawing.PREF_SEPARATOR_CHAR, ".")
        t.SaveAs3(out["png"], 0, s.SW_SAVE_SILENT, None, None, 0, 0)
        sw.SetUserPreferenceToggle(drawing.PREF_USE_SYSTEM_SEPARATOR, old[0])
        sw.SetUserPreferenceStringValue(drawing.PREF_SEPARATOR_CHAR, old[1])
        print(name, "->", out["png"])
    ses.close_new()


if __name__ == "__main__":
    main()
