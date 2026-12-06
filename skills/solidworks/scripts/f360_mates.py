"""Rebuild a Fusion 360 Gallery assembly with SolidWorks *mates* made from its joints, and test them.

How a joint becomes mates
- Each joint carries a frame (origin + primary/secondary/tertiary axes) in world coordinates of the
  saved, assembled state. Joint Z = primary, X = secondary, Y = tertiary.
- The frame of side one is used for BOTH components (expressed in each component's own
  coordinates). The two sides' frames in the data often differ by the joint offset or flip, and
  sometimes do not even agree; using one frame makes every mate exactly satisfied at the stored
  positions while leaving the joint's own degrees of freedom free.
- Reference geometry is added to the part files: planes through the frame origin, axes as
  plane-plane intersections, a point as axis-plane intersection.
    Rigid        2 planes coincident + the origin point
                 of side one on side two's third plane (0 DOF)
    Revolute     axis collinear + plane _|_ axis     (rotation about the axis)
    Slider       the 2 planes containing the axis    (translation along it)
    Cylindrical  axis collinear                      (rotation + translation)
    Ball         point coincident                    (3 rotations)
- A rigid joint's third pair is point-on-plane, not plane-on-plane: two coincident planes
  already fix the rotation, so a third plane only repeats it, and SolidWorks calls the repeat
  over-defined when the copies differ by a hair. They do: plane_point_normal snaps a normal
  within 1e-9 of an axis to that axis, and a joint frame tilted 5.9e-8 rad (21737, Rigid5) was
  snapped in one part, whose axes lined up with it, and not in the other. A point on a plane
  constrains one translation only, so there is nothing to disagree about.
- Bodies of one occurrence are locked to each other (default planes coincident); a nested
  occurrence without joints of its own is locked to its parent. Grounded occurrences and root
  bodies are fixed; a joint to the root without root bodies mates to planes made in the assembly.
  Each connected group with nothing fixed gets its first component fixed.

Test: mates are made at the stored positions (nothing may move), then every free component is
moved by a small random rotation and shift, the assembly is rebuilt, and each joint's constraint
is measured on the solved positions.

Usage: python f360_mates.py <assembly_dir> [--keep-open] [--seed N]
"""
import json
import math
import os
import random
import shutil
import sys

import swlib as s
import f360_asm as fa

CM = 0.01
MATE_COINCIDENT, MATE_CONCENTRIC, MATE_LOCK = 0, 1, 16
ALIGN_CLOSEST = 2
OVER_DEFINED = 5  # swAddMateError_OverDefinedAssembly
REFPOINT_INTERSECTION = 6
TOL_POS_M, TOL_ANG = 1e-6, 1e-6
NEEDS = {  # joint type -> what each side needs
    "RigidJointType": "rigid",
    "RevoluteJointType": "revolute",
    "SliderJointType": "slider",
    "CylindricalJointType": "cylindrical",
    "BallJointType": "ball",
}
AXIS_KEY = {"XAxisJointDirection": "X", "YAxisJointDirection": "Y", "ZAxisJointDirection": "Z"}


# ---------- small vector helpers ----------
def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a):
    return math.sqrt(dot(a, a))


def to_local(xf, p):
    """World point -> coordinates of the frame xf (axes orthonormal)."""
    d = sub(p, xf.o)
    return tuple(dot(d, a) for a in xf.axes)


def dir_to_local(xf, v):
    return tuple(dot(v, a) for a in xf.axes)


def rot(xf, v):
    return tuple(sum(v[k] * xf.axes[k][i] for k in range(3)) for i in range(3))


def comp_xf(c):
    a = c.Transform2.ArrayData
    return fa.Xf((a[0:3], a[3:6], a[6:9]), a[9:12])


# ---------- joint frames ----------
def orthonormal(axes):
    """Gram-Schmidt from Z then X; Y = Z x X. Joint axes in the data are sometimes a little off
    perpendicular (21737: primary (0.01, -1, 0)), which made three plane mates over-defined."""
    z = axes["Z"]
    z = tuple(c / norm(z) for c in z)
    x = sub(axes["X"], tuple(dot(axes["X"], z) * c for c in z))
    x = tuple(c / norm(x) for c in x)
    return {"Z": z, "X": x, "Y": cross(z, x)}


def joint_frame(data, j, world):
    o, axes = _joint_frame_raw(data, j, world)
    return o, orthonormal(axes)


def _joint_frame_raw(data, j, world):
    """World frame of a joint: (origin cm, {'X','Y','Z'} unit axes)."""
    for side in ("one", "two"):
        g = j.get("geometry_or_origin_" + side) or {}
        if "origin" in g:
            break
    else:  # both sides are joint origins: their geometry is in the owning component's space
        jo = data["joint_origins"][j["geometry_or_origin_one"]["joint_origin"]]
        g = jo["joint_geometry"]
        owner = next(u for u in (j.get("occurrence_one"), j.get("occurrence_two"))
                     if u and data["occurrences"][u]["component"] == jo["parent_component"])
        xf = world[owner]
        return (xf.apply(fa.vec(g["origin"])),
                {"Z": rot(xf, fa.vec(g["primary_axis_vector"])),
                 "X": rot(xf, fa.vec(g["secondary_axis_vector"])),
                 "Y": rot(xf, fa.vec(g["tertiary_axis_vector"]))})
    return (fa.vec(g["origin"]),
            {"Z": fa.vec(g["primary_axis_vector"]), "X": fa.vec(g["secondary_axis_vector"]),
             "Y": fa.vec(g["tertiary_axis_vector"])})


def kind_and_axis(j):
    jm = j["joint_motion"]
    kind = NEEDS.get(jm["joint_type"])
    axis = AXIS_KEY.get(jm.get("rotation_axis") or jm.get("slide_direction") or "ZAxisJointDirection", "Z")
    return kind, axis


def entities_for(kind, axis):
    """Reference entities each side needs: ('P', normal) plane, ('A', axis), ('O', axis) point,
    ('Q', normal) the origin point on side one and a plane on side two (see the module notes)."""
    others = [k for k in "XYZ" if k != axis]
    return {"rigid": [("P", "Z"), ("P", "X"), ("Q", "Y")],
            "revolute": [("A", axis), ("P", axis)],
            "slider": [("P", others[0]), ("P", others[1])],
            "cylindrical": [("A", axis)],
            "ball": [("O", axis)]}[kind]


# ---------- reference geometry ----------
class RefMaker:
    """Creates planes / axes / points in one document from a local frame (cm)."""

    def __init__(self, doc, tag):
        self.doc, self.tag, self.n = doc, tag, 0

    def _name(self, f, kind):
        if f.Name in s.ref_planes(self.doc):
            return f.Name  # a default plane already is this plane
        self.n += 1
        f.Name = f"{self.tag}_{kind}{self.n}"
        return f.Name

    def plane(self, o, n):
        f = s.plane_point_normal(self.doc, tuple(x * CM for x in o), n)
        return self._name(f, "P")

    def axis(self, o, axes, a):
        p1, p2 = [self.plane(o, axes[k]) for k in "XYZ" if k != a]
        self.doc.ClearSelection2(True)
        for name in (p1, p2):
            self.feature(name).Select2(True, 0)
        if not self.doc.InsertAxis2(True):
            raise RuntimeError("InsertAxis2 failed")
        return self._name(s.last_feature(self.doc, "RefAxis"), "A")

    def point(self, o, axes, a):
        ax, pl = self.axis(o, axes, a), self.plane(o, axes[a])
        self.doc.ClearSelection2(True)
        for name in (ax, pl):
            self.feature(name).Select2(True, 0)
        self.doc.FeatureManager.InsertReferencePoint(REFPOINT_INTERSECTION, 0, 0.0, 1)
        return self._name(s.last_feature(self.doc, "RefPoint"), "O")

    def make(self, ent, o, axes, side=0):
        what, k = ent
        if what == "Q":
            what = "O" if side == 0 else "P"
        if what == "P":
            return self.plane(o, axes[k])
        return self.axis(o, axes, k) if what == "A" else self.point(o, axes, k)

    def feature(self, name):
        return next(f for f in s.features(self.doc) if f.Name == name)


# ---------- the plan: which components, which entities ----------
def plan(data, placed):
    occs = data["occurrences"]
    world = dict(fa.walk(data["tree"]["root"], occs))
    parent = {}

    def fill(tree, up):
        for u, kids in tree.items():
            parent[u] = up
            fill(kids, u)
    fill(data["tree"]["root"], None)

    bodies_of = {}  # occurrence uuid (None = root) -> [body ids placed]
    for bid, _, _, uuid in placed:
        bodies_of.setdefault(uuid, []).append(bid)

    def rep_occ(u):
        """Occurrence that holds bodies for u: u itself or its first descendant with bodies."""
        if u in bodies_of:
            return u
        for v, p in parent.items():
            if p == u:
                r = rep_occ(v)
                if r:
                    return r
        return None

    joints, skipped = [], []
    for jid, j in (data.get("joints") or {}).items():
        kind, axis = kind_and_axis(j)
        if not kind:
            skipped.append((j["name"], j["joint_motion"]["joint_type"]))
            continue
        o, axes = joint_frame(data, j, world)
        sides = []
        for key in ("occurrence_one", "occurrence_two"):
            u = j.get(key)
            if u is None:
                sides.append((None, bodies_of[None][0]) if None in bodies_of else None)
                continue
            ru = rep_occ(u)
            if ru is None:
                break
            ent = (j.get("geometry_or_origin_" + key[-3:]) or {}).get("entity_one") or {}
            bid = ent.get("body") if ent.get("body") in bodies_of[ru] else bodies_of[ru][0]
            sides.append((ru, bid))
        else:
            if sides[0] is None and sides[1] is None:
                skipped.append((j["name"], "both sides ground"))
                continue
            joints.append({"name": j["name"], "kind": kind, "axis": axis, "o": o, "axes": axes,
                           "sides": sides, "ents": entities_for(kind, axis)})
            continue
        skipped.append((j["name"], "occurrence without bodies"))
    return world, parent, bodies_of, joints, skipped


def prepare_parts(sw, paths, world, joints):
    """Add each joint side's reference geometry to the part files; remember the feature names."""
    jobs = {}  # body part path -> [(joint index, side index)]
    for ji, jt in enumerate(joints):
        for si, side in enumerate(jt["sides"]):
            if side:
                jobs.setdefault(paths[side[1]], []).append((ji, si))
    for path, items in jobs.items():
        doc = s.ensure_loaded(sw, path)
        s._activate(sw, doc)
        for ji, si in items:
            jt = joints[ji]
            occ, _ = jt["sides"][si]
            xf = world.get(occ, fa.Xf())  # None = root: identity
            o = to_local(xf, jt["o"])
            axes = {k: dir_to_local(xf, v) for k, v in jt["axes"].items()}
            mk = RefMaker(doc, f"J{ji}{'ab'[si]}")
            jt.setdefault("names", {})[si] = [mk.make(e, o, axes, si) for e in jt["ents"]]
            jt.setdefault("local", {})[si] = (o, axes)
        s.typed(doc, "IModelDoc2").Save3(1, 0, 0)
        sw.CloseDoc(doc.GetTitle())


# ---------- mates ----------
def plane_alignment(feats):
    """Aligned (0) or anti-aligned (1) from the two planes' world normals at the current
    (ground-truth) positions, instead of letting SolidWorks pick the closest."""
    normals = []
    for comp, f in feats:
        z = f.GetSpecificFeature2().Transform.ArrayData[6:9]  # plane normal, part coordinates
        normals.append(rot(comp_xf(comp), z) if comp is not None else tuple(z))
    return 0 if dot(*normals) > 0 else 1


def add_mate(asm, a, b, mtype):
    """a, b: (component or None for the assembly, feature name)."""
    asm.ClearSelection2(True)
    feats = []
    for comp, name in (a, b):
        f = comp.FeatureByName(name) if comp is not None else \
            next(x for x in s.features(asm) if x.Name == name)
        if f is None or not f.Select2(True, 1):
            raise RuntimeError(f"cannot select {name}")
        feats.append((comp, f))
    align = plane_alignment(feats) if all(f.GetTypeName2() == "RefPlane" for _, f in feats) \
        else ALIGN_CLOSEST
    t = s.typed(asm, "IAssemblyDoc")
    mate, err = t.AddMate5(mtype, align, False, 0, 0, 0, 0, 0, 0, 0, 0, False, False, 0, 0)
    asm.ClearSelection2(True)
    if err == OVER_DEFINED:
        # A mate that repeats a constraint with a hair of difference (see the module notes; the
        # rigid joint's third plane did it in 21737). Afterwards every new mate in the assembly is
        # also "over-defined", and skipping it would leave the joint loose: stop and report.
        raise RuntimeError(f"over-defined mate {a[1]} / {b[1]}")
    if mate is None or err != 1:
        raise RuntimeError(f"AddMate5 {mtype} {a[1]} / {b[1]}: error {err}")
    return mate


def lock(asm, c1, c2, planes1, planes2):
    """Hold two components rigidly together: three coincident plane pairs. (A Lock mate did not
    pull components back after they were moved, so it cannot be tested the same way.)"""
    for p1, p2 in zip(planes1, planes2):
        add_mate(asm, (c1, p1), (c2, p2), MATE_COINCIDENT)

def mate_all(sw, asm, data, comps_sw, world, parent, bodies_of, joints):
    comp = {(uuid, bid): c for bid, _, _, uuid, c in comps_sw}
    rep = {u: comp[(u, bids[0])] for u, bids in bodies_of.items()}
    default = s.ref_planes(comps_sw[0][4].GetModelDoc2())  # same names in every part
    n = 0
    # 1. bodies of one occurrence move together
    for u, bids in bodies_of.items():
        for bid in bids[1:]:
            lock(asm, rep[u], comp[(u, bid)], default, default)
            n += 3
    # 2. joints
    jointed = set()
    ground_maker = RefMaker(asm, "G")
    for ji, jt in enumerate(joints):
        ends = []
        for si, side in enumerate(jt["sides"]):
            if side is None:  # ground: geometry in the assembly itself
                names = [ground_maker.make(e, jt["o"], jt["axes"], si) for e in jt["ents"]]
                ends.append((None, names))
            else:
                occ, bid = side
                jointed.add(occ)
                ends.append((comp[(occ, bid)], jt["names"][si]))

        for e1, e2, ent in zip(ends[0][1], ends[1][1], jt["ents"]):
            add_mate(asm, (ends[0][0], e1), (ends[1][0], e2), MATE_COINCIDENT)
            n += 1
    # 3. nested occurrences with no joints follow their parent
    for u in bodies_of:
        if u is None or u in jointed:
            continue
        p = parent.get(u)
        while p is not None and p not in bodies_of:
            p = parent.get(p)
        if p is not None:
            lock(asm, rep[p], rep[u], default, default)
            n += 3
            jointed.add(u)
    # 4. fixed components: grounded, root bodies, one per free group
    links = {u: set() for u in bodies_of}
    for jt in joints:
        a, b = [sd[0] if sd else "GROUND" for sd in jt["sides"]]
        for x, y in ((a, b), (b, a)):
            links.setdefault(x, set()).add(y)
    for u in bodies_of:
        p = parent.get(u)
        while p is not None and p not in bodies_of:
            p = parent.get(p)
        if p is not None and u not in {sd[0] for jt in joints for sd in jt["sides"] if sd}:
            links[u].add(p)
            links[p].add(u)
    fixed, seen = set(), set()
    occs = data["occurrences"]
    for u in bodies_of:
        if u in seen:
            continue
        group, stack = set(), [u]
        while stack:
            x = stack.pop()
            if x in group:
                continue
            group.add(x)
            stack.extend(links.get(x, ()))
        seen |= group
        g = [x for x in group if x in bodies_of]
        if "GROUND" in group:
            pick = [x for x in g if x is None or occs.get(x, {}).get("is_grounded")]
        else:
            pick = [x for x in g if x is None or occs.get(x, {}).get("is_grounded")] or g[:1]
        fixed |= set(pick)
    asm.ClearSelection2(True)
    for bid, _, _, uuid, c in comps_sw:
        c.Select4(True, s.NOTHING, False)
    s.typed(asm, "IAssemblyDoc").UnfixComponent()
    asm.ClearSelection2(True)
    for bid, _, _, uuid, c in comps_sw:
        if uuid in fixed:
            c.Select4(True, s.NOTHING, False)
    if fixed:
        s.typed(asm, "IAssemblyDoc").FixComponent()
    asm.ClearSelection2(True)
    return n, fixed


# ---------- checks ----------
def joint_error(jt, comp):
    """Worst violation of the joint's constraint on the current positions: (pos m, angle rad)."""
    frames = []
    for si, side in enumerate(jt["sides"]):
        if side is None:
            frames.append((tuple(x * CM for x in jt["o"]), jt["axes"]))
            continue
        xf = comp_xf(comp[(side[0], side[1])])
        o, axes = jt["local"][si]
        frames.append((xf.apply(tuple(x * CM for x in o)), {k: rot(xf, v) for k, v in axes.items()}))
    (o1, a1), (o2, a2) = frames
    d = sub(o2, o1)
    ang = lambda k: norm(cross(a1[k], a2[k]))  # 0 when parallel
    A = jt["axis"]
    k = jt["kind"]
    if k == "rigid":
        return norm(d), max(ang(x) for x in "XYZ")
    if k == "revolute":
        return norm(d), ang(A)
    if k == "slider":
        return norm(cross(d, a1[A])), max(ang(x) for x in "XYZ")
    if k == "cylindrical":
        return norm(cross(d, a1[A])), ang(A)
    return norm(d), 0.0  # ball


def positions(comps_sw):
    return {id(c): comp_xf(c) for *_, c in comps_sw}


def max_move(before, comps_sw):
    worst = 0.0
    for *_, c in comps_sw:
        a, b = before[id(c)], comp_xf(c)
        worst = max(worst, norm(sub(a.o, b.o)), *(norm(sub(x, y)) for x, y in zip(a.axes, b.axes)))
    return worst


def perturb(sw, comps_sw, fixed, rng):
    for bid, _, _, uuid, c in comps_sw:
        if uuid in fixed:
            continue
        xf = comp_xf(c)
        ax = [rng.uniform(-1, 1) for _ in range(3)]
        ax = tuple(x / norm(ax) for x in ax)
        t = math.radians(rng.uniform(3, 8))
        # Rodrigues rotation of each axis about ax (world)
        def r(v):
            cv = cross(ax, v)
            return tuple(v[i] * math.cos(t) + cv[i] * math.sin(t) + ax[i] * dot(ax, v) * (1 - math.cos(t))
                         for i in range(3))
        axes = tuple(r(a) for a in xf.axes)
        o = tuple(xf.o[i] + rng.uniform(-0.003, 0.003) for i in range(3))
        c.Transform2 = s.make_transform(sw, tuple(x for a in axes for x in a), o)


def main():
    adir = sys.argv[1]
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    ses.close_new()
    try:
        return run(sw, adir)
    finally:
        # also on an error: documents left open keep their titles, and the next run's copies of
        # the same parts then fail to open (OpenDoc6 65536)
        if "--keep-open" not in sys.argv:
            ses.close_new()


def run(sw, adir):
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 1
    name = os.path.basename(os.path.normpath(adir))
    data = json.load(open(os.path.join(adir, "assembly.json"), encoding="utf-8"))
    # fresh copies each run (reference geometry is added to them); old copies may still be locked
    # by SolidWorks, so use a new folder and clean up old ones when possible
    for old in os.listdir(os.path.join(fa.WORK, name)) if os.path.isdir(os.path.join(fa.WORK, name)) else ():
        if old.startswith("mparts"):
            shutil.rmtree(os.path.join(fa.WORK, name, old), ignore_errors=True)
    parts_dir = os.path.join(fa.WORK, name, f"mparts_{os.getpid()}")
    plain = os.path.join(fa.WORK, name, "parts")
    if os.path.isdir(plain):  # reuse f360_asm.py's imports: re-importing some STEP files crashed SW
        shutil.copytree(plain, parts_dir)
    state = {}

    def prepare(sw_, paths, placed):
        world, parent, bodies_of, joints, skipped = plan(data, placed)
        prepare_parts(sw_, paths, world, joints)
        state.update(world=world, parent=parent, bodies_of=bodies_of, joints=joints, skipped=skipped)

    asm, data, comps_sw = fa.build(sw, adir, log=lambda *_: None, parts_dir=parts_dir,
                                   prepare=prepare, suffix="_mated")
    st = state
    n, fixed = mate_all(sw, asm, data, comps_sw, st["world"], st["parent"], st["bodies_of"], st["joints"])
    before = positions(comps_sw)
    asm.EditRebuild3()
    moved = max_move(before, comps_sw)
    comp = {(uuid, bid): c for bid, _, _, uuid, c in comps_sw}

    perturb(sw, comps_sw, fixed, random.Random(seed))
    pushed = max([max(joint_error(jt, comp)) for jt in st["joints"]] or [0.0])
    asm.EditRebuild3()
    worst_p, worst_a, bad = 0.0, 0.0, []
    for jt in st["joints"]:
        p, a = joint_error(jt, comp)
        worst_p, worst_a = max(worst_p, p), max(worst_a, a)
        if p > TOL_POS_M or a > TOL_ANG:
            bad.append(f"{jt['name']}({jt['kind']}) {p:.2e}m {a:.2e}rad")
    s.typed(asm, "IModelDoc2").Save3(1, 0, 0)
    ok = moved < TOL_POS_M and not bad
    r = {"joints": len(st["joints"]), "mates": n, "fixed": len(fixed), "skipped": st["skipped"],
         "moved_at_creation_m": round(moved, 9), "pushed_err": round(pushed, 6), "worst_pos_m": round(worst_p, 9),
         "worst_ang_rad": round(worst_a, 9), "bad": bad}
    print("OK" if ok else "MISMATCH", r)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
