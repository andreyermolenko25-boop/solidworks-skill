"""Check this SolidWorks installation before real work. Run with SolidWorks open:

    python selftest.py

Reads the release and templates, then builds a few small parts and compares each with a hand
calculation, exports one to STEP and STL, and closes only what it opened (your documents stay
as they are). Paste the output into a bug report. Idea from hjbaard/SolidWorks-MCP's --selftest
and kbedrich/solidworks-agent's preflight (both MIT).
"""
import math
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

PI = math.pi
results = []


def check(name, fn):
    t0 = time.time()
    try:
        detail = fn()
        ok = detail is not False
        results.append(ok)
        print(f"{'OK  ' if ok else 'FAIL'} {name:28} {detail if detail not in (True, None, False) else ''}"
              f"  ({time.time() - t0:.1f} s)", flush=True)
    except Exception as e:  # noqa: BLE001 - report every check
        results.append(False)
        print(f"FAIL {name:28} {type(e).__name__}: {e}", flush=True)


def main():
    if not os.path.exists(os.path.join(HERE, "sw_members.json")):
        sys.exit("scripts/sw_members.json is missing: run python scripts/tools/dump_members.py once")
    import swlib as s
    import partspec
    import export
    from test_partspec import CASES

    try:
        sw = s.connect()
    except Exception:  # noqa: BLE001
        sys.exit("No running SolidWorks found. Start it (and close any dialog) first; this never starts one.")
    ses = s.Session(sw)
    print(f"SolidWorks {sw.RevisionNumber()}  {sw.GetExecutablePath()}")
    print(f"Python {sys.version.split()[0]}; your open documents: {ses.user_docs()} (left alone)\n")

    def templates():
        names = {8: "part", 9: "assembly", 10: "drawing"}
        missing = [n for k, n in names.items() if not os.path.exists(sw.GetUserPreferenceStringValue(k))]
        if missing:
            raise RuntimeError("default template missing: " + ", ".join(missing)
                               + " (Tools > Options > Default Templates)")
        return "part, assembly, drawing templates found"

    def simulation():
        return "loaded" if sw.GetAddInObject("SldWorks.Simulation") is not None else \
            "not loaded (only needed for strength checks: Tools > Add-Ins > SOLIDWORKS Simulation)"

    def build(name):
        feats, want = CASES[name]

        def run():
            doc = partspec.build(sw, {"features": feats}, log=lambda *_: None)
            got = s.mass_props(doc)["volume"] / 1e-9
            rel = abs(got - want) / want
            sw.CloseDoc(doc.GetTitle())
            if rel > 1e-6:
                raise RuntimeError(f"volume {got:.4f} mm3, hand calculation {want:.4f} (rel {rel:.1e})")
            return f"volume {got:.3f} mm3 = hand calculation"
        return run

    def exports():
        doc = partspec.build(sw, {"features": CASES["block"][0]}, log=lambda *_: None)
        out = tempfile.mkdtemp(prefix="sw_selftest_")
        sizes = [export.export(sw, doc, os.path.join(out, "block" + e))["bytes"] for e in (".step", ".stl")]
        sw.CloseDoc(doc.GetTitle())
        return f"STEP {sizes[0]} B, STL {sizes[1]} B in {out}"

    check("templates", templates)
    check("Simulation add-in", simulation)
    try:
        for name in ("block", "hole_blind", "revolve_ring", "fillet_vertical", "pattern_circular",
                     "wizard_clearance", "sweep_round", "loft_square", "mirror_feature"):
            check(f"build {name}", build(name))
        check("export STEP + STL", exports)
    finally:
        ses.close_new()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
