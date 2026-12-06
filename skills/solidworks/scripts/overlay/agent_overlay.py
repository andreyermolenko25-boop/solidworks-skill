"""Transparent, click-through overlay that shows each agent as a coloured, labelled cursor.

It never touches the real mouse: agents send messages over UDP (localhost) and the overlay
animates its own drawn cursors. Clicks pass straight through to SolidWorks.

Run:   python agent_overlay.py            (leave it running; Ctrl+C or close from the tray to stop)
Send:  see agent_cursor.py  -> Cursor("Агент 1").move(x, y, "Вытягивание")

Message (JSON, one per datagram):
  {"agent": "Агент 1", "x": 800, "y": 400, "text": "Эскиз на Спереди", "click": true}
  {"agent": "Агент 1", "hide": true}
Coordinates are physical screen pixels.
"""
import ctypes
import json
import math
import socket
import time
import tkinter as tk

PORT = 47231
KEY = "#010203"  # transparent colour
PALETTE = ["#ff3b30", "#0a84ff", "#30d158", "#ff9f0a", "#bf5af2", "#64d2ff"]
GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = \
    -20, 0x80000, 0x20, 0x80, 0x8000000

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


class Agent:
    def __init__(self, canvas, name, color):
        self.c, self.name, self.color = canvas, name, color
        self.x = self.y = self.tx = self.ty = -100.0
        self.sx = self.sy = -100.0
        self.t0, self.dur = 0.0, 0.6
        self.text, self.ripple, self.visible = "", None, True
        self.items = []

    def target(self, x, y, text, click):
        self.sx, self.sy, self.tx, self.ty = self.x, self.y, float(x), float(y)
        if self.x < -50:  # first appearance: start at the target
            self.sx, self.sy = self.tx, self.ty
        d = math.hypot(self.tx - self.sx, self.ty - self.sy)
        self.dur = min(1.2, 0.25 + d / 1500)
        self.t0 = time.time()
        if text is not None:
            self.text = text
        if click:
            self.ripple = time.time() + self.dur
        self.visible = True

    def step(self, now):
        k = min(1.0, (now - self.t0) / self.dur) if self.dur else 1.0
        e = 1 - (1 - k) ** 3  # ease-out
        self.x = self.sx + (self.tx - self.sx) * e
        self.y = self.sy + (self.ty - self.sy) * e

    def draw(self, now):
        for i in self.items:
            self.c.delete(i)
        self.items = []
        if not self.visible or self.x < -50:
            return
        x, y, c = self.x, self.y, self.c
        arrow = [x, y, x, y + 26, x + 7, y + 20, x + 12, y + 31, x + 17, y + 29, x + 12, y + 18, x + 21, y + 18]
        self.items.append(c.create_polygon(arrow, fill=self.color, outline="white", width=2))
        label = self.name + (": " + self.text if self.text else "")
        t = c.create_text(x + 26, y + 34, text=label, anchor="nw", fill="white",
                          font=("Segoe UI", 10, "bold"))
        bx = c.bbox(t)
        r = c.create_rectangle(bx[0] - 6, bx[1] - 3, bx[2] + 6, bx[3] + 3, fill=self.color, outline="")
        c.tag_raise(t)
        self.items += [r, t]
        if self.ripple and now >= self.ripple:
            age = now - self.ripple
            if age < 0.6:
                rad = 6 + 40 * age
                self.items.append(c.create_oval(x - rad, y - rad, x + rad, y + rad,
                                                outline=self.color, width=3))
            else:
                self.ripple = None


def main():
    root = tk.Tk()
    root.overrideredirect(True)
    w, h = root.winfo_screenwidth(), root.winfo_screenheight()
    # cover the whole virtual desktop (all monitors)
    u = ctypes.windll.user32
    vx, vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
    vw, vh = u.GetSystemMetrics(78) or w, u.GetSystemMetrics(79) or h
    root.geometry(f"{vw}x{vh}+{vx}+{vy}")
    root.attributes("-topmost", True)
    root.attributes("-transparentcolor", KEY)
    root.configure(bg=KEY)
    canvas = tk.Canvas(root, bg=KEY, highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    root.update_idletasks()
    hwnd = u.GetParent(root.winfo_id())
    style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
    u.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT
                     | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", PORT))
    sock.setblocking(False)
    agents = {}

    def tick():
        while True:
            try:
                data, _ = sock.recvfrom(65536)
            except BlockingIOError:
                break
            try:
                m = json.loads(data.decode("utf-8"))
            except ValueError:
                continue
            name = str(m.get("agent", "Агент"))
            if name not in agents:
                agents[name] = Agent(canvas, name, m.get("color") or PALETTE[len(agents) % len(PALETTE)])
            a = agents[name]
            if m.get("hide"):
                a.visible = False
            elif "x" in m and "y" in m:
                a.target(m["x"] - vx, m["y"] - vy, m.get("text"), m.get("click", False))
            elif "text" in m:
                a.text = m["text"]
        root.attributes("-topmost", True)
        now = time.time()
        for a in agents.values():
            a.step(now)
            a.draw(now)
        root.after(16, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
