"""Draws the pictures in the README from the real window and bar, off-screen:  python -m docs.pictures"""
import os
import sys
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QPA_FONTDIR="C:/Windows/Fonts", QT_SCALE_FACTOR="2")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication([])
from app import brand as X
from app.overlay import Bar
from app.window import Home, Settings

OUT, keep = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent), []


def bar(state, text, sub="", options=(), primary=False, loud=0.0, t=3.0):
    w = Bar()
    keep.append(w)
    w.show_state(state, text, sub)
    w.set_buttons(list(options), primary)
    w.open.stop()
    w._opened(1.0)
    w.veil.setEnabled(False)
    w.clock.stop()
    w.light.t = t
    w.light.settle()
    w.light.loud = loud
    w.light.now[:2] += (.5 * loud, .55 * loud)
    app.processEvents()
    return w.grab()


def window(page=0, history=(), t=4.0):
    h = Home(Settings(Path("none")), ["Microphone Array (Realtek)"])
    keep.append(h)
    h.show()
    h.show_state("ready", "Let go when you’re done")
    for x in history:
        h.add(*x)
    h._page(page)
    h.stage.clock.stop()
    h.stage.light.t = t
    h.stage.light.settle()
    for _ in range(5):
        app.processEvents()
    if page:  # no keyboard ring in a picture
        for b in h.findChildren(QtWidgets.QWidget):
            b.clearFocus()
        app.processEvents()
    return h.grab()


def sheet(w, h, color="#05070A"):
    im = QtGui.QPixmap(w * 2, h * 2)
    im.setDevicePixelRatio(2)
    im.fill(QtGui.QColor(color))
    p = QtGui.QPainter(im)
    p.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.SmoothPixmapTransform)
    keep.append(im)
    return im, p


def framed(p, pic, x, y):
    r = QtCore.QRectF(x, y, pic.width() / 2, pic.height() / 2)
    path = QtGui.QPainterPath()
    path.addRoundedRect(r, 14, 14)
    p.save()
    p.setClipPath(path)
    p.drawPixmap(r.topLeft(), pic)
    p.restore()
    p.setPen(QtGui.QPen(QtGui.QColor("#2A303A"), 1))
    p.drawPath(path)


im, p = sheet(1000, 330)  # the top of the README
light = X.Light(floor=.80, veil=.35, tallest=420)
light.t, light.state = 11.0, "done"
light.settle()
light.paint(p, QtCore.QRectF(0, 0, 1000, 330), 28)
g = bar("listening", "Reply to Asha that Friday works", loud=.7, t=7)
p.drawPixmap(QtCore.QPointF(500 - g.width() / 4, 70), g)
p.end()
im.save(str(OUT / "hero.png"))

im, p = sheet(1000, 490)
for x, y, g in ((-8, 0, bar("listening", "Open Chrome and search for running shoes", loud=.6)), (-8, 160, bar("acting", "Clicking Search", "Move the mouse to stop", t=5)),
                (-8, 330, bar("done", "Found running shoes. Two are listed.", t=8)), (496, 0, bar("waiting", "Send this reply to Asha?", "Click, or hold Caps Lock and say it", ("Yes", "No"), True, t=5)),
                (496, 215, bar("asking", "Which Rahul do you mean?", "Click, or hold Caps Lock and say it", ("Rahul Mehta", "Rahul Shah", "Rahul Verma"), t=6))):
    p.drawPixmap(QtCore.QPointF(x, y), g)
p.end()
im.save(str(OUT / "bar.png"))

did = [("open Chrome and search for running shoes", "Found running shoes. Two are listed.", True), ("book the cheapest train to Pune", "Okay, I didn't book it.", False),
       ("how much did I get in maths", "You got 17 out of 20 in maths.", True)]
im, p = sheet(1000, 700)
framed(p, window(history=did), 20, 20)
framed(p, window(page=1), 520, 20)
p.end()
im.save(str(OUT / "window.png"))
X.picture(128).save(str(OUT / "icon.png"))
os._exit(0)
