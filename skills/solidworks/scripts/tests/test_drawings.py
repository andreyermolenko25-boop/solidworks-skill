"""Make a drawing of one test part under every norm profile, then check each with
check_drawing.py (run as its own process, as a user would). Run with SolidWorks open:
    python tests/test_drawings.py [ISO PN-EN-ISO ASME]

The names in the title block are placeholders marked TEST: real drawings get the names the user
gives (the skill never invents who drew, checked or approved a part).
"""
import datetime
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import swlib as s  # noqa: E402
import partspec  # noqa: E402
import drawing  # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, "..", "..", "models", "drawing_test"))
BRACKET = {"material": "AISI 1020", "features": [
    {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [0, 0, 80, 50]}], "depth": 8},
    {"type": "extrude", "on": "+Z face", "sketch": [{"rect": [-34, 0, 12, 50]}], "depth": 32},
    # M6 clearance, normal fit (ISO 273: 6.6 mm) through the Hole Wizard, so the drawing gets
    # SolidWorks' own hole callout "4× ⌀6,6 THRU"
    {"type": "wizard", "kind": "clearance", "size": "M6", "on": "+Z face",
     "at": [[10, 15], [10, -15], [30, 15], [30, -15]]},
    {"type": "fillet", "r": 3, "edges": {"parallel": "Y"}},
]}


def fields(key):
    today = datetime.date.today().isoformat()
    f = {"title": "Bracket" if key != "PN-EN-ISO" else "Wspornik",
         "identification_number": "TEST-001", "legal_owner": "TEST", "revision_index": "A",
         "date_of_issue": today, "sheet_number": "1", "number_of_sheets": "1",
         "document_type": "Part drawing", "material": "AISI 1020",
         "creator": "TEST Creator", "creator_date": today,
         "checker": "TEST Checker", "checker_date": today,
         "approval_person": "TEST Approver", "approval_person_date": today,
         "tolerance_block": "DIMENSIONS IN MM, ISO 2768-m"}
    return f


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Polish text on a cp1252 console
    keys = sys.argv[1:] or ["ISO", "PN-EN-ISO", "ASME"]
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    ses.close_new()
    os.makedirs(OUT, exist_ok=True)
    part_path = os.path.join(OUT, "bracket.SLDPRT")
    doc = partspec.build(sw, BRACKET, log=lambda *_: None)
    doc.SaveAs3(part_path, 0, s.SW_SAVE_SILENT)
    print("part", part_path, s.mass_props(doc))
    results = {}
    for key in keys:
        out_dir = os.path.join(OUT, key)
        try:
            ddoc, out = drawing.make_drawing(sw, part_path, key, fields(key), out_dir, pdf=True,
                                              log=lambda *a: print("   ", *a))
            print("   ", out)
            path = out["drawing"]
            sw.CloseDoc(ddoc.GetTitle())
            p = subprocess.run([sys.executable, os.path.join(HERE, "..", "check_drawing.py"), path],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=300)
            print(p.stdout.strip(), p.stderr.strip()[-800:])
            results[key] = "OK" if p.returncode == 0 else "CHECK FAILED"
        except Exception as e:  # report and go on with the next norm
            results[key] = f"ERROR {type(e).__name__}: {e}"
        print(key, results[key])
        ses.close_new()  # drawings of all norms are called bracket.SLDDRW
    print(json.dumps(results, indent=1))
    return 0 if all(v == "OK" for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
