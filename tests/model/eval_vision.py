"""Locating things in a picture with the real model. argv: png"""
import sys, time
from PIL import Image
from afterlight import model as B
from afterlight.screen import eyes
img = Image.open(sys.argv[1]).convert("RGB"); b = B.Brain(); url = eyes.for_model(img)
t = time.perf_counter(); b.warm_image(url); print(f"picture read in advance: {(time.perf_counter()-t)*1000:.0f}ms", flush=True)
for what, (x, y) in {"the blue Yes button": (710, 285), "the Rahul Shah button": (840, 426), "the green box": (270, 320), "a purple rocket": (-1, -1)}.items():
    t = time.perf_counter(); box = b.locate(url, what); ms = (time.perf_counter() - t) * 1000
    r = eyes.to_screen(box, (0, 0, img.width, img.height)) if box else None
    hit = (r is None) if x < 0 else bool(r and r[0] <= x <= r[2] and r[1] <= y <= r[3])
    print("PASS" if hit else "FAIL", what, r, f"{ms:.0f}ms reused {b.last.get('cache_n')} new {b.last.get('prompt_n')}", flush=True)
t = time.perf_counter(); print(b.describe(url, "Which names are offered as choices?"), f"{(time.perf_counter()-t)*1000:.0f}ms")
