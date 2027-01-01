"""Read-only check against whatever is open now. Prints counts and timing, never window contents."""
import threading, statistics as st
from afterlight.screen import win32, perceive
def run():
    r = perceive.UIReader()
    for h in win32.list_windows()[:6]:
        if win32.user32.IsIconic(h): continue
        s = [r.read(h) for _ in range(4)]
        txt = perceive.render(s[-1])
        print(f"{s[-1].app:24} controls={len(s[-1].elements):4} sparse={s[-1].sparse!s:5} first={s[0].took_ms:.0f}ms "
              f"median={st.median(x.took_ms for x in s[1:]):.0f}ms  prompt~{len(txt)//4} tokens")
win32.set_dpi_aware()
t = threading.Thread(target=run); t.start(); t.join()
