"""Rebuild many Fusion 360 Gallery designs in SolidWorks and log how each compares.

Usage: python f360_batch.py [count] [--offset N] [--stride K] [--save]
Reads data/f360/survey.json (supported designs, simplest first), writes results/batch_*.csv.
"""
import csv
import json
import os
import sys
import time
import traceback

import f360_build as fb
import swlib as s

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "f360")
RESULTS = os.path.join(HERE, "..", "results")


def arg(name, default):
    if name in sys.argv:
        return int(sys.argv[sys.argv.index(name) + 1])
    return default


def main():
    pos = [a for a in sys.argv[1:] if not a.startswith("--") and not sys.argv[sys.argv.index(a) - 1].startswith("--")]
    count = int(pos[0]) if pos else 50
    offset, stride = arg("--offset", 0), arg("--stride", 1)
    save = "--save" in sys.argv
    names = json.load(open(os.path.join(DATA, "survey.json")))[offset::stride][:count]
    os.makedirs(RESULTS, exist_ok=True)
    out = os.path.join(RESULTS, f"batch_{time.strftime('%Y%m%d_%H%M%S')}.csv")
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    tally = {"OK": 0, "MISMATCH": 0, "UNSUPPORTED": 0, "ERROR": 0}
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "status", "vol_rel", "area_rel", "bbox_abs_cm", "seconds", "detail"])
        for i, name in enumerate(names, 1):
            t0 = time.time()
            data = json.load(open(os.path.join(DATA, "json", name), encoding="utf-8"))
            row = [name]
            try:
                doc = fb.build(sw, data, log=lambda *a: None)
                ok, info = fb.compare(doc, data)
                status = "OK" if ok else "MISMATCH"
                row += [status, f"{info['vol_rel']:.2e}", f"{info['area_rel']:.2e}", f"{info['bbox_abs_cm']:.2e}"]
                detail = "" if ok else f"got vol {info['got']['volume']:.4f} want {info['want']['volume']:.4f}"
                if save:
                    doc.SaveAs3(os.path.join(HERE, "..", "models", "f360", name[:-5] + ".SLDPRT"), 0, s.SW_SAVE_SILENT)
            except fb.Unsupported as e:
                status, detail = "UNSUPPORTED", str(e)
                row += [status, "", "", ""]
            except Exception as e:  # noqa: BLE001 - log and keep going
                status = "ERROR"
                tb = traceback.extract_tb(e.__traceback__)[-1]
                detail = f"{type(e).__name__}: {e} @ {os.path.basename(tb.filename)}:{tb.lineno}"
                row += [status, "", "", ""]
            finally:
                ses.close_new()
            tally[status] += 1
            row += [f"{time.time() - t0:.1f}", detail]
            w.writerow(row)
            fh.flush()
            print(f"[{i}/{len(names)}] {status:11} {name} {detail}", flush=True)
    print("\n", tally, "->", out)


if __name__ == "__main__":
    main()
