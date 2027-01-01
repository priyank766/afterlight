"""Notice when the human touches the mouse or keyboard, and stop at once.

Uses Raw Input rather than a low-level hook: a Python hook sits in the path of every keystroke and
would make the whole laptop lag. Raw Input is delivered asynchronously. The agent tags its own input;
anything without the tag is treated as the user, on-screen keyboards and odd touchpads included.
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes as w
from typing import Callable

from .win32 import TAG, kernel32, tap, user32

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.restype = w.HWND
user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [
    w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
kernel32.GetModuleHandleW.restype = w.HMODULE
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]


class _WC(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("inst", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HANDLE),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class _RID(ctypes.Structure):
    _fields_ = [("page", w.USHORT), ("usage", w.USHORT), ("flags", w.DWORD), ("hwnd", w.HWND)]


class _HDR(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("size", w.DWORD), ("device", w.HANDLE), ("wparam", w.WPARAM)]


class _MOUSE(ctypes.Structure):
    _fields_ = [("flags", w.USHORT), ("_pad", w.USHORT), ("btn", w.USHORT), ("btndata", w.USHORT),
                ("raw", w.ULONG), ("dx", w.LONG), ("dy", w.LONG), ("extra", w.ULONG)]


class _KBD(ctypes.Structure):
    _fields_ = [("make", w.USHORT), ("flags", w.USHORT), ("res", w.USHORT), ("vk", w.USHORT),
                ("msg", w.UINT), ("extra", w.ULONG)]


class _DATA(ctypes.Union):
    _fields_ = [("mouse", _MOUSE), ("kbd", _KBD)]


class _RAW(ctypes.Structure):
    _fields_ = [("hdr", _HDR), ("d", _DATA)]


user32.GetRawInputData.argtypes = [w.HANDLE, w.UINT, w.LPVOID, ctypes.POINTER(w.UINT), w.UINT]


class InputWatch(threading.Thread):
    """on_human(kind) for real input; on_stop() for Esc twice; on_talk(down) for Caps Lock held.

    Windows switches Caps Lock on the way down. A tap is left alone; after a hold it is switched back."""

    CAPS, HOLD = 0x14, 0.25

    def __init__(self, on_human: Callable[[str], None], on_stop: Callable[[], None], on_talk: Callable[[bool], None]):
        super().__init__(daemon=True, name="input-watch")
        self.on_human, self.on_stop, self.on_talk = on_human, on_stop, on_talk
        self.synthetic = self.human = 0
        self._caps_up = threading.Event()
        self._caps_up.set()
        self.ready = threading.Event()
        self._esc = 0.0
        self._travel = 0
        self._travel_t = 0.0

    def run(self) -> None:
        self._proc = WNDPROC(self._wndproc)  # keep a reference or it is garbage collected
        inst = kernel32.GetModuleHandleW(None)
        wc = _WC(proc=self._proc, inst=inst, name="VoiceAgentInput")
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, "VoiceAgentInput", "", 0, 0, 0, 0, 0, w.HWND(-3), None, inst, None)
        rid = (_RID * 2)(_RID(1, 2, 0x100, self.hwnd), _RID(1, 6, 0x100, self.hwnd))  # mouse, keyboard; INPUTSINK
        if not user32.RegisterRawInputDevices(rid, 2, ctypes.sizeof(_RID)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.ready.set()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(msg))

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == 0x00FF:
                self._raw(lp)
        except Exception as e:  # an exception must never escape into the window procedure
            print("input-watch:", repr(e))
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _caps_down(self) -> None:
        if self._caps_up.is_set():  # else it is the key repeating
            self._caps_up.clear()
            threading.Thread(target=self._hold, daemon=True, name="talk-key").start()

    def _hold(self) -> None:
        if self._caps_up.wait(self.HOLD):
            return  # a tap: ordinary Caps Lock
        try:
            self.on_talk(True)
            # the key going up is not reported while a window running as administrator is in front
            while not self._caps_up.wait(0.05) and user32.GetAsyncKeyState(self.CAPS) & 0x8000:
                pass
        finally:
            self._caps_up.set()
            try:
                tap(self.CAPS)
            except OSError as e:
                print("caps lock:", e)
            self.on_talk(False)

    def _raw(self, lp) -> None:
        raw, size = _RAW(), w.UINT(ctypes.sizeof(_RAW))
        if user32.GetRawInputData(lp, 0x10000003, ctypes.byref(raw), ctypes.byref(size), ctypes.sizeof(_HDR)) in (0, 0xFFFFFFFF):
            return
        extra = raw.d.mouse.extra if raw.hdr.type == 0 else raw.d.kbd.extra
        if extra == TAG:
            self.synthetic += 1
            return
        self.human += 1
        now = time.monotonic()
        if raw.hdr.type == 0:
            m = raw.d.mouse
            if m.btn & 0x0D55:  # a button going down or the wheel; letting go is not a takeover
                self.on_human("mouse")
                return
            # Ignore a bumped desk: require about 25 px of travel inside 0.3 s.
            if now - self._travel_t > 0.3:
                self._travel, self._travel_t = 0, now
            self._travel += abs(m.dx) + abs(m.dy)
            if self._travel > 25:
                self._travel = 0
                self.on_human("motion")
        elif raw.hdr.type == 1 and raw.d.kbd.vk == self.CAPS:
            self._caps_up.set() if raw.d.kbd.flags & 1 else self._caps_down()
        elif raw.hdr.type == 1 and not raw.d.kbd.flags & 1:  # key down
            vk = raw.d.kbd.vk
            if vk == 0x1B:
                if now - self._esc < 1.0:
                    self.on_stop()
                self._esc = now
            elif vk in (0x10, 0x11, 0x12):
                pass  # modifiers alone
            else:
                self.on_human("keyboard")
