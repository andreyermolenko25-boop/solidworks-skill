"""Demo: two agents build a part in SolidWorks; their coloured cursors show where each step happens.

    python overlay/agent_overlay.py      (in another window, leave it running)
    python overlay/demo.py [spec.json]   (default: the L-bracket from tests/test_drawings.py)

Агент 1 does sketches and extrudes, Агент 2 does holes, fillets, chamfers, shells and patterns.
The real mouse is never moved; SolidWorks is brought to the front so the cursors sit on the model.
"""
import ctypes
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import swlib as s  # noqa: E402
import partspec as ps  # noqa: E402
from overlay.agent_cursor import Cursor, model_to_screen  # noqa: E402

BRACKET = {"material": "AISI 1020", "features": [
    {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [0, 0, 80, 50]}], "depth": 8},
    {"type": "extrude", "on": "+Z face", "sketch": [{"rect": [-34, 0, 12, 50]}], "depth": 32},
    {"type": "hole", "on": "+Z face", "at": [[10, 15], [10, -15], [30, 15], [30, -15]], "d": 6.6,
     "depth": "through"},
    {"type": "fillet", "r": 3, "edges": {"parallel": "Y"}},
]}
WORDS = {"extrude": "Вытягивание", "revolve": "Вращение", "hole": "Отверстие",
         "fillet": "Скругление", "chamfer": "Фаска", "shell": "Оболочка", "pattern": "Массив"}
PAUSE = 1.2


def item_centre(it):
    if "rect" in it or "circle" in it:
        v = it.get("rect") or it.get("circle")
        return v[0], v[1]
    if "poly" in it:
        p = it["poly"]
        return sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p)
    if "slot" in it:
        v = it["slot"]
        return (v[0] + v[2]) / 2, (v[1] + v[3]) / 2
    return 0, 0


def plane_of(doc, on):
    """(normal index, offset mm) of 'Z=5' or '+Z face'."""
    if on.endswith("face"):
        return ps.AX[on[1].upper()], ps.planar_face(doc, on.split()[0])[1]
    ax, val = on.split("=")
    return ps.AX[ax.strip().upper()], float(val)


def box_centre(doc):
    b = s.part_box(doc)
    return tuple((b[i] + b[i + 3]) / 2 for i in range(3))


def feature_points(doc, ft):
    """Model points (metres) where a feature happens: sketch centres, hole centres, edge middles."""
    t = ft["type"]
    try:
        if t in ("extrude", "revolve"):
            i, off = plane_of(doc, ft["on"])
            return [ps.world(i, off, item_centre(it)) for it in ft["sketch"]]
        if t == "hole":
            i, off = plane_of(doc, ft["on"])
            return [ps.world(i, off, p) for p in ft["at"]]
        if t in ("fillet", "chamfer"):
            return [tuple(ps.edge_points(e)[2]) for e in ps.match_edges(doc, ft["edges"])]
    except Exception:
        pass
    try:
        return [box_centre(doc)]
    except Exception:
        return [(0.0, 0.0, 0.0)]


def to_front(sw):
    """Bring the SolidWorks main window forward without touching the mouse."""
    u = ctypes.windll.user32
    hwnd = int(sw.Frame().GetHWnd())
    u.ShowWindow(hwnd, 3)  # maximised
    fg = u.GetForegroundWindow()
    a, b = u.GetWindowThreadProcessId(fg, None), ctypes.windll.kernel32.GetCurrentThreadId()
    u.AttachThreadInput(b, a, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(b, a, False)


def show_all(doc):
    doc.ShowNamedView2("*Isometric", 7)
    doc.ViewZoomtofit2()
    doc.GraphicsRedraw2()


def main():
    spec = json.load(open(sys.argv[1], encoding="utf-8")) if len(sys.argv) > 1 else BRACKET
    sw = s.connect()
    to_front(sw)
    a1, a2 = Cursor("Агент 1"), Cursor("Агент 2")
    who = lambda ft: a1 if ft["type"] in ("extrude", "revolve") else a2  # noqa: E731

    def hook(stage, n, ft, doc, f):
        ag = who(ft)
        other = a2 if ag is a1 else a1
        word = WORDS.get(ft["type"], ft["type"])
        if stage == "before":
            if n == 0:
                show_all(doc)
            other.say("ждёт")
            pts = feature_points(doc, ft)
            for k, p in enumerate(pts):
                xy = model_to_screen(sw, doc, p)
                if xy:
                    ag.move(*xy, f"{word}: точка {k + 1}/{len(pts)}" if len(pts) > 1 else word,
                            click=True)
                    time.sleep(min(PAUSE, 3.0 / len(pts)))
        else:
            show_all(doc)
            time.sleep(0.3)
            xy = model_to_screen(sw, doc, feature_points(doc, ft)[0]) if ft["type"] not in (
                "fillet", "chamfer") else model_to_screen(sw, doc, box_centre(doc))
            if xy:
                ag.move(*xy, f"{f.Name} готово", click=True)
            time.sleep(PAUSE)

    doc = ps.build(sw, spec, log=lambda *_: None, hook=hook)
    show_all(doc)
    time.sleep(0.3)
    mp = s.mass_props(doc)
    c = box_centre(doc)
    xy = model_to_screen(sw, doc, c)
    if xy:
        a1.move(xy[0] - 160, xy[1] - 120, f"масса {mp['mass']:.3f} кг")
        a2.move(xy[0] + 140, xy[1] + 80, "проверено")
    time.sleep(4)
    a1.hide()
    a2.hide()


if __name__ == "__main__":
    main()
