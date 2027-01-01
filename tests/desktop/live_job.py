"""If the app is killed, does the model server go too? CPU only."""
import subprocess, sys, time, httpx
p = subprocess.Popen([sys.executable, "-c", "from afterlight import model as B; import time; B.start_server(cpu=True); print('up', flush=True); time.sleep(99)"], stdout=subprocess.PIPE, text=True)
print(p.stdout.readline().strip()); p.kill(); time.sleep(1.5)
try: httpx.get("http://127.0.0.1:8093/health", timeout=1); print("FAIL server survived")
except httpx.HTTPError: print("PASS server ended with the app")
