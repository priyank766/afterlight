"""Pixels: window capture, Windows' built-in OCR, and the picture sent to the vision model."""
from __future__ import annotations

import asyncio
import base64
import ctypes
import io
import re
import time
from pathlib import Path

from PIL import Image

from .perceive import Element, Snapshot


def grab(rect: tuple[int, int, int, int]) -> Image.Image:
    import mss

    left, top, right, bottom = rect
    with mss.MSS() as s:
        shot = s.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def screen() -> tuple[int, int, int, int]:
    import mss

    with mss.MSS() as s:
        m = s.monitors[1]
        return m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"]


def save(img: Image.Image, title: str) -> Path:
    import ctypes.wintypes

    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x27, None, 0, buf)  # Pictures, wherever the user keeps it
    folder = Path(buf.value or Path.home() / "Pictures") / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w .-]", "", title)[:50].strip(" .") or "Window"
    path = folder / f"{name} {time.strftime('%Y-%m-%d %H%M%S')}.png"
    img.save(path)
    return path


def for_model(img: Image.Image, max_pixels: int = 1_000_000) -> str:
    """Data URL at about 1,000 image tokens. Coordinates come back as 0-999, so scale does not matter."""
    k = min(1.0, (max_pixels / (img.width * img.height)) ** 0.5)
    if k < 1:
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


async def _ocr(img: Image.Image):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    writer = DataWriter()
    writer.write_bytes(img.convert("RGBA").tobytes("raw", "BGRA"))
    bmp = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, img.width, img.height)
    return await OcrEngine.try_create_from_user_profile_languages().recognize_async(bmp)


def ocr_lines(img: Image.Image) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Text with its box, in image pixels. Words far apart on one line become separate entries."""
    out = []
    for line in asyncio.run(_ocr(img)).lines:
        run: list = []
        for word in line.words:
            r = word.bounding_rect
            box = (int(r.x), int(r.y), int(r.x + r.width), int(r.y + r.height))
            if run and box[0] - run[-1][1][2] > 1.6 * (box[3] - box[1]):
                out.append(_join(run))
                run = []
            run.append((word.text, box))
        if run:
            out.append(_join(run))
    return out


def _join(run):
    boxes = [b for _, b in run]
    return (" ".join(t for t, _ in run), (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                          max(b[2] for b in boxes), max(b[3] for b in boxes)))


def add_ocr(snap: Snapshot, new_id) -> int:
    """Give a window with no accessibility data a clickable list of the words visible in it."""
    left, top = snap.rect[:2]
    have = {e.name.lower() for e in snap.elements}
    n = 0
    for text, (a, b, c, d) in ocr_lines(grab(snap.rect))[:120]:
        if len(text) > 1 and text.lower() not in have:
            snap.elements.append(Element(new_id(snap.hwnd, text, a, b), "ocr", text, (left + a, top + b, left + c, top + d)))
            n += 1
    return n


def to_screen(box, rect) -> tuple[int, int, int, int]:
    """0-999 model coordinates to physical screen pixels."""
    left, top, right, bottom = rect
    w, h = right - left, bottom - top
    a, b, c, d = (max(0, min(999, int(v))) for v in box)
    a, c, b, d = min(a, c), max(a, c), min(b, d), max(b, d)
    return left + a * w // 999, top + b * h // 999, left + c * w // 999, top + d * h // 999
