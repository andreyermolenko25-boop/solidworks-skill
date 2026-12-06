"""SolidWorks Simulation check on a case with a textbook answer: a cantilever with a uniform load.

Beam L x b x h = 200 x 20 x 10 mm along X (h along Y), AISI 1020 (E = 200 GPa), fixed end face
at x = 0, total load F = 100 N spread over the top face (y = +h/2), downward.
    tip deflection  d = F L^3 / (8 E I),  I = b h^3 / 12      -> 0.300 mm
    root stress     s = 3 F L / (b h^2)                         -> 30 MPa
The deflection must match within 3 % (shear deformation and the fixed-face condition add a
little). The peak von Mises stress sits at the clamped edge, where a fixed face makes a stress
singularity, so it is reported against beam theory, not asserted exactly.

    python sim_beam.py
Also exposes run_static(sw, doc, fixed_faces, load_faces, force_N, ...) for other parts.
"""
import os
import sys

import pythoncom
import win32com.client
from win32com.client import gencache, makepy

import swlib as s
import partspec

COS_TLB = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\Simulation\cosworks.tlb"
COS_CLSID = "{4B6A9EBF-8638-4C95-98C9-81AE0A7E3B24}"
COS_DLL = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\Simulation\cosworks.dll"
STATIC, SOLID_MESH = 0, 0
FIXED = 0
FORCE_NORMAL = 1
UNIT_SI, LINEAR_M = 0, 2
VON, UY, URES = 9, 1, 3


def cos_module():
    try:
        return gencache.GetModuleForTypelib(COS_CLSID, 0, 18, 0)
    except Exception:
        makepy.GenerateFromTypeLibSpec(COS_TLB, bForDemand=False)
        return gencache.GetModuleForTypelib(COS_CLSID, 0, 18, 0)


def cw_typed(obj, iface):
    return getattr(cos_module(), iface)(obj._oleobj_ if hasattr(obj, "_oleobj_") else obj)


def simulation(sw):
    """The CosmosWorks object; loads the Simulation add-in if needed."""
    raw = win32com.client.Dispatch(s._unwrap(sw))
    addin = raw.GetAddInObject("SldWorks.Simulation")
    if addin is None:
        raw.LoadAddIn(COS_DLL)
        addin = raw.GetAddInObject("SldWorks.Simulation")
    if addin is None:
        raise RuntimeError("SolidWorks Simulation add-in is not available")
    return cw_typed(win32com.client.Dispatch(addin).CosmosWorks, "ICosmosWorks")


def run_static(sw, doc, fixed_faces, load_faces, force_N, name="static", mesh_mm=None):
    """Static study: fixed faces, a total normal force spread over load_faces. Returns results."""
    cw = simulation(sw)
    adoc = cw_typed(cw.ActiveDoc, "ICWModelDoc")
    sm = cw_typed(adoc.StudyManager, "ICWStudyManager")
    study, err = sm.CreateNewStudy3(name, STATIC, SOLID_MESH, 0)
    if study is None or err:
        raise RuntimeError(f"CreateNewStudy3 error {err}")
    study = cw_typed(study, "ICWStudy")
    lr = cw_typed(study.LoadsAndRestraintsManager, "ICWLoadsAndRestraintsManager")
    disp = lambda faces: [s._unwrap(f) for f in faces]
    rest, err = lr.AddRestraint(FIXED, disp(fixed_faces), None, 0)
    if err:
        raise RuntimeError(f"AddRestraint error {err}")
    # normal force, total value, uniform; components array unused for a normal force
    force, err = lr.AddForce3(FORCE_NORMAL, 0, -1, 0, 0, 0, [], [], False, False, 0, 0,
                              0, force_N, [0, 0, 0, 0, 0, 0], False, False,
                              disp(load_faces), None, False, 0)
    if err:
        raise RuntimeError(f"AddForce3 error {err}")
    mesh = cw_typed(study.Mesh, "ICWMesh")
    if mesh_mm is None:
        # GetDefaultElementSizeAndTolerance gives "Type mismatch" for its output doubles from
        # Python (floats and ByRef VARIANTs both fail), so size from the part: a quarter of its
        # thinnest box side, i.e. about four quadratic elements through a plate's thickness.
        box = s.part_box(doc)
        size = min(box[3] - box[0], box[4] - box[1], box[5] - box[2]) / 4
        tol = size * 0.05
    else:
        size, tol = mesh_mm / 1000, mesh_mm / 1000 * 0.05
    mesh.Quality = 1  # high (second order elements)
    # CreateMesh takes the size in the MODEL's length unit, not metres: 0.0025 passed as "m"
    # on a mm part asked for 0.0025 mm elements and SolidWorks meshed for 20+ minutes.
    per_m = {0: 1000.0, 1: 100.0, 2: 1.0, 3: 1000 / 25.4, 4: 1000 / 304.8}[doc.GetUserPreferenceIntegerValue(47)]  # swUnitsLinear
    size, tol = size * per_m, tol * per_m
    err = study.CreateMesh(0, size, tol)
    if err:
        raise RuntimeError(f"CreateMesh error {err}")
    err = study.RunAnalysis()
    if err:
        raise RuntimeError(f"RunAnalysis error {err}")
    res = cw_typed(study.Results, "ICWResults")
    st, err = res.GetMinMaxStress(VON, 0, 1, None, 0, 0)  # units 0 = N/m^2 (3 = N/mm^2)
    uy, err2 = res.GetMinMaxDisplacement(UY, 1, None, 2, 0)  # 2 = metres
    fos, err3 = res.GetMinMaxFactorOfSafety(True, None, 0, 0, 0)
    # arrays: [node_min, min, node_max, max]
    return {"von_max_Pa": st[3], "uy_min_m": uy[1], "uy_max_m": uy[3],
            "fos_min": fos[0] if fos else None, "mesh_model_units": size, "errors": (err, err2, err3)}


def main():
    L, b, h, F, E = 200.0, 20.0, 10.0, 100.0, 200e9
    spec = {"material": "AISI 1020", "features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [L / 2, 0, L, h]}], "depth": b, "dir": "mid"}]}
    sw = s.connect()
    ses = s.Session(sw)  # the user's open documents are never closed
    ses.close_new()
    doc = partspec.build(sw, spec, log=lambda *_: None)
    out = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models", "sim", "beam.SLDPRT"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    doc.SaveAs3(out, 0, s.SW_SAVE_SILENT)
    fixed = [partspec.planar_face(doc, "-X")[0]]
    top = [partspec.planar_face(doc, "+Y")[0]]
    r = run_static(sw, doc, fixed, top, F)
    I = (b / 1000) * (h / 1000) ** 3 / 12
    d_th = F * (L / 1000) ** 3 / (8 * E * I)
    s_th = 3 * F * (L / 1000) / ((b / 1000) * (h / 1000) ** 2)
    d_fe = max(abs(r["uy_min_m"]), abs(r["uy_max_m"]))
    rel = abs(d_fe - d_th) / d_th
    print({"deflection_mm_fea": round(d_fe * 1000, 5), "deflection_mm_theory": round(d_th * 1000, 5),
           "rel": round(rel, 4), "von_max_MPa": round(r["von_max_Pa"] / 1e6, 2),
           "root_stress_MPa_theory": round(s_th / 1e6, 2), "fos_min": r["fos_min"],
           "mesh": r["mesh_model_units"]})
    rel_s = abs(r["von_max_Pa"] - s_th) / s_th
    mp = s.mass_props(doc)
    m_th = 7900 * (L * b * h) * 1e-9  # AISI 1020 in the SolidWorks library: 7900 kg/m^3
    rel_m = abs(mp["mass"] - m_th) / m_th
    print({"mass_kg": round(mp["mass"], 5), "mass_kg_theory": round(m_th, 5),
           "stress_rel": round(rel_s, 4)})
    # the peak sits at the clamped edge (a singularity that grows with mesh refinement), so the
    # stress gets a wider band than the deflection
    ok = rel < 0.03 and rel_s < 0.10 and rel_m < 1e-3
    print("OK" if ok else "MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
