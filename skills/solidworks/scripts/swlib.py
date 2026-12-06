"""Safe helper layer over the SolidWorks COM API from Python (pywin32).
Verified on SOLIDWORKS 2025 SP2 (Student Edition), Python 3.14, pywin32.

Trap 1 - pywin32 late binding reads every unknown name as a *property* first, and SolidWorks
  answers a property-get on a zero-argument method by *running it*. So `sw.RevisionNumber`
  "works" without (), and touching `doc.EditRebuild3` already rebuilds. Com (below) invokes
  methods as methods and properties as properties, using sw_members.json (from sldworks.tlb,
  built by tools/dump_members.py):
    - methods: always call with (), even with no args: doc.FirstFeature()
    - properties: plain attribute access / assignment: sm.AddToDB = True; mp.Volume
    - names that are both (47, e.g. CustomPropertyManager, EditSketch): call with ()

Trap 2 - the first InsertSketch / Insert3DSketch in a document made by NewDocument is swallowed:
  the selection is consumed, no sketch opens, and SketchManager.ActiveSketch stays None.
  Then CreateLine returns None, while CreateCircle/CreateCenterRectangle quietly make their own
  sketch on the Front plane - so code "works" as long as everything is on Front. new_part()
  warms the document up, and open_sketch() verifies ActiveSketch and retries.

Other lessons:
  - Pass NOTHING (a null VT_DISPATCH) for unused object args like Callout, never None.
  - After closing a sketch, select it before FeatureExtrusion3/FeatureCut4, or they return None.
  - API units are meters and radians.
  - Methods with out/ByRef params (e.g. GetMaterialPropertyName2, ActivateDoc3) need typed().
  - doc.GetPartBox counts sketches and planes; use part_box() for solid bodies only.
"""
import json
import os

import pythoncom
import win32com.client
from win32com.client import VARIANT

NOTHING = VARIANT(pythoncom.VT_DISPATCH, None)
MM = 0.001

# Enum values used here (swconst)
SW_SOLID_BODY = 0
SW_END_BLIND = 0
SW_END_THROUGH_ALL = 1
SW_END_MIDPLANE = 6
SW_REFPLANE_COINCIDENT = 4
SW_PREF_TEMPLATE_PART = 8
SW_SAVE_SILENT = 2

_here = os.path.dirname(os.path.abspath(__file__))
_members = json.load(open(os.path.join(_here, "sw_members.json")))
METHODS = set(_members["methods"]) | set(_members["both"])
PROPS = set(_members["properties"]) - set(_members["both"])

_GET = pythoncom.DISPATCH_PROPERTYGET
_PUT = pythoncom.DISPATCH_PROPERTYPUT
_CALL = pythoncom.DISPATCH_METHOD | pythoncom.DISPATCH_PROPERTYGET


def _unwrap(x):
    if isinstance(x, Com):
        return x._o
    if isinstance(x, (list, tuple)):
        return type(x)(_unwrap(i) for i in x)
    return x


def _wrap(x):
    if isinstance(x, pythoncom.TypeIIDs[pythoncom.IID_IDispatch]):
        return Com(x)
    if isinstance(x, tuple):
        return tuple(_wrap(i) for i in x)
    return x


class Com:
    """IDispatch proxy that never reads a method as a property."""

    __slots__ = ("_o", "_ids")

    def __init__(self, obj):
        if hasattr(obj, "_oleobj_"):
            obj = obj._oleobj_
        object.__setattr__(self, "_o", obj)
        object.__setattr__(self, "_ids", {})

    def _id(self, name):
        i = self._ids.get(name)
        if i is None:
            i = self._o.GetIDsOfNames(name)
            self._ids[name] = i
        return i

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name in METHODS:
            def call(*args):
                return _wrap(self._o.Invoke(self._id(name), 0, _CALL, True, *[_unwrap(a) for a in args]))
            call.__name__ = name
            return call
        return _wrap(self._o.Invoke(self._id(name), 0, _GET, True))

    def __setattr__(self, name, value):
        self._o.Invoke(self._id(name), 0, _PUT, False, _unwrap(value))

    def __bool__(self):
        return True

    def __eq__(self, other):
        return isinstance(other, Com) and self._o == other._o

    def __hash__(self):
        return hash(self._o)

    def __repr__(self):
        return "<Com>"


def typed(obj, interface):
    """Early-bound wrapper (gen_py) for methods with ByRef/out params, e.g.
    typed(doc, "IPartDoc").GetMaterialPropertyName2("", "") -> (name, database)."""
    from win32com.client import gencache
    m = gencache.GetModuleForTypelib("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 33, 0)
    return getattr(m, interface)(_unwrap(obj))


def darr(values):
    """VARIANT array of doubles, for API args typed as VARIANT (e.g. MathUtility.CreatePoint)."""
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(x) for x in values])


def connect():
    """Attach to the running SolidWorks. Start it yourself first: Dispatch would spawn a hidden one."""
    return Com(win32com.client.GetActiveObject("SldWorks.Application"))


def new_part(sw):
    tpl = sw.GetUserPreferenceStringValue(SW_PREF_TEMPLATE_PART)
    doc = sw.NewDocument(tpl, 0, 0, 0)
    if doc is None:
        raise RuntimeError(f"NewDocument failed for template {tpl}")
    claim(doc)
    _warm_up(doc)
    return doc


def _warm_up(doc):
    """Burn the swallowed first InsertSketch (Trap 2) so later sketches open on the first try."""
    sm = doc.SketchManager
    select(doc, ref_planes(doc)[0], "PLANE")
    sm.InsertSketch(True)
    if sm.ActiveSketch is not None:  # not swallowed after all: leave and delete the empty sketch
        sm.InsertSketch(True)
        f = last_feature(doc, "ProfileFeature")
        if f is not None:
            doc.ClearSelection2(True)
            f.Select2(False, 0)
            doc.Extension.DeleteSelection2(0)
    doc.ClearSelection2(True)


def select(doc, name, typ, append=False, mark=0, xyz=(0, 0, 0)):
    ok = doc.Extension.SelectByID2(name, typ, xyz[0], xyz[1], xyz[2], append, mark, NOTHING, 0)
    if not ok:
        raise RuntimeError(f"SelectByID2 failed: name={name!r} type={typ}")


def features(doc):
    f = doc.FirstFeature()
    while f:
        yield f
        f = f.GetNextFeature()


def ref_planes(doc):
    """Names of the three default planes (Front, Top, Right), whatever the UI language."""
    return [f.Name for f in features(doc) if f.GetTypeName2() == "RefPlane"][:3]


RPC_E_DISCONNECTED = -2147417848


def last_feature(doc, type_name):
    # Now and then (after another document was just closed) a feature object in the middle of
    # the walk reports "disconnected from its clients"; the walk works when started again.
    for attempt in range(3):
        try:
            found = None
            for f in features(doc):
                if f.GetTypeName2() == type_name:
                    found = f
            return found
        except pythoncom.com_error as e:
            if e.hresult != RPC_E_DISCONNECTED or attempt == 2:
                raise


def select_data(doc, mark=0):
    sd = doc.SelectionManager.CreateSelectData()
    sd.Mark = mark
    return sd


def retry(fn, attempts=3):
    """Call fn until it returns something other than None."""
    for _ in range(attempts):
        r = fn()
        if r is not None:
            return r
    return None


def _reselectable(doc):
    """Remember what is selected now (one object) so it can be selected again."""
    smgr = doc.SelectionManager
    if smgr.GetSelectedObjectCount2(-1) < 1:
        raise RuntimeError("select a plane or planar face before opening a sketch")
    obj = smgr.GetSelectedObject6(1, -1)

    def again():
        doc.ClearSelection2(True)
        try:
            return obj.Select2(False, 0)  # features (planes)
        except Exception:  # noqa: BLE001 - faces and other entities
            return obj.Select4(False, NOTHING)
    return again


def open_sketch(doc, three_d=False):
    """Open a sketch (on the selected plane/face for 2D) and return the ISketch.
    Verifies the sketch really opened and retries (Trap 2)."""
    sm = doc.SketchManager
    again = None if three_d else _reselectable(doc)
    for _ in range(3):
        if three_d:
            sm.Insert3DSketch(True)
        else:
            sm.InsertSketch(True)
        sk = sm.ActiveSketch
        if sk is not None:
            return sk
        if again is not None:
            again()
    raise RuntimeError("sketch did not open")


def close_sketch_and_select(doc):
    """Exit the active sketch and select it, ready for an extrude or cut."""
    doc.SketchManager.InsertSketch(True)
    doc.ClearSelection2(True)
    f = last_feature(doc, "ProfileFeature")
    if not f.Select2(False, 0):
        raise RuntimeError("could not select sketch")
    return f


REFPLANE_DISTANCE = 8
REFPLANE_FLIP = 256


def plane_point_normal(doc, origin, normal):
    """Select (creating if needed) a plane through `origin` perpendicular to `normal` (world, m).

    - Normal along X/Y/Z: the default plane itself, or an offset plane from it. An offset goes
      along the plane's +normal (Front=+Z, Top=+Y, Right=+X); REFPLANE_FLIP sends it the other way.
    - Any other normal: a 3D-sketch line origin -> origin + normal, then a plane perpendicular to
      the line (mark 0) through its start point (mark 1). (A 3D-sketch line exactly along Z fails
      to create, and three-point planes returned None in SW 2025, hence this split.)
    The in-plane rotation is whatever SolidWorks picks: map points with SketchFrame.
    Returns the plane's feature, left selected."""
    front, top, right = ref_planes(doc)
    for axis, name in ((2, front), (1, top), (0, right)):
        if abs(abs(normal[axis]) - 1.0) < 1e-9:
            d = origin[axis]
            doc.ClearSelection2(True)
            select(doc, name, "PLANE")
            if abs(d) < 1e-12:
                return next(f for f in features(doc) if f.Name == name)
            flags = REFPLANE_DISTANCE | (REFPLANE_FLIP if d < 0 else 0)
            plane = doc.FeatureManager.InsertRefPlane(flags, abs(d), 0, 0, 0, 0)
            if plane is None:
                raise RuntimeError("offset InsertRefPlane failed")
            doc.ClearSelection2(True)
            plane.Select2(False, 0)
            return plane

    sm = doc.SketchManager
    doc.ClearSelection2(True)
    open_sketch(doc, three_d=True)
    sm.AddToDB = True
    end = tuple(origin[i] + normal[i] * 0.01 for i in range(3))
    line = retry(lambda: sm.CreateLine(*origin, *end))
    sm.AddToDB = False
    sm.Insert3DSketch(True)
    if line is None:
        raise RuntimeError("CreateLine failed in 3D sketch")
    doc.ClearSelection2(True)
    line.Select4(True, select_data(doc, 0))
    line.GetStartPoint2().Select4(True, select_data(doc, 1))
    plane = doc.FeatureManager.InsertRefPlane(2, 0, 4, 0, 0, 0)  # perpendicular, coincident
    if plane is None:
        raise RuntimeError("InsertRefPlane (point + normal) failed")
    doc.ClearSelection2(True)
    plane.Select2(False, 0)
    return plane


class SketchFrame:
    """Maps world points (meters) into the active sketch's 2D coordinates."""

    def __init__(self, sw, sketch):
        self.mu = sw.GetMathUtility()
        self.to_sketch = sketch.ModelToSketchTransform
        to_model = self.to_sketch.Inverse()
        o = self._apply(to_model, (0, 0, 0))
        z = self._apply(to_model, (0, 0, 1))
        self.normal = tuple(z[i] - o[i] for i in range(3))  # sketch normal in world coords

    def _apply(self, xf, p):
        mp = self.mu.CreatePoint(darr(p))
        return tuple(mp.MultiplyTransform(xf).ArrayData)

    def to_2d(self, p):
        return self._apply(self.to_sketch, p)


def mass_props(doc):
    # CreateMassProperty (version 1) ignores the material: density 1, mass = volume. Version 2
    # reads the assigned material (AISI 1020 beam: 0.316 kg, as by hand).
    mp = doc.Extension.CreateMassProperty2()
    return {"volume": mp.Volume, "area": mp.SurfaceArea, "com": tuple(mp.CenterOfMass),
            "mass": mp.Mass, "density": mp.Density}


def part_box(doc):
    """(xmin, ymin, zmin, xmax, ymax, zmax) of the solid bodies, meters.
    Not doc.GetPartBox: that one also counts sketches and planes."""
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    for b in doc.GetBodies2(SW_SOLID_BODY, True) or ():
        box = b.GetBodyBox()
        for i in range(3):
            lo[i] = min(lo[i], box[i])
            hi[i] = max(hi[i], box[i + 3])
    return tuple(lo + hi)



SW_PREF_TEMPLATE_ASSEMBLY = 9
SW_PREF_TEMPLATE_DRAWING = 10


def import_step(sw, path):
    """Open a STEP file as a new part. LoadFile4 has a ByRef error arg, so it goes through typed()."""
    tsw = typed(sw, "ISldWorks")
    # STEP files with product structure open as assemblies by default. Force a (multibody) part
    # for the duration of the import, then restore the user's setting.
    PREF_NEUTRAL_ASM_MAPPING, AS_MULTIBODY_PART = 579, 2
    old = sw.GetUserPreferenceIntegerValue(PREF_NEUTRAL_ASM_MAPPING)
    sw.SetUserPreferenceIntegerValue(PREF_NEUTRAL_ASM_MAPPING, AS_MULTIBODY_PART)
    try:
        data = tsw.GetImportFileData(path)
        res = tsw.LoadFile4(path, "r", data, 0)
    finally:
        sw.SetUserPreferenceIntegerValue(PREF_NEUTRAL_ASM_MAPPING, old)
    doc = res[0] if isinstance(res, tuple) else res
    if doc is None:
        raise RuntimeError(f"STEP import failed: {path} -> {res}")
    return claim(Com(doc))


def new_assembly(sw):
    tpl = sw.GetUserPreferenceStringValue(SW_PREF_TEMPLATE_ASSEMBLY)
    doc = sw.NewDocument(tpl, 0, 0, 0)
    if doc is None:
        raise RuntimeError(f"NewDocument failed for assembly template {tpl}")
    return claim(doc)


def make_transform(sw, rotation=(1, 0, 0, 0, 1, 0, 0, 0, 1), translation=(0, 0, 0)):
    """MathTransform from a 3x3 rotation (row-major, SolidWorks order) and a translation in meters."""
    data = list(rotation) + list(translation) + [1.0, 0.0, 0.0, 0.0]
    return sw.GetMathUtility().CreateTransform(darr(data))


def add_component(asm, path, rotation=None, translation=(0, 0, 0)):
    """Insert a part/assembly file as a component and place it exactly by transform.
    The file must be saved first. The component is left floating (not fixed)."""
    path = os.path.abspath(path)
    sw = Com(win32com.client.GetActiveObject("SldWorks.Application"))
    ensure_loaded(sw, path)
    _activate(sw, asm)
    comp = asm.AddComponent5(path, 0, "", False, "", translation[0], translation[1], translation[2])
    if comp is None:
        raise RuntimeError(f"AddComponent5 failed: {path}")
    # AddComponent5 puts the component's bounding-box centre at (x, y, z), not its origin,
    # so always set the exact transform afterwards (identity included).
    if True:
        comp.Transform2 = make_transform(sw, rotation or (1, 0, 0, 0, 1, 0, 0, 0, 1), translation)
    return comp



SW_DOC_PART, SW_DOC_ASSEMBLY = 1, 2
SW_OPEN_SILENT = 1


def ensure_loaded(sw, path):
    """AddComponent needs the file in memory: open it silently if it is not open yet."""
    doc = sw.GetOpenDocumentByName(path)
    if doc is not None:
        return doc
    low = path.lower()
    kind = SW_DOC_ASSEMBLY if low.endswith(".sldasm") else 3 if low.endswith(".slddrw") else SW_DOC_PART
    res = typed(sw, "ISldWorks").OpenDoc6(path, kind, SW_OPEN_SILENT, "", 0, 0)
    doc = res[0] if isinstance(res, tuple) else res
    if doc is None:
        raise RuntimeError(f"OpenDoc6 failed: {path} -> {res}")
    return claim(Com(doc))


def _activate(sw, doc):
    """Bring a document back to the front (ActivateDoc3 has a ByRef error arg)."""
    typed(sw, "ISldWorks").ActivateDoc3(doc.GetTitle(), False, 0, 0)


# ---------- session safety: never close the user's documents ----------
# After kbedrich/solidworks-agent (MIT): ownership is the COM identity of the documents this
# process created or opened (titles are reused: "Part1"), plus what those reference (an
# assembly's parts, a drawing's model). Another script or the user working in the same
# SolidWorks at the same time is never touched.

_CLAIMED = []  # COM identities of documents this process made or opened


def _identity(doc):
    return _unwrap(doc).QueryInterface(pythoncom.IID_IUnknown)


def claim(doc):
    """Record doc as made by this process (new_part, new_assembly, import_step, ensure_loaded and
    drawing.py do it). Returns doc."""
    k = _identity(doc)
    if not any(k == c for c in _CLAIMED):
        _CLAIMED.append(k)
    return doc


def open_docs(sw):
    """Documents open now (IModelDoc2 objects as Com)."""
    out, d = [], sw.GetFirstDocument()
    while d is not None:
        out.append(d)
        d = d.GetNext()
    return out


def _references(doc):
    """Documents doc actually uses: an assembly's components, a drawing's views' models."""
    kind = doc.GetType()
    out = []
    if kind == SW_DOC_ASSEMBLY:
        for c in doc.GetComponents(False) or ():
            m = c.GetModelDoc2()
            if m is not None:
                out.append(m)
    elif kind == 3:
        v = doc.GetFirstView()
        while v is not None:
            m = v.ReferencedDocument
            if m is not None:
                out.append(m)
            v = v.GetNextView()
    return out


class Session:
    """ses = Session(sw) at the start; ses.close_new() at the end closes (unsaved) only documents
    this process made or opened, and what they reference, never one that was open before."""

    def __init__(self, sw):
        self.sw = sw
        self.before = [_identity(d) for d in open_docs(sw)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close_new()
        return False

    def _owned(self):
        seen, todo = [], [d for d in open_docs(self.sw) if any(_identity(d) == c for c in _CLAIMED)]
        while todo:
            d = todo.pop()
            k = _identity(d)
            if any(k == s for s, _ in seen) or any(k == b for b in self.before):
                continue
            seen.append((k, d))
            todo.extend(_references(d))
        return [d for _, d in seen]

    def close_new(self):
        """Drawings first, then assemblies, then parts, so references do not keep parts loaded."""
        order = {3: 0, 2: 1, 1: 2}
        for _ in range(3):  # closing an assembly can unload its parts; read the list again
            mine = self._owned()
            if not mine:
                return
            mine.sort(key=lambda d: order.get(d.GetType(), 3))
            for d in mine:
                try:
                    self.sw.CloseDoc(d.GetTitle())
                except Exception:  # noqa: BLE001 - already unloaded with its assembly
                    pass

    def user_docs(self):
        return len(self.before)
