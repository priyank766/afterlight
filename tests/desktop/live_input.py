"""Checks that our own input is seen as synthetic. Moves the pointer by 0 px."""
import time
from afterlight.screen import win32
from afterlight.screen.takeover import InputWatch
from afterlight.screen.apps import Apps
win32.set_dpi_aware()
human = []
iw = InputWatch(human.append, lambda: None, lambda d: None); iw.start(); assert iw.ready.wait(3)
p = win32.w.POINT(); win32.user32.GetCursorPos(win32.ctypes.byref(p))
for _ in range(20): win32.move(p.x, p.y); time.sleep(.005)
time.sleep(.2)
print("watching:", iw.ready.is_set(), "| synthetic seen:", iw.synthetic, "| human events:", iw.human)
a = Apps(); t = time.perf_counter(); n = a.build(); print("apps indexed:", n, f"{(time.perf_counter()-t)*1000:.0f}ms")
for q in ("notepad", "calculator", "chrome", "vs code", "file explorer", "settings", "paint"): print(" ", q, "->", (a.match(q) or ["-"])[0])
