"""Score the photo-to-model exam: build each spec from photo_exam_specs.py and compare with the
dataset truth (volume and sorted bounding-box extents; the truth was not used to write the specs
apart from the single largest dimension). Pass: every extent within 10 % and volume within 20 %.
For several separate bodies only the volume is scored (their placement is a guess).

    python tests/photo_exam.py                 (photo exam)
    python tests/photo_exam.py drawing_exam_specs   (drawing exam, same scoring)
"""
import glob
import importlib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import swlib as s  # noqa: E402
import partspec  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "f360")
MM = 0.001


def truth(name):
    path = glob.glob(os.path.join(DATA, "**", name + ".json"), recursive=True)[0]
    d = json.load(open(path, encoding="utf-8"))
    pr = d["properties"]
    bb = pr["bounding_box"]
    ext = sorted((bb["max_point"][k] - bb["min_point"][k]) * 10 for k in "xyz")
    return pr.get("volume", 0) * 1000, ext  # cm^3 -> mm^3, cm -> mm


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    SPECS = importlib.import_module(sys.argv[1] if len(sys.argv) > 1 else "photo_exam_specs").SPECS
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    ses.close_new()
    passed = 0
    for name, spec in SPECS.items():
        vol_t, ext_t = truth(name)
        try:
            doc = partspec.build(sw, spec, log=lambda *_: None)
        except Exception as e:
            print(f"ERR  {name}: {type(e).__name__}: {e}")
            ses.close_new()
            continue
        vol = s.mass_props(doc)["volume"] / MM ** 3
        b = s.part_box(doc)
        ext = sorted((b[i + 3] - b[i]) / MM for i in range(3))
        nb = len(partspec.bodies(doc))
        ev = abs(vol - vol_t) / vol_t
        ee = max(abs(a - t) / t for a, t in zip(ext, ext_t))
        ok = ev < 0.20 and (nb > 1 or ee < 0.10)
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'} {name}: volume {vol:.1f} vs {vol_t:.1f} ({ev:+.1%}), "
              f"extents {[round(x, 2) for x in ext]} vs {[round(x, 2) for x in ext_t]} "
              f"(worst {ee:.1%}), bodies {nb}")
        sw.CloseDoc(doc.GetTitle())
    print(f"\n{passed}/{len(SPECS)} passed")


if __name__ == "__main__":
    main()
