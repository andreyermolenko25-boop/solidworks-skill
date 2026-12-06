"""Each partspec feature against a volume worked out by hand (mm^3). Run with SolidWorks open:
    python tests/test_partspec.py [name ...]
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import swlib as s  # noqa: E402
import partspec  # noqa: E402

PI = math.pi
BLOCK = {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [0, 0, 60, 40]}], "depth": 10}
CASES = {
    "block": ([BLOCK], 60 * 40 * 10),
    "hole_through": ([BLOCK, {"type": "hole", "on": "+Z face", "at": [[0, 0]], "d": 10,
                              "depth": "through"}], 24000 - PI * 25 * 10),
    "hole_blind": ([BLOCK, {"type": "hole", "on": "+Z face", "at": [[10, 5]], "d": 8,
                            "depth": 4}], 24000 - PI * 16 * 4),
    "extrude_minus_mid": ([{"type": "extrude", "on": "Y=5", "sketch": [{"circle": [0, 0, 20]}],
                            "depth": 12, "dir": "mid"}], PI * 100 * 12),
    "revolve_cylinder": ([{"type": "revolve", "on": "Z=0", "sketch": [{"rect": [5, 15, 10, 30]}],
                           "axis": [[0, 0], [0, 30]]}], PI * 100 * 30),
    "revolve_ring": ([{"type": "revolve", "on": "Z=0", "sketch": [{"rect": [25, 0, 10, 8]}],
                       "axis": [[0, -10], [0, 10]]}], PI * (30 ** 2 - 20 ** 2) * 8),
    "fillet_vertical": ([BLOCK, {"type": "fillet", "r": 2, "edges": {"parallel": "Z"}}],
                        24000 - 4 * (4 - PI) * 10),
    "chamfer_top": ([BLOCK, {"type": "chamfer", "d": 1, "edges": {"on": "+Z face"}}],
                    24000 - (0.5 * 200 - 4 / 3)),
    "shell_open_top": ([BLOCK, {"type": "shell", "t": 2, "open": ["+Z face"]}],
                       24000 - 56 * 36 * 8),
    "pattern_linear": ([BLOCK, {"type": "extrude", "on": "+Z face",
                                "sketch": [{"circle": [-20, 0, 6]}], "depth": 5},
                        {"type": "pattern", "feature": 1, "kind": "linear", "dir": "X", "n": 3,
                         "spacing": 20}], 24000 + 3 * PI * 9 * 5),
    "pattern_circular": ([{"type": "extrude", "on": "Z=0", "sketch": [{"circle": [0, 0, 60]}],
                           "depth": 5},
                          {"type": "hole", "on": "+Z face", "at": [[20, 0]], "d": 6,
                           "depth": "through"},
                          {"type": "pattern", "feature": 1, "kind": "circular", "axis": "Z",
                           "n": 6}], PI * 900 * 5 - 6 * PI * 9 * 5),
    # Hole Wizard: ISO 273 normal clearance for M5 is 5.5 mm; four holes through 10 mm
    "wizard_clearance": ([BLOCK, {"type": "wizard", "kind": "clearance", "size": "M5",
                                  "on": "+Z face", "at": [[-20, -10], [20, -10], [20, 10], [-20, 10]]}],
                         24000 - 4 * PI * 2.75 ** 2 * 10),
    # sweep: round 10 mm along an L path (40 + 30 straight + quarter circle R10), Pappus
    "sweep_round": ([{"type": "sweep", "d": 10,
                      "path": {"on": "Z=0", "points": [[0, 0], [50, 0], [50, 40]], "bend": 10}}],
                    PI * 25 * (40 + 30 + PI / 2 * 10)),
    "sweep_profile": ([{"type": "sweep", "profile": {"on": "X=0", "sketch": [{"rect": [0, 0, 10, 6]}]},
                        "path": {"on": "Z=0", "points": [[0, 0], [50, 0]]}}], 10 * 6 * 50),
    # loft: square 40 -> square 20 over 30 mm is a frustum: h/3 (A1 + A2 + sqrt(A1 A2))
    "loft_square": ([{"type": "loft", "sections": [{"on": "Z=0", "sketch": [{"rect": [0, 0, 40, 40]}]},
                                                   {"on": "Z=30", "sketch": [{"rect": [0, 0, 20, 20]}]}]}],
                    10 * (1600 + 400 + 800)),
    "loft_round": ([{"type": "loft", "sections": [{"on": "Z=0", "sketch": [{"circle": [0, 0, 40]}]},
                                                  {"on": "Z=30", "sketch": [{"circle": [0, 0, 20]}]}]}],
                   PI * 10 * (400 + 200 + 100)),
    "mirror_body": ([{"type": "extrude", "on": "Z=0", "sketch": [{"rect": [15, 0, 30, 20]}], "depth": 10},
                     {"type": "mirror", "plane": "X=0"}], 2 * 30 * 20 * 10),
    "mirror_feature": ([BLOCK, {"type": "extrude", "on": "+Z face", "sketch": [{"circle": [-20, 0, 6]}],
                                "depth": 5},
                        {"type": "mirror", "plane": "X=0", "features": [1]}], 24000 + 2 * PI * 9 * 5),
}
# a loft between circles is a B-spline surface, not an exact cone: 3.5e-5 below the frustum
TOL = {"loft_round": 1e-4}


def main():
    names = sys.argv[1:] or list(CASES)
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    ses.close_new()
    bad = 0
    for name in names:
        feats, want = CASES[name]
        try:
            doc = partspec.build(sw, {"features": feats}, log=lambda *_: None)
            got = s.mass_props(doc)["volume"] / 1e-9
            rel = abs(got - want) / want
            ok = rel < TOL.get(name, 1e-6)
            print(f"{'OK  ' if ok else 'FAIL'} {name:20} got {got:12.4f} want {want:12.4f} rel {rel:.1e}")
            sw.CloseDoc(doc.GetTitle())
        except Exception as e:  # report and continue with the next case
            ok = False
            print(f"ERR  {name:20} {type(e).__name__}: {e}")
            ses.close_new()
        bad += not ok
    print(f"\n{len(names) - bad}/{len(names)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
