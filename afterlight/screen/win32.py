"""Thin Win32 layer: windows, DPI, synthetic input. No COM, safe from any thread."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes as w

from .. import NAME

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
ULONG_PTR = ctypes.c_size_t
TAG = 0x534B594C  # marks our own input, so the takeover watcher never mistakes it for the user

user32.GetForegroundWindow.restype = w.HWND
user32.GetWindow.restype = w.HWND
user32.GetAncestor.restype = w.HWND
user32.GetAncestor.argtypes = [w.HWND, w.UINT]
user32.WindowFromPoint.restype = w.HWND
user32.WindowFromPoint.argtypes = [w.POINT]
for _f in ("IsWindowVisible", "IsIconic", "GetWindowTextLengthW", "SetForegroundWindow", "IsWindow"):
    getattr(user32, _f).argtypes = [w.HWND]
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
kernel32.OpenProcess.restype = w.HANDLE
kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]


def set_dpi_aware() -> None:
    """Physical pixels everywhere, so UIA rects, screenshots and clicks agree at 125% scaling."""
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2


# ---------------------------------------------------------------- windows
def title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(hwnd, buf, 128)
    return buf.value


def pid_of(hwnd: int) -> int:
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def exe_name(hwnd: int) -> str:
    h = kernel32.OpenProcess(0x1000, False, pid_of(hwnd))  # QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        size = w.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        return buf.value.rsplit("\\", 1)[-1].lower() if ok else ""
    finally:
        kernel32.CloseHandle(h)


def rect(hwnd: int) -> tuple[int, int, int, int]:
    r = w.RECT()
    # Extended frame bounds: the visible window, without the invisible resize border.
    if dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def session() -> int:
    """Each signed-in Windows user has their own, and their own copy of the app."""
    n = w.DWORD()
    kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(n))
    return n.value


def own_taskbar_icon() -> None:
    """Without this Windows shows Python's icon on the taskbar."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(NAME))


def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def root(hwnd: int) -> int:
    return user32.GetAncestor(hwnd, 2) or hwnd


def list_windows() -> list[int]:
    """Visible, titled, uncloaked top-level windows in z-order (front first)."""
    out: list[int] = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        if user32.IsWindowVisible(h) and user32.GetWindowTextLengthW(h) and class_name(h) != "Progman":
            cloaked = w.DWORD()
            dwmapi.DwmGetWindowAttribute(w.HWND(h), 14, ctypes.byref(cloaked), 4)
            if not cloaked.value:
                out.append(h)
        return True

    user32.EnumWindows(cb, 0)
    return out


def popups(hwnd: int) -> list[int]:
    """Menus and dropdowns are separate top-level windows drawn above their app."""
    pid, out = pid_of(hwnd), []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        if h == hwnd:
            return False  # everything after this is behind the app
        own_window = user32.GetWindowLongW(w.HWND(h), -16) & 0xC00000 == 0xC00000 and not user32.GetWindow(w.HWND(h), 4)
        # A second Chrome or Notepad window has a caption and no owner: it is not a menu of this one.
        if user32.IsWindowVisible(h) and pid_of(h) == pid and not own_window:
            cloaked = w.DWORD()
            dwmapi.DwmGetWindowAttribute(w.HWND(h), 14, ctypes.byref(cloaked), 4)
            l, t, r, b = rect(h)
            if not cloaked.value and r - l > 20 and b - t > 20:
                out.append(h)
        return True

    user32.EnumWindows(cb, 0)
    return out[:4]


def owner_at(x: int, y: int) -> int:
    return root(user32.WindowFromPoint(w.POINT(x, y)) or 0)


def uncovered(hwnd: int) -> bool:
    """Are this window's own pixels what is on screen? Checked at the centre and near each corner."""
    l, t, r, b = rect(hwnd)
    dx, dy = (r - l) // 8, (b - t) // 8
    mine = {hwnd, *popups(hwnd)}
    return all(owner_at(x, y) in mine for x, y in (
        ((l + r) // 2, (t + b) // 2), (l + dx, t + dy), (r - dx, t + dy), (l + dx, b - dy), (r - dx, b - dy)))


def focus(hwnd: int, timeout: float = 0.6) -> bool:
    """Bring a window to the front and confirm it got there."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    if foreground() == hwnd:
        return True
    # Windows only lets the process that received the last input change focus. A no-op key
    # event satisfies that rule without changing any system setting.
    _send([_key(0xE8, 0), _key(0xE8, 2)])
    user32.SetForegroundWindow(hwnd)
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        if root(foreground()) == hwnd:
            return True
        time.sleep(0.01)
    return False


def work_area() -> tuple[int, int, int, int]:
    r = w.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


def place(hwnd: int, box: tuple[int, int, int, int]) -> None:
    """Move a window so its visible edge fits `box`; the invisible resize border hangs outside."""
    user32.ShowWindow(hwnd, 9)
    outer = w.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(outer))
    l, t, r, b = rect(hwnd)
    x, y = box[0] - (l - outer.left), box[1] - (t - outer.top)
    cx, cy = box[2] + (outer.right - r) - x, box[3] + (outer.bottom - b) - y
    user32.SetWindowPos(w.HWND(hwnd), None, x, y, cx, cy, 0x0010 | 0x4000)  # NOACTIVATE, ASYNC


def zoomed(hwnd: int) -> bool:
    return bool(user32.IsZoomed(w.HWND(hwnd)))


def maximize(hwnd: int) -> None:
    user32.ShowWindow(hwnd, 3)


def corners(n: int, area: tuple[int, int, int, int]) -> list[tuple[int, int, int, int]]:
    l, t, r, b = area
    mx, my = (l + r) // 2, (t + b) // 2
    if n <= 2:
        return [(l, t, mx, b), (mx, t, r, b)][:n]
    four = [(l, t, mx, my), (mx, t, r, my), (l, my, mx, b), (mx, my, r, b)]
    return four if n == 4 else [(l, t, mx, b), four[1], four[3]]


# ---------------------------------------------------------------- input
class _MI(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", ULONG_PTR)]


class _KI(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", _MI), ("ki", _KI)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]


user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]


def _key(vk: int, flags: int, scan: int = 0) -> INPUT:
    return INPUT(1, _U(ki=_KI(vk, scan, flags, 0, TAG)))


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    return INPUT(0, _U(mi=_MI(dx, dy, data & 0xFFFFFFFF, flags, 0, TAG)))


def _send(items: list[INPUT]) -> None:
    arr = (INPUT * len(items))(*items)
    if user32.SendInput(len(items), arr, ctypes.sizeof(INPUT)) != len(items):
        raise OSError("Windows blocked the input (the target may be running as administrator)")


def move(x: int, y: int) -> None:
    vx, vy, vw, vh = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    nx = round((x - vx) * 65535 / max(1, vw - 1))
    ny = round((y - vy) * 65535 / max(1, vh - 1))
    _send([_mouse(0x0001 | 0x8000 | 0x4000, nx, ny)])


def click(x: int, y: int, button: str = "left", count: int = 1) -> None:
    move(x, y)
    down, up = {"left": (2, 4), "right": (8, 16)}[button]
    _send([_mouse(f) for _ in range(count) for f in (down, up)])


def scroll(amount: int, x: int | None = None, y: int | None = None) -> None:
    """Positive scrolls down. One unit is one wheel notch."""
    if x is not None and y is not None:
        move(x, y)
    _send([_mouse(0x0800, data=-120 * amount)])


user32.GetKeyboardLayout.restype = w.HANDLE
user32.VkKeyScanExW.argtypes, user32.VkKeyScanExW.restype = [w.WCHAR, w.HANDLE], ctypes.c_short


def type_text(text: str, stop=lambda: False) -> None:
    """Real key presses where the keyboard layout has the character, Unicode input for the rest (Hindi, emoji).

    Notepad reads Unicode input late: sent in a batch, every character comes out as the last one."""
    layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(foreground(), None))
    caps = user32.GetKeyState(0x14) & 1
    batch: list[INPUT] = []
    for ch in text.replace("\r\n", "\n"):
        scan = 0x0D if ch == "\n" else user32.VkKeyScanExW(ch, layout) if len(ch.encode("utf-16-le")) == 2 else -1
        if scan & 0xFFFF == 0xFFFF or scan >> 8 & 6:  # not on this layout, or it needs Ctrl/AltGr
            if batch:
                _send(batch)
                batch = []
                time.sleep(0.004)
            if stop():
                return
            raw = ch.encode("utf-16-le")
            for i in range(0, len(raw), 2):
                unit = int.from_bytes(raw[i:i + 2], "little")
                _send([_key(0, 4, unit), _key(0, 6, unit)])
                time.sleep(0.004)
            continue
        vk, shift = scan & 0xFF, bool(scan >> 8 & 1) != bool(caps and ch.isalpha())
        keys = [_key(vk, 0), _key(vk, 2)]
        batch += [_key(0x10, 0), *keys, _key(0x10, 2)] if shift else keys
        if len(batch) >= 48:
            if stop():
                return
            _send(batch)
            batch = []
            time.sleep(0.004)
    if batch and not stop():
        _send(batch)


VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "tab": 0x09, "esc": 0x1B,
      "escape": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
      "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "playpause": 0xB3, "nexttrack": 0xB0,
      "prevtrack": 0xB1, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
_EXTENDED = {0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0xAF, 0xAE, 0xAD, 0xB3, 0xB0, 0xB1}


def modifiers_held() -> bool:
    """Ctrl, Shift, Alt or Win is physically down, which would change the meaning of our input."""
    return any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x10, 0x11, 0x12, 0x5B, 0x5C))


def die_with_us(process_handle: int) -> int:
    """Tie a child to this process: Windows ends it if we are closed or crash, so the GPU is always freed."""
    class Limits(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64 * 2), ("flags", w.DWORD), ("b", ctypes.c_size_t * 2), ("c", w.DWORD),
                    ("d", ctypes.c_size_t), ("e", w.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("mem", ctypes.c_size_t * 4)]

    kernel32.CreateJobObjectW.restype = w.HANDLE
    kernel32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job, info = kernel32.CreateJobObjectW(None, None), Limits(flags=0x2000)  # KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) or \
            not kernel32.AssignProcessToJobObject(job, process_handle):
        raise ctypes.WinError(ctypes.get_last_error())
    return job  # deliberately never closed


def parse_keys(combo: str) -> list[int]:
    out = []
    for part in combo.lower().replace(" ", "").split("+"):
        if part in VK:
            out.append(VK[part])
        elif len(part) == 1 and part.isascii() and part.isalnum():
            out.append(ord(part.upper()))
        elif len(part) == 1:
            vk = user32.VkKeyScanW(ctypes.c_wchar(part)) & 0xFF
            if vk == 0xFF:
                raise ValueError(f"unknown key: {part}")
            out.append(vk)
        else:
            raise ValueError(f"unknown key: {part!r}")
    return out


def tap(vk: int) -> None:
    _send([_key(vk, 0), _key(vk, 2)])


def press(combo: str) -> None:
    keys = parse_keys(combo)
    ext = lambda k: 1 if k in _EXTENDED else 0
    _send([_key(k, ext(k)) for k in keys] + [_key(k, ext(k) | 2) for k in reversed(keys)])
