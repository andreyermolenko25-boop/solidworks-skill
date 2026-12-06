"""Assembly checks: interference between components, and a bill of materials.

interference(asm): overlapping material only (touching faces do not count), volume per component
pair in mm^3, lumps of one pair summed. After hjbaard/SolidWorks-MCP (MIT).
bom(asm): components counted by file and configuration, with mass when a material is set.

    python asm_check.py            checks the active assembly
"""
import json
import os

import swlib as s


def interference(asm):
    mgr = asm.InterferenceDetectionManager
    if mgr is None:
        raise RuntimeError("no InterferenceDetectionManager: is the active document an assembly?")
    mgr.TreatCoincidenceAsInterference = False
    mgr.TreatSubAssembliesAsComponents = True
    mgr.IncludeMultibodyPartInterferences = False
    pairs = {}
    try:
        for it in mgr.GetInterferences() or ():
            names = tuple(sorted(c.Name2 for c in (it.Components or ())))
            e = pairs.setdefault(names, {"components": list(names), "volume_mm3": 0.0, "regions": 0})
            e["volume_mm3"] += it.Volume * 1e9
            e["regions"] += 1
    finally:
        mgr.Done()
    out = sorted(pairs.values(), key=lambda e: -e["volume_mm3"])
    for e in out:
        e["volume_mm3"] = round(e["volume_mm3"], 4)
    return out


def bom(asm, top_level_only=False):
    """[{file, configuration, qty, mass_kg}] for unsuppressed components."""
    rows = {}
    for c in asm.GetComponents(top_level_only) or ():
        if c.IsSuppressed():
            continue
        path = c.GetPathName()
        if path.lower().endswith(".sldasm") and not top_level_only:
            continue  # its parts are listed themselves
        key = (os.path.basename(path), c.ReferencedConfiguration)
        r = rows.setdefault(key, {"file": key[0], "configuration": key[1], "qty": 0, "mass_kg": None})
        r["qty"] += 1
        if r["mass_kg"] is None:
            m = c.GetModelDoc2()
            if m is not None:
                try:
                    r["mass_kg"] = round(m.Extension.CreateMassProperty2().Mass, 6)
                except Exception:  # noqa: BLE001 - no solid body
                    pass
    return sorted(rows.values(), key=lambda r: r["file"].lower())


def main():
    sw = s.connect()
    asm = sw.ActiveDoc
    if asm is None or asm.GetType() != 2:
        raise SystemExit("make an assembly the active document")
    print(json.dumps({"interference": interference(asm), "bom": bom(asm)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
