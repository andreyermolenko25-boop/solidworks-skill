"""Export the active part / assembly / drawing: STEP, IGES, Parasolid, STL, 3MF, PDF, DXF, DWG.

Success is the file on disk, new or changed, not SaveAs's return value (unreliable). STL keeps the
model's own coordinates (SolidWorks moves it into positive space by default) and its quality is
set for the call and restored. Approach after hjbaard/SolidWorks-MCP and kbedrich/solidworks-agent
(both MIT).

    python export.py out.step [out.stl ...]        exports the active document
"""
import os
import sys

import pythoncom
import win32com.client.dynamic
from win32com.client import VARIANT

import swlib as s

FORMATS = {".step", ".stp", ".igs", ".iges", ".x_t", ".x_b", ".stl", ".3mf", ".pdf", ".dxf", ".dwg"}
DRAWING_ONLY = {".pdf"}  # a part/assembly to PDF is a 3D PDF; use a drawing for sheets
MESH = {".stl", ".3mf"}

# swUserPreferenceIntegerValue_e / Toggle_e
PREF_STL_QUALITY = 78       # swSTLQuality: 1 coarse, 2 fine, 3 custom
PREF_STL_DONT_TRANSLATE = 71  # swSTLDontTranslateToPositive
PREF_STL_ONE_FILE = 72        # swSTLComponentsIntoOneFile
QUALITY = {"coarse": 1, "fine": 2}


def _stamp(path):
    return os.path.getmtime(path) if os.path.exists(path) else None


def export(sw, doc, path, quality="fine"):
    """Write doc to path (format from the extension). Returns {"path", "bytes"}; raises on failure."""
    path = os.path.abspath(path)
    ext = os.path.splitext(path)[1].lower()
    if ext not in FORMATS:
        raise ValueError(f"unknown format {ext}; one of {sorted(FORMATS)}")
    if ext in DRAWING_ONLY and doc.GetType() != 3:
        raise ValueError("PDF sheets come from a drawing; make one with drawing.py first")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    before = _stamp(path)
    restore = []
    if ext in MESH:
        for kind, pref, val in (("i", PREF_STL_QUALITY, QUALITY[quality]),
                                ("t", PREF_STL_DONT_TRANSLATE, True),
                                ("t", PREF_STL_ONE_FILE, True)):
            get = sw.GetUserPreferenceIntegerValue if kind == "i" else sw.GetUserPreferenceToggle
            put = sw.SetUserPreferenceIntegerValue if kind == "i" else sw.SetUserPreferenceToggle
            restore.append((put, pref, get(pref)))
            put(pref, val)
    try:
        doc.ClearSelection2(True)
        data = s._unwrap(sw.GetExportFileData(1)) if ext == ".pdf" else s.NOTHING  # swExportPDFData
        err = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        warn = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        # SaveAs on the extension: (name, version 0 = current, options 1 = silent, export data,
        # err, warn). ByRef VARIANTs need win32com's dynamic dispatch, not the raw Invoke of Com.
        win32com.client.dynamic.Dispatch(s._unwrap(doc.Extension)).SaveAs(path, 0, 1, data, err, warn)
    finally:
        for put, pref, val in restore:
            put(pref, val)
    after = _stamp(path)
    if after is None or after == before:
        raise RuntimeError(f"export wrote nothing to {path} (error {err.value}, warning {warn.value})")
    return {"path": path, "bytes": os.path.getsize(path)}


def main():
    sw = s.connect()
    doc = sw.ActiveDoc
    if doc is None:
        sys.exit("no active document")
    for p in sys.argv[1:]:
        print(export(sw, doc, p))


if __name__ == "__main__":
    main()
