"""Real Windows layer against our own small window. Never activates it, moves the pointer or types."""
import subprocess, sys, threading, time
CHILD = '''
import sys
from PySide6 import QtWidgets, QtCore
app = QtWidgets.QApplication([]); w = QtWidgets.QWidget(None, QtCore.Qt.WindowStaysOnTopHint); w.setWindowTitle("Afterlight self test")
w.setAttribute(QtCore.Qt.WA_ShowWithoutActivating); l = QtWidgets.QVBoxLayout(w)
lab = QtWidgets.QLabel("Count is zero"); b = QtWidgets.QPushButton("Add one"); c = QtWidgets.QCheckBox("Loud mode"); e = QtWidgets.QLineEdit(); e.setAccessibleName("Your name")
p = QtWidgets.QLineEdit("hunter2"); p.setAccessibleName("Secret"); p.setEchoMode(QtWidgets.QLineEdit.Password)
b.clicked.connect(lambda: lab.setText("Count is one"))
for x in (lab, b, c, e, p): l.addWidget(x)
g = app.primaryScreen().availableGeometry(); w.resize(260, 210); w.move(g.right() - 290, g.bottom() - 260); w.show()
QtCore.QTimer.singleShot(14000, app.quit); app.exec()
'''
from afterlight.screen import win32, perceive, eyes
win32.set_dpi_aware()
proc = subprocess.Popen([sys.executable, "-c", CHILD])
ok = lambda name, good, extra="": print("PASS" if good else "FAIL", name, extra, flush=True)
def run():
    r = perceive.UIReader(); h = None; front = win32.foreground()
    for _ in range(100):
        h = next((x for x in win32.list_windows() if win32.title(x) == "Afterlight self test"), None)
        if h: break
        time.sleep(.05)
    time.sleep(.4); s = r.read(h); find = lambda s, n: next(e for e in s.elements if n in e.name)
    print(perceive.render(s)); ok("read", len(s.elements) >= 5, f"{s.took_ms:.0f}ms")
    ok("password hidden", find(s, "Secret").password and "hunter2" not in perceive.render(s))
    ids = {e.name: e.id for e in s.elements}
    t = time.perf_counter(); r.invoke(find(s, "Add one")); ms = (time.perf_counter() - t) * 1000
    seen = None
    for _ in range(20):
        s2 = r.read(h)
        if any("one" in e.name and e.role == "text" for e in s2.elements): seen = (time.perf_counter() - t) * 1000; break
        time.sleep(.03)
    print(f"  change visible after {seen or 0:.0f}ms"); ok("button pressed with no mouse, window behind", any("one" in e.name and e.role == "text" for e in s2.elements), f"{ms:.0f}ms")
    ok("ids stay stable", all(e.id == ids[e.name] for e in s2.elements if e.name in ids)); print("  delta:", perceive.delta(s, s2).replace("\n", " | "))
    r.invoke(find(s2, "Loud")); time.sleep(.1); ok("checkbox state seen", find(r.read(h), "Loud").state == "on")
    ok("live re-check", r.live(find(s2, "Loud"), h) is not None)
    img = eyes.grab(s.rect); eyes.ocr_lines(img); t = time.perf_counter(); lines = eyes.ocr_lines(img)
    ok("Windows OCR", any("Loud" in x for x, _ in lines), f"{(time.perf_counter()-t)*1000:.0f}ms {[x for x, _ in lines]}")
    a, b, c, d = win32.work_area(); full = eyes.grab((a, b, c, d)); t = time.perf_counter(); n = len(eyes.ocr_lines(full)); ok("full-screen OCR", n > 0, f"{(time.perf_counter()-t)*1000:.0f}ms {n} lines")
    t = time.perf_counter(); eyes.for_model(full); print(f"  picture prep {(time.perf_counter()-t)*1000:.0f}ms")
    win32.place(h, (c - 700, d - 420, c - 350, d - 60)); time.sleep(.3); got = win32.rect(h)
    ok("placed exactly", max(abs(x - y) for x, y in zip(got, (c - 700, d - 420, c - 350, d - 60))) <= 2, got)
    old = find(s2, "Loud"); proc.terminate(); proc.wait(); time.sleep(.2)
    try: ok("closed window is handled", r.live(old, h) is None and not r.read(h).elements)
    except Exception as e: ok("closed window is handled", False, repr(e))
    ok("focus never taken", win32.foreground() == front)
t = threading.Thread(target=run); t.start(); t.join(25); proc.kill()
