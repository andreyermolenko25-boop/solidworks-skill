"""Build sw_members.json: which SolidWorks API names are methods and which are properties.

pywin32 late binding reads unknown names as properties first, and SolidWorks *executes* a method
when asked for it as a property. swlib uses this list to flag real methods before calling them.
Run once per SolidWorks version: python tools/dump_members.py
"""
import inspect
import json
import os
import sys

import pythoncom
from win32com.client import gencache, makepy

TLB_DEFAULT = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\sldworks.tlb"


def load_module(tlb):
    lib = pythoncom.LoadTypeLib(tlb)
    a = lib.GetLibAttr()
    try:
        return gencache.GetModuleForTypelib(a[0], a[1], a[3], a[4])
    except ImportError:
        makepy.GenerateFromTypeLibSpec(tlb, bForDemand=False)
        return gencache.GetModuleForTypelib(a[0], a[1], a[3], a[4])


def main():
    tlb = sys.argv[1] if len(sys.argv) > 1 else TLB_DEFAULT
    m = load_module(tlb)
    meth, prop = set(), set()
    for c in vars(m).values():
        if inspect.isclass(c) and hasattr(c, "_prop_map_get_"):
            prop |= set(c._prop_map_get_)
            meth |= {k for k, f in vars(c).items() if inspect.isfunction(f) and not k.startswith("_")}
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sw_members.json")
    json.dump({"methods": sorted(meth - prop), "properties": sorted(prop), "both": sorted(meth & prop)},
              open(out, "w"), indent=0)
    print(f"methods {len(meth - prop)}, properties {len(prop)}, both {len(meth & prop)} -> {out}")


if __name__ == "__main__":
    main()
