from elib import *
w=kit.session(T); b=Browser()
try:
    for i,where in enumerate(sys.argv[1:]):
        b.panel(w, where); b.js("await page.waitForTimeout(3500)"); b.shot(f"look{i}", full=True); print("=====", where); print(b.text("body")[:3500])
finally: b.close()
