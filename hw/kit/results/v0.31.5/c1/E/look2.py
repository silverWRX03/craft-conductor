from elib import *
w=kit.session(T); b=Browser()
try:
    b.panel(w, "#s/test-1284/mods"); b.js("await page.waitForTimeout(3000)"); b.shot("look-mods"); print(b.text("main")[:1500])
    b.js("await page.getByRole('button', {name: /Add mods|Browse|Add a mod/}).first().click(); await page.waitForTimeout(3500)"); b.shot("look-browse"); print("-----", b.text("body")[:2500]); print(b.js("return [page.url(), page.context().pages().length]"))
finally: b.close()
