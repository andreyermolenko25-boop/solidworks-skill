"""Try ways to build a reference plane at an arbitrary position/orientation."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import swlib as s  # noqa: E402

sw = s.connect()
ses = s.Session(sw)  # the user's open documents are never closed


def fresh():
    ses.close_new()
    doc = s.new_part(sw)
    doc.ClearSelection2(True)
    return doc, doc.SketchManager


def make_points(sm, pts):
    sm.Insert3DSketch(True)
    s.prime_sketch(sm)
    sm.AddToDB = True
    out = [sm.CreatePoint(*p) for p in pts]
    sm.AddToDB = False
    sm.Insert3DSketch(True)
    return out


def report(label, doc, pl):
    n = doc.SelectionManager.GetSelectedObjectCount2(-1)
    print(f"{label:40} selected={n} plane={pl.Name if pl else None}")


P = [(0.012, 0.007, 0.003), (0.022, 0.007, 0.003), (0.012, 0.007, -0.007)]

# a) three points off-origin, all mark 0
doc, sm = fresh()
pts = make_points(sm, P)
doc.ClearSelection2(True)
for p in pts:
    p.Select4(True, s.select_data(doc, 0))
report("a) 3 pts off-origin mark0", doc, doc.FeatureManager.InsertRefPlane(4, 0, 4, 0, 4, 0))

# b) same with marks 0,1,2
doc, sm = fresh()
pts = make_points(sm, P)
doc.ClearSelection2(True)
for i, p in enumerate(pts):
    p.Select4(True, s.select_data(doc, i))
report("b) 3 pts off-origin marks 0,1,2", doc, doc.FeatureManager.InsertRefPlane(4, 0, 4, 0, 4, 0))

# c) select by name via SelectByID2
doc, sm = fresh()
pts = make_points(sm, P)
doc.ClearSelection2(True)
sk3 = s.last_feature(doc, "3DProfileFeature")
print("   3D sketch feature:", sk3.Name if sk3 else None)
for i, p in enumerate(P):
    ok = doc.Extension.SelectByID2("", "EXTSKETCHPOINT", p[0], p[1], p[2], True, i, s.NOTHING, 0)
    print("   select by xyz", ok)
report("c) SelectByID2 xyz marks 0,1,2", doc, doc.FeatureManager.InsertRefPlane(4, 0, 4, 0, 4, 0))

# d) Front plane + point: parallel to Front through a point (sanity check of the API itself)
doc, sm = fresh()
pts = make_points(sm, P[:1])
doc.ClearSelection2(True)
s.select(doc, s.ref_planes(doc)[0], "PLANE", mark=0)
pts[0].Select4(True, s.select_data(doc, 1))
report("d) Front plane parallel + point", doc, doc.FeatureManager.InsertRefPlane(1, 0, 4, 0, 0, 0))

# e) offset plane from Front (simplest possible)
doc, sm = fresh()
s.select(doc, s.ref_planes(doc)[0], "PLANE", mark=0)
report("e) Front offset 10mm", doc, doc.FeatureManager.InsertRefPlane(8, 0.01, 0, 0, 0, 0))
