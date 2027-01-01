"""One-command GPU check: load, memory, model score, picture speed, then a soak for the known Windows vision crash.
Usage: python -m tests.gpu_check [picture.png] [--soak 60]"""
import subprocess, sys, time
from PIL import Image
from afterlight import model as B
from afterlight.screen import eyes
smi = lambda q: subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
print("before:", smi("memory.used,power.draw,clocks.gr"))
t = time.perf_counter(); p = B.start_server(); print(f"loaded in {time.perf_counter()-t:.1f}s |", smi("memory.used,memory.free"), flush=True)
try:
    subprocess.run([sys.executable, "-m", "tests.eval_brain"]); print("during:", smi("memory.used,power.draw,clocks.gr,temperature.gpu"), flush=True)
    if len(sys.argv) > 1 and sys.argv[1].endswith(".png"):
        subprocess.run([sys.executable, "-m", "tests.eval_vision", sys.argv[1]])
        n, b, img, times = int(sys.argv[sys.argv.index("--soak") + 1]) if "--soak" in sys.argv else 40, B.Brain(), Image.open(sys.argv[1]).convert("RGB"), []
        for i in range(n):
            url = eyes.for_model(img.crop((i, i, img.width - i, img.height - i))); t = time.perf_counter()
            b.locate(url, "the blue Yes button"); times.append((time.perf_counter() - t) * 1000)
            if p.poll() is not None: print("CRASHED at picture", i); break
        times.sort(); print(f"soak: {len(times)} new pictures, median {times[len(times)//2]:.0f}ms, worst {times[-1]:.0f}ms |", smi("memory.used,temperature.gpu"))
finally:
    p.terminate()
