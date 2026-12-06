"""Client side of the agent overlay: move a named, coloured cursor without touching the real mouse.

    from overlay.agent_cursor import Cursor
    a1 = Cursor("Агент 1")
    a1.move(900, 500, "Эскиз")                 # screen pixels
    a1.to_model(sw, doc, (0.01, 0, 0.02), "Вытягивание 10 мм", click=True)   # a 3D point in metres
    a1.to_feature_tree(sw, doc, "Front Plane")  # roughly over the FeatureManager entry

If the overlay is not running, every call is a silent no-op (UDP to localhost).
"""
import ctypes
import json
import socket
import time

PORT = 47231
_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class Cursor:
    def __init__(self, name, color=None, pace=0.0):
        self.name, self.color, self.pace = name, color, pace

    def _send(self, **m):
        m["agent"] = self.name
        if self.color:
            m["color"] = self.color
        try:
            _sock.sendto(json.dumps(m, ensure_ascii=False).encode("utf-8"), ("127.0.0.1", PORT))
        except OSError:
            pass
        if self.pace:
            time.sleep(self.pace)

    def move(self, x, y, text=None, click=False):
        self._send(x=int(x), y=int(y), text=text, click=click)

    def say(self, text):
        self._send(text=text)

    def hide(self):
        self._send(hide=True)

    def to_model(self, sw, doc, xyz, text=None, click=False):
        p = model_to_screen(sw, doc, xyz)
        if p:
            self.move(p[0], p[1], text, click)

    def to_feature_tree(self, sw, doc, name, text=None, click=True):
        p = feature_tree_point(doc, name)
        if p:
            self.move(p[0], p[1], text, click)


def _graphics_hwnd(doc):
    mv = doc.ActiveView
    return int(mv.GetViewHWnd()) if mv is not None else 0


def model_to_screen(sw, doc, xyz):
    """Screen pixel of a model point (metres) in the active view, or None."""
    mv = doc.ActiveView
    if mv is None:
        return None
    mu = sw.GetMathUtility()
    import swlib
    pt = mu.CreatePoint(swlib.darr(xyz))
    v = pt.MultiplyTransform(mv.Transform).ArrayData  # model -> view (device units, origin top-left)
    hwnd = _graphics_hwnd(doc)
    p = _POINT(int(round(v[0])), int(round(v[1])))
    ctypes.windll.user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y


def feature_tree_point(doc, name):
    """Approximate screen point of a FeatureManager item: left pane of the document frame,
    rows of ~20 px in feature order. Good enough to show *where* an agent is working."""
    import swlib
    names = [f.Name for f in swlib.features(doc)]
    if name not in names:
        return None
    hwnd = _graphics_hwnd(doc)
    r = _RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    row = names.index(name)
    return r.left - 230, r.top + 60 + 20 * row
