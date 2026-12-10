"""Assembly helpers for the turbofan example: reference planes and axes in the assembly,
revolute and limit angle mates, and component frames.

A moving part turns about one of its own axes through its origin (Axis_X, Axis_Y, Axis_Z made
from two default planes, or a named extra axis). Reference planes the assembly needs for a
limit mate are made in the assembly itself (class Ground).
"""
import math

import enginelib as L

s = L.s
P = L.P
MM = 0.001

MATE_COINCIDENT, MATE_ANGLE = 0, 6
ALIGN_ALIGNED, ALIGN_ANTI, ALIGN_CLOSEST = 0, 1, 2


# ------------------------------------------------------------------ vectors
def norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return tuple(x / n for x in v)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def rot_axis(axis, deg):
    """3x3 rotation matrix (rows) about a unit axis, right-hand rule."""
    x, y, z = norm(axis)
    a = math.radians(deg)
    c, s_, C = math.cos(a), math.sin(a), 1 - math.cos(a)
    return [[c + x * x * C, x * y * C - z * s_, x * z * C + y * s_],
            [y * x * C + z * s_, c + y * y * C, y * z * C - x * s_],
            [z * x * C - y * s_, z * y * C + x * s_, c + z * z * C]]


def apply(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


# ------------------------------------------------------------------ part preparation
def ensure_axes(sw, path, names=("X", "Y", "Z"), extra=None):
    """Add Axis_X/Y/Z (and extra named axes: {name: (plane offset axis, offset mm, other
    default plane index)}) to a part file, save it, and return the default plane names."""
    doc = s.ensure_loaded(sw, path)
    s._activate(sw, doc)
    for n in names:
        P.axis_entity(doc, n)
    planes = s.ref_planes(doc)
    for name, (ax, off_mm, other) in (extra or {}).items():
        if any(f.Name == name for f in s.features(doc)):
            continue
        i = P.AX[ax]
        nrm = [0, 0, 0]
        nrm[i] = 1
        pl = s.plane_point_normal(doc, P.world(i, off_mm, (0, 0)), tuple(nrm))
        pl.Name = name + "_plane"
        doc.ClearSelection2(True)
        pl.Select2(True, 0)
        next(f for f in s.features(doc) if f.Name == planes[other]).Select2(True, 0)
        if not doc.InsertAxis2(True):
            raise RuntimeError("InsertAxis2 failed")
        s.last_feature(doc, "RefAxis").Name = name   # in a part the new axis is the last one
    s.typed(doc, "IModelDoc2").Save3(1, 0, 0)
    return planes


# ------------------------------------------------------------------ assembly references
class Ground:
    """Reference planes in the assembly itself, in model millimetres."""

    def __init__(self, asm, tag="G"):
        self.asm, self.tag, self.n = asm, tag, 0

    def plane(self, p_mm, n):
        f = s.plane_point_normal(self.asm, tuple(x * MM for x in p_mm), norm(n))
        if f.Name in s.ref_planes(self.asm):
            return f.Name
        self.n += 1
        f.Name = f"{self.tag}_P{self.n}"
        return f.Name


# ------------------------------------------------------------------ mates
def _select(asm, ref, mark=1):
    comp, name = ref
    f = comp.FeatureByName(name) if comp is not None else \
        next(x for x in s.features(asm) if x.Name == name)
    if f is None or not f.Select2(True, mark):
        raise RuntimeError(f"cannot select {name}")
    return f


def mate(asm, a, b, mtype, align=ALIGN_CLOSEST, angle=0.0, lo=None, hi=None, flip=False):
    """a, b: (component, or None for the assembly itself, feature name). Angles in degrees;
    lo and hi given -> a limit angle mate. Returns the mate's Feature (AddMate5's IMate2 has no
    dimensions), found as the one mate feature that was not there before."""
    asm.ClearSelection2(True)
    _select(asm, a)
    _select(asm, b)
    t = s.typed(asm, "IAssemblyDoc")
    ang = math.radians(angle)
    up = math.radians(hi) if hi is not None else ang
    low = math.radians(lo) if lo is not None else ang
    before = {f.Name for f in mate_features(asm)}
    m, err = t.AddMate5(mtype, align, flip, 0, 0, 0, 0, 0, ang, up, low, False, False, 0, 0)
    asm.ClearSelection2(True)
    if m is None or err != 1:   # 1 = ok, 5 = over-defined
        raise RuntimeError(f"AddMate5 type {mtype} {a[1]} / {b[1]}: error {err}")
    new = [f for f in mate_features(asm) if f.Name not in before]
    return new[-1] if new else None


def mate_features(asm):
    """The mate features (subfeatures of the Mates folder) of an assembly."""
    grp = next((f for f in s.features(asm) if f.GetTypeName2() == "MateGroup"), None)
    out = []
    f = grp.GetFirstSubFeature() if grp is not None else None
    while f:
        out.append(f)
        f = f.GetNextSubFeature()
    return out


def revolute(asm, child, child_axis, child_plane, ground_axis, ground_plane, parent=None):
    """Axis collinear + plane coincident: one rotational freedom left."""
    mate(asm, (child, child_axis), (parent, ground_axis), MATE_COINCIDENT)
    mate(asm, (child, child_plane), (parent, ground_plane), MATE_COINCIDENT)


# ------------------------------------------------------------------ component frames
def comp_origin(comp):
    """Component origin in model millimetres."""
    a = comp.Transform2.ArrayData
    return tuple(a[9 + i] / MM for i in range(3))
