"""Push-to-talk speech recognition on the CPU, transcribing while you speak.

Opening the microphone takes about 360 ms on this laptop, long enough to lose the first word. So the
stream stays open and keeps the last 300 ms in memory, overwritten continuously and never saved.
Nothing is recognised until the talk key goes down.
"""
from __future__ import annotations

import queue
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np

RATE = 16000
BLOCK = 320  # 20 ms


_BLUETOOTH = re.compile(r"headset|hands-?free|airpods|buds|bluetooth|rockerz|\bbth", re.I)
_NOT_A_MIC = re.compile(r"stereo mix|mapper|primary|pc speaker|line in", re.I)


def choose_mic(wanted: str = "") -> tuple[int | None, str]:
    """(device, name). A Bluetooth headset sends phone-call quality sound, which speech models mishear, so the
    laptop's own microphone is preferred over one. `wanted` is part of a name and always wins."""
    import sounddevice as sd

    api = next((a for a in sd.query_hostapis() if a["name"] == "Windows WASAPI"), None)
    if api is None:
        return None, "default microphone"
    mics = [(i, sd.query_devices(i)["name"]) for i in api["devices"] if sd.query_devices(i)["max_input_channels"]]
    if wanted:
        return next(((i, n) for i, n in mics if wanted.lower() in n.lower()), (None, "default microphone"))
    usual = next(((i, n) for i, n in mics if i == api["default_input_device"]), None)
    if usual and not _BLUETOOTH.search(usual[1]):
        return usual
    own = [(i, n) for i, n in mics if not _BLUETOOTH.search(n) and not _NOT_A_MIC.search(n)]
    return (own or [usual or (None, "default microphone")])[0]


def mics() -> list[str]:
    import sounddevice as sd

    api = next((a for a in sd.query_hostapis() if a["name"] == "Windows WASAPI"), None)
    names = [sd.query_devices(i) for i in api["devices"]] if api else []
    return [d["name"] for d in names if d["max_input_channels"] and not _NOT_A_MIC.search(d["name"])]


def find_model(root: Path) -> Path | None:
    hits = sorted((root / "vendor" / "asr").glob("**/*encoder*.onnx"))
    return hits[0].parent if hits else None


COMMON = ("MKBHD", "YouTube", "WhatsApp", "Gmail", "Notepad", "Chrome", "Wikipedia", "Flipkart", "LinkedIn", "GitHub")  # often misheard


def hints(names: list[str], limit: int = 60) -> str:
    """Names worth expecting, in the form sherpa-onnx wants: "MKBHD/Rahul Mehta"."""
    seen: dict[str, str] = {}
    for n in names:
        n = re.sub(r"[^A-Za-z0-9' ]+", " ", n).strip()
        if 2 < len(n) <= 24 and len(n.split()) <= 3 and not n.isdigit():
            seen.setdefault(n.lower(), n)
    return "/".join(list(seen.values())[:limit])


class Recognizer:
    """Parakeet TDT 0.6b v2 (English). It hears the whole clip each time, which takes a fraction of a second."""

    def __init__(self, folder: Path, threads: int = 6, names: list[str] = ()):
        import sherpa_onnx

        pick = lambda part: str(next(folder.glob(f"*{part}*.onnx")))
        vocab = folder / "bpe.vocab"
        self.names = [*names, *COMMON]
        self.can_hint = vocab.exists()
        # Above about 2, hints start to put names where none were said ("Stop" became "LinkedIn LinkedIn").
        extra = dict(decoding_method="modified_beam_search", hotwords_score=1.5, modeling_unit="bpe", bpe_vocab=str(vocab)) if self.can_hint else {}
        self.rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=pick("encoder"), decoder=pick("decoder"), joiner=pick("joiner"), tokens=str(folder / "tokens.txt"),
            num_threads=threads, model_type="nemo_transducer", **extra)
        self.noise = np.random.default_rng(0).normal(0, 0.001, RATE * 2).astype(np.float32)
        self.hear(self.noise * 5)  # the first run is slow, so have it now

    def _once(self, audio: np.ndarray, before: float, after: float, names: str) -> str:
        # Silence at the edges keeps the first and last word; pure digital silence can blank a one-word clip.
        x = np.concatenate([self.noise[:int(RATE * before)], audio, self.noise[-int(RATE * after):]])
        s = self.rec.create_stream(hotwords=names) if self.can_hint and names else self.rec.create_stream()
        s.accept_waveform(RATE, x.astype(np.float32))
        self.rec.decode_stream(s)
        return s.result.text.strip()

    def hear(self, audio: np.ndarray, on_screen: list[str] = ()) -> str:
        peak = float(np.abs(audio).max(initial=0.0))
        if peak > 0.001:
            audio = audio * min(30.0, 0.7 / peak)  # a quiet laptop microphone
        names = hints([*self.names, *on_screen])
        return self._once(audio, 0.25, 0.5, names) or self._once(audio, 0.5, 1.0, "")


class Clip:
    """What has been said since the talk key went down, and how much of it is already in text."""

    def __init__(self):
        self.parts: list[np.ndarray] = []
        self.n = self.voiced = self.covered = 0  # samples: heard, end of the last speech, end of what was transcribed
        self.loudest, self.text = 0.0, ""

    def add(self, block: np.ndarray) -> None:
        self.parts.append(block)
        self.n += len(block)
        level = float(np.sqrt(np.mean(block**2)))
        self.loudest = max(self.loudest, level)
        if level > max(0.003, 0.1 * self.loudest):
            self.voiced = self.n

    def due(self) -> bool:
        """At a pause, so the text is ready if the key is released there; otherwise once a second for the caption."""
        paused = self.n - self.voiced > 0.14 * RATE and self.voiced > self.covered
        return self.loudest > 0.003 and (paused or self.n - self.covered > RATE and self.n < 15 * RATE)

    def complete(self) -> bool:
        return bool(self.text) and self.voiced <= self.covered


class Ears(threading.Thread):
    def __init__(self, rec: Recognizer, on_partial: Callable[[str], None], on_final: Callable[[str, float], None],
                 on_screen: Callable[[], list[str]] = list):
        super().__init__(daemon=True, name="ears")
        self.rec, self.on_partial, self.on_final, self.on_screen = rec, on_partial, on_final, on_screen
        self.mic, self.mic_name = None, ""
        self.level = 0.0  # how loud it is right now, for the bar
        self.q: queue.Queue = queue.Queue()
        self.ring: deque = deque(maxlen=30)  # what was said while the hold was being recognised
        self.talking = False
        self.closing: tuple[float, float] | None = None  # (release time, when its audio has all arrived)

    def start_mic(self, wanted: str = "") -> None:
        import sounddevice as sd

        device, self.mic_name = choose_mic(wanted)
        if self.mic is not None:  # another one was chosen in the window
            self.mic.close()
        kw = dict(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, latency="low", callback=self._audio)
        try:  # auto_convert: Windows resamples the microphone's own 48 kHz stereo
            self.mic = sd.InputStream(device=device, extra_settings=sd.WasapiSettings(auto_convert=True) if device is not None else None, **kw)
            self.mic.start()
        except sd.PortAudioError:
            if device is None:
                raise
            self.mic_name = "default microphone"
            self.mic = sd.InputStream(**kw)
            self.mic.start()

    def _audio(self, data, frames, t, status) -> None:
        block = data[:, 0].copy()
        if self.talking:
            self.level = float(np.sqrt(np.mean(block * block)))
            self.q.put(block)
            if self.closing and time.perf_counter() >= self.closing[1]:
                self._end()
        else:
            self.ring.append(block)

    def press(self) -> None:
        if self.talking:
            self.closing = None  # pressed again before the last words arrived: carry on
            return
        self.q.put("start")
        for b in list(self.ring):
            self.q.put(b)
        self.ring.clear()
        self.talking = True

    def release(self) -> None:
        """The last word is still on its way through the driver, so keep listening for that long."""
        if self.talking and not self.closing:
            now = time.perf_counter()
            self.closing = now, now + min(0.25, float(self.mic.latency)) + 0.03

    def _end(self) -> None:
        released, self.closing = self.closing[0], None
        self.talking = False
        self.q.put(("end", released))

    def _transcribe(self, clip: Clip) -> str:
        n = clip.n
        try:
            names = self.on_screen()
        except Exception:
            names = []
        clip.text = self.rec.hear(np.concatenate(clip.parts), names)
        clip.covered = n
        return clip.text

    def run(self) -> None:
        clip = None
        while True:
            item = self.q.get()
            try:
                if isinstance(item, str):
                    clip = Clip()
                elif isinstance(item, tuple):
                    if clip is not None:
                        text = "" if clip.loudest <= 0.003 else clip.text if clip.complete() else self._transcribe(clip)
                        self.on_final(text, (time.perf_counter() - item[1]) * 1000)
                    clip = None
                elif clip is not None:
                    clip.add(item)
                    if self.q.empty() and clip.due():
                        before = clip.text
                        if self._transcribe(clip) not in ("", before):
                            self.on_partial(clip.text)
            except Exception as e:
                clip = None
                print("ears:", repr(e))
                self.on_final("", 0.0)
