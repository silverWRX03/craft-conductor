"""1303: a modpack's update that brings a port (Server Essentials (Fabric) 1.0.8: 59990) that another server here uses, or nobody."""
from c import *
c = Check(1303); PACK = "uMz0cxHQ"; WANTS = 59990
def make(name, nth, **k):
    sid = name.lower().replace(" ", "-")
    if not root(sid).exists():
        with slot("1303-make"): sid = new(name, k.pop("loader", "fabric"), k.pop("mc", "1.21.4"), nth, **k)
    local(sid); no_auto(sid); return sid
other = make("Test 1303 other", 15, loader="vanilla", mc="1.21.11"); a = make("Test 1303 pack", 16, modpack_version=PACK, modpack_name="Server Essentials (Fabric)"); b = make("Test 1303 nobackup", 17, modpack_version=PACK, modpack_name="Server Essentials (Fabric)")
# (the pack's server first: its set-up gave it the pack's port, and the other one can't have that before it's free)
mine = kit.T["C"][3] + 18; say(set_page(a, what={"Port players connect to": mine})); say(set_page(other, what={"Port players connect to": WANTS}))
c.ok(f"the other server is on {WANTS}, the pack's server on a port of its own, {mine}", prop(other, "server-port") == str(WANTS) and prop(a, "server-port") == str(mine), (prop(other, "server-port"), prop(a, "server-port")))
for x in backups(b): (bdir(b) / x["name"]).unlink(); (bdir(b) / (x["name"] + ".json")).unlink(missing_ok=True)
bk = backup_now(a, "own-port")["backup"]["name"]
def port_page(sid): return ui("await u.go(a.sid,'settings'); await page.waitForTimeout(800); return await page.locator('#main form label', { hasText: 'Port players connect to' }).locator('input').inputValue()", sid=sid)
def update(sid):
    (sdir(sid) / "server.properties").unlink()
    with slot("1303"):
        r = ui("await u.go(a.sid,'updates'); return await u.packUpdate('1.0.8')", sid=sid, timeout=1800); say(r)
        if status(sid)["state"] != "stopped": stop(sid)
    acts = json.dumps(activity(sid), ensure_ascii=False); return r, "\n".join(r["bell"]), acts
r, bell, acts = update(a); line = f"Port: the modpack wants {WANTS}, which is already used here, so yours stays: {mine}"
c.ok("the pack was updated", r["ok"], r)
c.ok("the result, whole in the bell, says: " + line, line in bell, bell); c.ok("and Activity too", line in acts, re.findall(r"Port: [^\"]*", acts))
shown = port_page(a); c.ok("Settings shows the port from before", shown == str(mine), shown)
local(a)
with slot("1303", 2):
    start(a); start(other); both = status(a)["state"], status(other)["state"]; c.ok("both servers run at the same time", both == ("running", "running"), both); stop(a); stop(other)
r, bell, acts = update(b); m = re.search(rf"Port: the modpack wants {WANTS}, which is already used here, so (.*)", bell); got = prop(b, "server-port"); theirs = [prop(x, "server-port") for x in (a, other)]; say(m and m[0], got, "the others:", theirs)
c.ok("a server without a backup: it says that it gets a free one, and names it: " + (m[0] if m else "-"), r["ok"] and m and "free" in m[1] and got in m[1] and got not in theirs, (r["message"], bell, got, theirs)); c.ok("Activity says it too", m and m[0].strip() in acts, re.findall(r"Port: [^\"]*", acts))
r = rollback(a, bk); say(r["message"]); say(set_page(other, what={"Port players connect to": kit.T["C"][3] + 19}))
r, bell, acts = update(a); shown = port_page(a); c.ok("a port that nobody uses here is the modpack's: ", r["ok"] and f"Port: the modpack sets {WANTS}" in bell and f"Port: the modpack sets {WANTS}" in acts and shown == str(WANTS), (bell, shown))
c.done()
for x in (a, b, other): c.bad or delete(x)
