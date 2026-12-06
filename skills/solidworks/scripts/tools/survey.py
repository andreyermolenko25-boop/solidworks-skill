"""Survey the Fusion 360 Gallery reconstruction JSONs: what features are used, and which
designs the converter supports today. Writes data/f360/survey.json (list of supported files
sorted by size of the timeline)."""
import collections
import glob
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "f360")
SUPPORTED_CURVES = {"Line3D", "Circle3D", "Arc3D"}
SUPPORTED_EXTENTS = {"OneSideFeatureExtentType", "SymmetricFeatureExtentType", "TwoSidesFeatureExtentType"}
SUPPORTED_OPS = {"NewBodyFeatureOperation", "JoinFeatureOperation", "CutFeatureOperation"}
SUPPORTED_STARTS = {"ProfilePlaneStartDefinition", "OffsetStartDefinition"}


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "json", "*.json")))
    stats = {k: collections.Counter() for k in ("curve", "extent", "op", "start", "extent_def", "why")}
    ok = []
    samples = {}
    for fn in files:
        d = json.load(open(fn, encoding="utf-8"))
        if not isinstance(d, dict) or "entities" not in d:
            print("skip (not a design):", os.path.basename(fn))
            continue
        why = set()
        n_ext = 0
        for e in d["entities"].values():
            if e["type"] == "Sketch":
                for p in e.get("profiles", {}).values():
                    for loop in p["loops"]:
                        for c in loop["profile_curves"]:
                            stats["curve"][c["type"]] += 1
                            samples.setdefault(c["type"], c)
                            if c["type"] not in SUPPORTED_CURVES:
                                why.add("curve " + c["type"])
            elif e["type"] == "ExtrudeFeature":
                n_ext += 1
                stats["extent"][e["extent_type"]] += 1
                stats["op"][e["operation"]] += 1
                stats["start"][e["start_extent"]["type"]] += 1
                for k in ("extent_one", "extent_two"):
                    if k in e:
                        stats["extent_def"][e[k]["type"]] += 1
                        if e[k]["type"] not in ("DistanceExtentDefinition", "SymmetricExtentDefinition"):
                            why.add("extent " + e[k]["type"])
                        elif abs(e[k].get("taper_angle", {}).get("value", 0)) > 1e-9:
                            why.add("taper")
                if e["extent_type"] not in SUPPORTED_EXTENTS:
                    why.add("extent_type " + e["extent_type"])
                if e["operation"] not in SUPPORTED_OPS:
                    why.add("op " + e["operation"])
                if e["start_extent"]["type"] not in SUPPORTED_STARTS:
                    why.add("start " + e["start_extent"]["type"])
                samples.setdefault("start:" + e["start_extent"]["type"], e["start_extent"])
                if e["extent_type"] == "SymmetricFeatureExtentType":
                    samples.setdefault("sym", {k: e[k] for k in e if k.startswith("extent") or k == "is_full_length"})
        for w in why:
            stats["why"][w] += 1
        if not why:
            ok.append((n_ext, os.path.basename(fn)))
    for k, c in stats.items():
        print(k, dict(c.most_common(12)))
    print(f"\nsupported now: {len(ok)} / {len(files)}")
    ok.sort()
    json.dump([f for _, f in ok], open(os.path.join(ROOT, "survey.json"), "w"), indent=0)
    if "-v" in sys.argv:
        for k, v in samples.items():
            print("\n==", k, json.dumps(v)[:600])


if __name__ == "__main__":
    main()



