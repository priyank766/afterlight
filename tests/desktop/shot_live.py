"""Is the overlay really invisible to capture? Compares the bar's area with and without it."""
import threading, time
from PySide6 import QtCore, QtWidgets
from afterlight.screen import win32, eyes
win32.set_dpi_aware(); app = QtWidgets.QApplication([])
from afterlight.ui.overlay import Overlay
area = (560, 0, 1360, 130); before = eyes.grab(area); front = win32.foreground(); ui = Overlay(); ui.mark((700, 60, 900, 100), "test", "#FF0000")
def look():
    after = eyes.grab(area); red = sum(1 for p in after.resize((400, 65)).convert("RGB").getdata() if p[0] > 220 and p[1] < 60 and p[2] < 60)
    print("PASS" if red < 5 else "FAIL", "drawings hidden from capture, red pixels:", red); print("PASS" if win32.foreground() == front else "FAIL", "focus not taken")
    print("PASS" if win32.owner_at(800, 80) != win32.root(int(ui.canvas.winId())) else "FAIL", "clicks pass through the canvas")
    c = ui.bar.frameGeometry().center(); k = ui.bar.devicePixelRatioF(); me = int(ui.bar.winId()); at = lambda: win32.owner_at(int(c.x() * k), int(c.y() * k))
    print("PASS" if at() != me else "FAIL", "clicks pass through the idle bar"); ui.bar.set_buttons(["Yes", "No"], True); app.processEvents()
    print("PASS" if at() == me else "FAIL", "the card takes clicks"); print("PASS" if win32.foreground() == front else "FAIL", "card does not take focus"); app.quit()
QtCore.QTimer.singleShot(900, look); app.exec()
