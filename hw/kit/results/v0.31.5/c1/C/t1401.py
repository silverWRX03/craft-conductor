"""1401: settings of an old Minecraft (PvP, monsters off; command blocks never touched) after an update to one that has them as game rules."""
from c import *
c = Check(1401); sid = "test-1401"
if sid not in ids():
    with slot("1401-make"): new("Test 1401", "vanilla", "1.21.8", 26)
local(sid); no_auto(sid); say(set_page(sid, what={"adv:PvP": False, "adv:Spawn monsters": False}))
with slot("1401"): start(sid); stop(sid)
say({k: prop(sid, k) for k in ("pvp", "spawn-monsters", "enable-command-block", "allow-nether")}, mc(sid)); check(sid)
RULES = ("pvp", "spawn_monsters", "command_blocks_work"); SHOW = """await u.go(a.sid,'settings'); const f = page.locator('#main form').first(); await f.locator('button[type=submit]').waitFor(); await page.waitForTimeout(800); await f.locator('details.advanced > summary').click(); const out = {};
  for (const l of await f.locator('.props label').all()) { const b = l.locator('input[type=checkbox]'); if (await b.count()) out[(await l.innerText()).split('\\n')[0].trim()] = await b.first().isChecked(); else if (await l.locator('select').count()) out[(await l.innerText()).split('\\n')[0].trim()] = await l.locator('select').inputValue(); } await u.shot('1401-settings', true); return out"""
def rules(): return {r: ask(sid, f"gamerule {r}", rf"(?i)rule \S*{r} is .*set to") for r in RULES}
with slot("1401"):
    r = apply(sid); c.ok(f"updated to {mc(sid)}", r["ok"] and mc(sid) != "1.21.8", r); start(sid) if status(sid)["state"] != "running" else None
    s = ui(SHOW, sid=sid); say(s); pick = lambda word: next((v for k, v in s.items() if re.search(word, k, re.I)), None)
    c.ok("Settings, Advanced server settings: PvP, monsters and command blocks off, the Nether on", [str(pick(x)).lower() for x in (r"\(pvp\)", "monsters", "command block", "nether")] == ["false", "false", "false", "true"], s)
    g = rules(); c.ok("gamerule pvp, spawn_monsters and command_blocks_work each say false", all(re.search(r"\bfalse\b", v) for v in g.values()) and len(g) == 3, g)
    say(set_page(sid, what={"adv:PvP": True})); stop(sid); start(sid); g = rules()
    c.ok("PvP switched on there and the server restarted: it stays on", re.search(r"\btrue\b", g["pvp"]) and re.search(r"\bfalse\b", g["spawn_monsters"]), g); stop(sid); start(sid); g = rules(); c.ok("also after one more restart", re.search(r"\btrue\b", g["pvp"]), g); stop(sid)
c.done()
