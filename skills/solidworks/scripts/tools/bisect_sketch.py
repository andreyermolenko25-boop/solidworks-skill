"""Find which step (new doc / plane lookup / select) breaks InsertSketch when done via the Com proxy."""
import itertools
import os
import sys

import pythoncom
import win32com.client as w
from win32com.client import VARIANT

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import swlib as s  # noqa: E402

NOTHING = VARIANT(pythoncom.VT_DISPATCH, None)
swp = s.connect()
ses = s.Session(swp)  # the user's open documents are never closed
swd = w.GetActiveObject("SldWorks.Application")


def run(proxy_new, proxy_planes, proxy_select):
    ses.close_new()
    tpl = swd.GetUserPreferenceStringValue(8)
    if proxy_new:
        doc_p = swp.NewDocument(tpl, 0, 0, 0)
        doc_d = w.Dispatch(doc_p._o)
    else:
        doc_d = swd.NewDocument(tpl, 0, 0, 0)
        doc_p = s.Com(doc_d)
    if proxy_planes:
        name = s.ref_planes(doc_p)[0]
    else:
        name = "Front Plane"
    if proxy_select:
        doc_p.Extension.SelectByID2(name, "PLANE", 0, 0, 0, False, 0, NOTHING, 0)
    else:
        doc_d.Extension.SelectByID2(name, "PLANE", 0, 0, 0, False, 0, NOTHING, 0)
    doc_d.SketchManager.InsertSketch(True)
    ok = doc_d.SketchManager.ActiveSketch is not None
    print(f"new={'P' if proxy_new else 'D'} planes={'P' if proxy_planes else 'D'} "
          f"select={'P' if proxy_select else 'D'} -> sketch open: {ok}")


for combo in itertools.product([False, True], repeat=3):
    run(*combo)
