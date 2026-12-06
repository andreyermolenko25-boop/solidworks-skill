"""Which call actually opens a sketch on the selected (non-default) plane?"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import swlib as s  # noqa: E402

sw = s.connect()
ses = s.Session(sw)  # the user's open documents are never closed


def fresh():
    ses.close_new()
    doc = s.new_part(sw)
    title = doc.GetTitle()
    s.select(doc, s.ref_planes(doc)[1], "PLANE")  # Top plane
    return doc, title


def check(label, doc):
    sm = doc.SketchManager
    active = sm.ActiveSketch
    line = sm.CreateLine(0.0, 0.0, 0.0, 0.02, 0.01, 0.0)
    xf = None
    if active is not None:
        xf = [round(x, 2) for x in active.ModelToSketchTransform.ArrayData[:9]]
    print(f"{label:34} active={active is not None} line={line is not None} rot={xf}")


variants = {
    "SketchManager.InsertSketch(True)": lambda d, t: d.SketchManager.InsertSketch(True),
    "ModelDoc2.InsertSketch2(True)": lambda d, t: d.InsertSketch2(True),
    "ActivateDoc3 then InsertSketch": lambda d, t: (sw.ActivateDoc3(t, False, 0, 0),
                                                    d.SketchManager.InsertSketch(True)),
    "InsertSketch(False)": lambda d, t: d.SketchManager.InsertSketch(False),
    "EditSketch()": lambda d, t: d.EditSketch(),
}
for label, fn in variants.items():
    doc, title = fresh()
    try:
        fn(doc, title)
    except Exception as e:  # noqa: BLE001
        print(f"{label:34} ERROR {e}")
        continue
    check(label, doc)
