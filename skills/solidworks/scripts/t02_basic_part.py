"""Basic part: plate 80x50x10 mm with a through hole D20 and R5 vertical edge fillets.
Tests: new doc, sketch, boss extrude, cut, fillet, material, mass props, save, STEP export."""
import os
import types
import pythoncom
import win32com.client
from win32com.client import VARIANT

OUT = r"C:\SolidWorks-Claude\models\t02"
os.makedirs(OUT, exist_ok=True)
mm = 0.001
NOTHING = VARIANT(pythoncom.VT_DISPATCH, None)  # for Callout / null object args

def v(x):
    """Late binding returns some zero-arg members as values and some as bound methods."""
    # COM objects (CDispatch) are callable too, so test for a real bound method.
    return x() if isinstance(x, types.MethodType) else x

sw = win32com.client.GetActiveObject("SldWorks.Application")
tpl = sw.GetUserPreferenceStringValue(8)  # swDefaultTemplatePart
doc = sw.NewDocument(tpl, 0, 0, 0)
ext = doc.Extension
sm = doc.SketchManager
fm = doc.FeatureManager

def sel(name, typ, append=False, mark=0, x=0, y=0, z=0):
    ok = ext.SelectByID2(name, typ, x, y, z, append, mark, NOTHING, 0)
    if not ok:
        raise RuntimeError(f"select failed: {name} {typ}")

# Plane names depend on template language; look them up by type instead of "Front Plane".
planes = []
f = doc.FirstFeature
while f:
    if f.GetTypeName2 == "RefPlane":
        planes.append(f.Name)
    f = f.GetNextFeature
print("planes", planes)
front = planes[0]

def last_sketch():
    """Name of the newest sketch feature; select it before Extrude/Cut."""
    name = None
    f = doc.FirstFeature
    while f:
        if f.GetTypeName2 == "ProfileFeature":
            name = f.Name
        f = f.GetNextFeature
    return name

def close_and_select_sketch():
    sm.InsertSketch(True)
    doc.ClearSelection2(True)
    sel(last_sketch(), "SKETCH")

# 1. Base sketch + extrude
sel(front, "PLANE")
sm.InsertSketch(True)
sm.AddToDB = True  # skip snapping/inference while drawing
sm.CreateCenterRectangle(0, 0, 0, 40 * mm, 25 * mm, 0)
sm.AddToDB = False
close_and_select_sketch()
base = fm.FeatureExtrusion3(
    True, False, False,       # single dir, flip, dir
    0, 0,                     # end cond: blind
    10 * mm, 0,               # depth1, depth2
    False, False, False, False, 0, 0,  # draft
    False, False, False, False,        # offset reverse
    True, True, True,                  # merge, use feat scope, auto select
    0, 0, False)                       # start cond, offset, flip start
print("boss", base.Name if base else None)

# 2. Hole: sketch on the top face (z = 10 mm), select by point on face
doc.ClearSelection2(True)
sel("", "FACE", x=30 * mm, y=0, z=10 * mm)
sm.InsertSketch(True)
sm.AddToDB = True
sm.CreateCircleByRadius(0, 0, 0, 10 * mm)
sm.AddToDB = False
close_and_select_sketch()
cut = fm.FeatureCut4(
    True, False, False,
    1, 0,                     # swEndCondThroughAll
    0, 0,
    False, False, False, False, 0, 0,
    False, False, False, False,
    False, True, True, True, True, False,
    0, 0, False, False)
print("cut", cut.Name if cut else None)

# 3. Fillet the 4 vertical edges (select by a point on each edge)
doc.ClearSelection2(True)
def edges_where(pred):
    """Edges of the first solid body whose (start, end) points satisfy pred."""
    body = doc.GetBodies2(0, True)[0]  # swSolidBody, visible only
    out = []
    for e in v(body.GetEdges):
        sv, ev = v(e.GetStartVertex), v(e.GetEndVertex)
        if sv is None or ev is None:  # closed edges (circles) have no vertices
            continue
        a, b = v(sv.GetPoint), v(ev.GetPoint)
        if pred(a, b):
            out.append(e)
    return out

sd = v(doc.SelectionManager.CreateSelectData)
sd.Mark = 1
vert = edges_where(lambda a, b: abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9)
print("vertical edges", len(vert))
for e in vert:
    e.Select4(True, sd)
fil = fm.FeatureFillet3(195, 5 * mm, 0, 0, 0, 0, 0,
                        NOTHING, NOTHING, NOTHING, NOTHING, NOTHING, NOTHING, NOTHING)
print("fillet", fil.Name if fil else None)

# 4. Material + custom property + mass
doc.SetMaterialPropertyName2("", "SOLIDWORKS Materials.sldmat", "AISI 1020")
doc.Extension.CustomPropertyManager("").Add3("Description", 30, "Test plate", 2)
doc.ForceRebuild3(False)
mp = v(ext.CreateMassProperty)
print("mass kg", round(v(mp.Mass), 4), "volume mm3", round(v(mp.Volume) / mm**3, 1), "material", doc.MaterialIdName)

# 5. Save + STEP
path = os.path.join(OUT, "plate.SLDPRT")
errs = doc.SaveAs3(path, 0, 2)  # swSaveAsCurrentVersion, swSaveAsOptions_Silent
print("save sldprt", errs, os.path.exists(path))
step = os.path.join(OUT, "plate.STEP")
errs = doc.SaveAs3(step, 0, 2)
print("save step", errs, os.path.exists(step))






