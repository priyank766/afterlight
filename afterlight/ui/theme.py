"""One look for everything: dark glass with a living light behind it.

The light is an aurora. The voice is a line, and curtains of light rise from it. The same light is the icon, the voice
meter and the sign that work is going on, so there is nothing else to learn.
"""
from __future__ import annotations

import ctypes
import math
import time

import numpy as np
from PySide6 import QtCore, QtGui

Qt, F = QtCore.Qt, QtCore.QRectF
INK, GLASS, TEXT, SOFT, LINE = "#050608", "#0B0D11", "#F5F7FA", "#A4ACB8", "#23272F"
MINT, AMBER, RED = "#7DF5D0", "#FFC46B", "#FF8478"
SANS = "'Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI'"
SHOW = "'Segoe UI Variable Display', 'Segoe UI Variable', 'Segoe UI'"
ICONS = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'"
GEAR, BACK, SEND, STOP, CHECK, CROSS = "\ue713", "\ue72b", "\ue74a", "\ue71a", "\ue73e", "\ue711"

# From the line upward: root, body, tip. Colour changes only when it means something.
AURORA = np.array([[.62, 1.0, .86], [.05, .80, .66], [.16, .30, .95]], np.float32)
ASKING = np.array([[1.0, .90, .66], [1.0, .56, .12], [.80, .20, .16]], np.float32)
FAILED = np.array([[1.0, .74, .68], [.95, .22, .18], [.55, .06, .28]], np.float32)
#         strength, reach, width, middle: how each state looks before the voice or the clock moves it
STATES = {"idle": (.42, .30, .62, .5), "loading": (.30, .22, .30, .5), "listening": (.80, .34, .60, .5), "thinking": (.85, .52, .22, .5),
          "acting": (.85, .52, .22, .5), "waiting": (.75, .40, .75, .5), "asking": (.75, .40, .75, .5), "done": (.80, .46, .95, .5),
          "failed": (.60, .32, .60, .5), "stopped": (.22, .20, .50, .5)}


def moving() -> bool:
    """Windows has a switch for people who want no animation."""
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def font(px: int, weight=QtGui.QFont.DemiBold, icons: bool = False) -> QtGui.QFont:
    f = QtGui.QFont()
    f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"] if icons else ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"])
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


class Light:
    """The aurora, drawn into a small picture that is stretched over the glass. It is all soft, so nothing is lost."""

    def __init__(self, floor: float = .78, veil: float = 0.0, tallest: int = 130, spread: float = 1.0) -> None:
        self.floor, self.veil = floor, veil  # where the line lies; how much the light is held back behind the words
        self.spread = spread  # how much wider than usual the light lies
        self.tallest = tallest  # in taller glass the light does not grow with it
        self.fold = 1.0 if tallest <= 130 else 2.4  # tall light would otherwise be one single ray
        self.state, self.t, self.last = "idle", 0.0, time.monotonic()
        self.now = np.array(STATES["idle"], np.float32)
        self.colors, self.loud = AURORA.copy(), 0.0

    def step(self, level: float = 0.0) -> None:
        now = time.monotonic()
        dt, self.last = min(.1, now - self.last), now
        self.t += dt
        want = np.array(STATES[self.state], np.float32)
        loud = min(1.0, math.sqrt(max(0.0, level)) * 3.4) if self.state == "listening" else 0.0
        self.loud += (loud - self.loud) * (1 - math.exp(-dt * (22 if loud > self.loud else 6)))  # up fast, down slowly
        want[0] += .5 * self.loud
        want[1] += .55 * self.loud
        if self.state in ("thinking", "acting", "loading"):  # it wanders while it works
            want[3] = .5 + .33 * math.sin(self.t * 1.9)
        self.now += (want - self.now) * (1 - math.exp(-dt * 7))
        goal = {"waiting": ASKING, "asking": ASKING, "failed": FAILED}.get(self.state, AURORA)
        self.colors += (goal - self.colors) * (1 - math.exp(-dt * 6))

    def settle(self) -> None:
        """Go straight to how this state looks: for pictures, and for people who want no animation."""
        self.now = np.array(STATES[self.state], np.float32)
        self.colors = {"waiting": ASKING, "asking": ASKING, "failed": FAILED}.get(self.state, AURORA).copy()

    def field(self, w: int, h: int) -> np.ndarray:
        power, reach, width, middle = self.now
        reach = reach * min(1.0, self.tallest / h)
        t = self.t
        x = np.linspace(0, 1, w, dtype=np.float32)
        y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        wide = x * w / max(h, 1) * self.fold  # rays keep their size whatever the shape of the glass
        env = np.exp(-np.abs((x - middle) / (width * .52 * self.spread)) ** 2.4)
        line = self.floor + (.035 + .05 * self.loud) * np.sin(x * 5.2 + t * 1.1) + .018 * np.sin(x * 11 - t * 1.7)
        # Curtains: slow folds, with finer rays running through them.
        fold = .5 + .5 * np.sin(wide * 2.1 + t * .8 + 1.4 * np.sin(wide * .9 - t * .5))
        rays = .5 + .5 * np.sin(wide * 9.5 - t * 1.3 + 2.2 * np.sin(wide * 2.3 + t * .7))
        fine = .5 + .5 * np.sin(wide * 23 + t * 1.9 + 3 * np.sin(wide * 3.7 - t))
        tall = reach * (.30 + .75 * fold + .28 * rays * (.6 + self.loud)) * (.35 + .65 * env)
        glow = env * (.42 + .34 * fold + .24 * rays * (.7 + .3 * fine))
        up = line - y
        over = np.clip(up * h * .5 + .5, 0, 1)  # above or below the line, without a hard edge
        rise = np.clip(up / np.maximum(tall, .02), 0, None)
        curtain = np.exp(-rise * 1.75) * over * glow
        a = np.clip(rise / .55, 0, 1)[..., None]
        b = np.clip((rise - .45) / 1.1, 0, 1)[..., None]
        root, body, tip = self.colors
        rgb = ((root * (1 - a) + body * a) * (1 - b) + tip * b) * (curtain * 1.5)[..., None]
        # The glass floor: a dim, shorter reflection.
        below = np.exp(np.minimum(up, 0) / np.maximum(tall * .42, .015)) * (1 - over) * glow
        rgb += (body * .55 + tip * .25) * (below * .62)[..., None]
        thin = (1.7 + 1.8 * self.loud) / h
        self.line, self.along = line, env ** 1.3 * (.75 + .4 * fold)  # the line itself is drawn as a curve, in paint()
        rgb += root * (np.exp(-(up / (thin * 4.5)) ** 2) * env * .42)[..., None]
        if self.veil:
            rgb *= (1 - self.veil * np.clip((self.floor - .16 - y) / .22, 0, 1))[..., None]
        return 1 - np.exp(-rgb * power * 1.35)

    def paint(self, p: QtGui.QPainter, box: QtCore.QRectF, radius: float, solid: float = 1.0, bare: bool = False) -> None:
        """Glass, light and a rim that catches it. bare: only the light, on the plain background of a window."""
        w, h = max(8, round(box.width() / 2)), max(8, round(box.height() / (2 if bare else 1)))
        rgb = self.field(w, h)
        out = np.empty((h, w, 4), np.uint8)
        base = np.array([.030, .036, .048], np.float32) * (1 - .45 * np.linspace(0, 1, h, dtype=np.float32)[:, None, None])
        if bare:
            base = np.array(QtGui.QColor(INK).getRgbF()[:3], np.float32)
        out[..., :3] = (np.clip(rgb + base, 0, 1)[..., ::-1] * 255).astype(np.uint8)
        out[..., 3] = 255
        rim = np.clip(rgb.max(0) * .45 + .15, 0, 1)
        self.keep = out  # QImage only borrows it
        pic = QtGui.QImage(out.data, w, h, w * 4, QtGui.QImage.Format_RGB32)
        p.save()
        p.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.SmoothPixmapTransform)
        brush = QtGui.QBrush(pic)
        brush.setTransform(QtGui.QTransform().translate(box.x(), box.y()).scale(box.width() / w, box.height() / h))
        p.setPen(Qt.NoPen)
        p.setBrush(brush)
        p.setOpacity(p.opacity() * solid)
        p.drawRoundedRect(box, radius, radius)
        p.setOpacity(1.0 if solid == 1.0 else solid)
        self._line(p, box, radius)
        if bare:
            return p.restore()
        # The rim is brightest where the light behind it is.
        shine = QtGui.QLinearGradient(box.left(), 0, box.right(), 0)
        for i in range(0, 13):
            c = rim[min(w - 1, round(i / 12 * (w - 1)))]
            shine.setColorAt(i / 12, QtGui.QColor.fromRgbF(*[float(v) for v in c]))
        p.setBrush(Qt.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QBrush(shine), 1.1))
        p.drawRoundedRect(box.adjusted(.6, .6, -.6, -.6), radius - .6, radius - .6)
        p.restore()


    def _line(self, p: QtGui.QPainter, box: QtCore.QRectF, radius: float) -> None:
        """The voice, as a real curve: smooth at any size and on any screen."""
        n = len(self.line)
        curve = QtGui.QPainterPath()
        for i in [*range(0, n - 1, 4), n - 1]:
            x, y = box.left() + box.width() * i / (n - 1), box.top() + box.height() * float(self.line[i])
            curve.lineTo(x, y) if i else curve.moveTo(x, y)
        core = np.clip(self.colors[0] * .45 + .6, 0, 1)
        glass = QtGui.QPainterPath()
        glass.addRoundedRect(box, radius, radius)
        p.save()
        p.setClipPath(glass)
        p.setBrush(Qt.NoBrush)
        for wide, much in ((4.2, .20), (2.6, .40), (1.5, 1.0)):
            shade = QtGui.QLinearGradient(box.left(), 0, box.right(), 0)
            for k in range(17):
                a = 1 - math.exp(-float(self.along[min(n - 1, round(k / 16 * (n - 1)))]) * float(self.now[0]) * 2.2)
                shade.setColorAt(k / 16, QtGui.QColor.fromRgbF(*[float(v) for v in core], max(0.0, min(1.0, a * much))))
            p.setPen(QtGui.QPen(QtGui.QBrush(shade), wide * (1 + .7 * self.loud), Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
            p.drawPath(curve)
        p.restore()


# The icon on a 64 x 64 sheet: three curtains of light, and the line they rise from. Each is a start and its curves (or straight edges).
MARK = (((6, 50), (6, 36, 9, 27, 16, 18), (22.5, 25), (20, 33, 20, 40, 21, 47)),
        ((25, 46), (24, 30, 27, 15, 36, 3), (43.5, 12), (39, 23, 39, 34, 40, 46)),
        ((44, 47), (43, 38, 46, 29, 52, 22), (58.5, 29), (56, 36, 56, 43, 58, 50)))
FOOT = ((4, 57), (22, 50, 42, 50, 60, 57), (42, 55, 22, 55, 4, 57))
# At 16 to 24 pixels there is only room for wider curtains, wider gaps and a line of one full pixel.
MARK_SMALL = (((4, 46), (4, 34, 7, 26, 13, 18), (20, 25), (18, 32, 18, 39, 19, 44)),
              ((25, 44), (24, 28, 27, 13, 35, 2), (43, 11), (39, 22, 39, 33, 39, 44)),
              ((45, 44), (45, 37, 47, 29, 53, 22), (60, 29), (58, 35, 58, 41, 60, 46)))
FOOT_SMALL = ((2, 59), (20, 50, 44, 50, 62, 59), (62, 62), (44, 57, 20, 57, 2, 62))


def picture(n: int) -> QtGui.QPixmap:
    """The icon: the mark on plain white, so that it looks the same on a light and on a dark taskbar."""
    big = 8 if n <= 64 else 2
    size = n * big
    pic = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32_Premultiplied)
    pic.fill(Qt.transparent)
    p = QtGui.QPainter(pic)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setPen(Qt.NoPen)

    def shape(parts) -> QtGui.QPainterPath:
        out = QtGui.QPainterPath(QtCore.QPointF(*parts[0]))
        for q in parts[1:]:
            out.cubicTo(*q) if len(q) == 6 else out.lineTo(*q)
        out.closeSubpath()
        return out

    def fall(top, bottom, *stops) -> QtGui.QLinearGradient:
        out = QtGui.QLinearGradient(0, top, 0, bottom)
        for at, c in stops:
            out.setColorAt(at, QtGui.QColor(c))
        return out
    small = n <= 24
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawRoundedRect(F(0, 0, 64, 64), 9, 9)
    if not small:  # a hairline, so that the white has an edge on a white page
        p.setPen(QtGui.QPen(QtGui.QColor(10, 60, 70, 34), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(F(.5, .5, 63, 63), 8.5, 8.5)
        p.setPen(Qt.NoPen)
    fit = .86 if small else .74
    p.translate(32, 32)
    p.scale(fit, fit)
    p.translate(-32, -32 if small else -30)
    for i, parts in enumerate(MARK_SMALL if small else MARK):
        p.setBrush(fall(3, 48, (0, "#0B6A96"), (.5, "#159FA0"), (1, "#3FE0BF")) if i == 1 else fall(18, 50, (0, "#128C9C"), (1, "#36D9B8")))
        p.drawPath(shape(parts))
    p.setBrush(QtGui.QColor("#22C9AB"))
    p.drawPath(shape(FOOT_SMALL if small else FOOT))
    p.end()
    return QtGui.QPixmap.fromImage(pic.scaled(n, n, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))


def icon() -> QtGui.QIcon:
    out = QtGui.QIcon()
    for n in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        out.addPixmap(picture(n))
    return out


def save_ico(path: str) -> None:
    """Every size in one file: Windows would blur a single large picture into a small icon."""
    import io

    from PIL import Image

    def pil(n):
        buf = QtCore.QBuffer()
        buf.open(QtCore.QIODevice.WriteOnly)
        picture(n).save(buf, "PNG")
        return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")
    sizes = (256, 128, 64, 48, 40, 32, 24, 20, 16)
    pil(256).save(path, "ICO", sizes=[(n, n) for n in sizes], append_images=[pil(n) for n in sizes[1:]])
