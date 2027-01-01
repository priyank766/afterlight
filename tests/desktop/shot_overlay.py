"""Renders the bar, cards and drawings to PNG files off-screen, for a visual check. Takes no input."""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["QT_QPA_FONTDIR"] = "C:/Windows/Fonts"
from PySide6 import QtWidgets, QtGui, QtCore
app = QtWidgets.QApplication([])
from afterlight.ui import overlay as O
out = sys.argv[1]
W = 1536
img = QtGui.QImage(W, 864, QtGui.QImage.Format_ARGB32); img.fill(QtGui.QColor("#E9EDF3"))
c = O.Canvas(); c.resize(W, 864); c.edge = O.BLUE
c.add((200, 300, 340, 340), "Bluetooth is in here. Turn it on with this switch.", O.GREEN)
c.add((1300, 780, 1420, 820), "Send button", O.AMBER)
bars = []
for i, (st, t, s, b, p) in enumerate([("idle", "Hold Caps Lock to talk", "", [], 0), ("acting", "Clicking Reply", "Move the mouse to stop", [], 0),
    ("waiting", "Click “Send”?", "Click, or hold Caps Lock and say it", ["Yes", "No"], 1),
    ("asking", "Which Rahul do you mean?", "Click, or hold Caps Lock and say it", ["Rahul Mehta", "Rahul Shah"], 0)]):
    x = O.Bar(); x.show_state(st, t, s); x.set_buttons(b, bool(p)); app.processEvents(); x.adjustSize(); bars.append(x)
q = QtGui.QPainter(img); q.drawPixmap(0, 0, c.grab()); y = 20
for x in bars: q.drawPixmap(620, y, x.grab()); y += x.height() + 14
q.end(); img.save(out); print("saved")
