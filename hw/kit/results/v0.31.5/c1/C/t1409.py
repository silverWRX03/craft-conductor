"""1409: a Fabric server's backup with its details restored on a new Vanilla, Paper and NeoForge server, and on a Fabric one."""
from c import *
import shutil
c = Check(1409); base = "test-1409"; BLOCK = "mcwbridges:oak_log_bridge_middle"
def make(name, loader, nth, **k):
    sid = name.lower().replace(" ", "-")
    if not root(sid).exists():
        with slot("1409-make"): sid = new(name, loader, "1.21.11", nth, really=True, **k)
    local(sid); return sid
base = make("Test 1409", "fabric", 10, mods=["macaws-bridges", "lithium"]);
have = [b for b in backups(base) if "blocks" in b["name"]]
if not have:
    with slot("1409"):
        start(base); time.sleep(3); place(base, 6, 160, 6, BLOCK); place(base, 7, 160, 6, "minecraft:gold_block"); save(base); stop(base)
    b = backup_now(base, "blocks"); say(b["message"]); name = b["backup"]["name"]
else: name = have[0]["name"]
files = [bdir(base) / name, bdir(base) / (name + ".json")]; fabric_mods, fabric_list = mods_files(base), listed(base); say(fabric_list, fabric_mods)
c.ok("the Fabric server has one of the mod's own blocks in its world", block(sdir(base) / "world", 6, 160, 6) == BLOCK, block(sdir(base) / "world", 6, 160, 6))
def bring(sid):
    bdir(sid).mkdir(exist_ok=True)
    for f in files: shutil.copy2(f, bdir(sid) / f.name)
def right(sid, how, type_):
    hub = next(x for x in w().get("/api/hub")["servers"] if x["id"] == sid); page = ui("await u.go(null,'servers'); return await u.text()"); rs = rows(sid); text = " ".join(x["text"] for x in rs)
    card = page[page.find(hub["name"]):][:300]
    c.ok(f"{how}: the server list says Fabric", re.search("fabric", card, re.I) and hub.get("loader", "fabric") == "fabric", card)
    c.ok(f"{how}: the Mods page has both mods at once", "Bridges" in text and "Lithium" in text and listed(sid) == fabric_list, text)
    r = set_page(sid, what={"adv:View distance": 7}); far = prop(sid, "view-distance"); c.ok(f"{how}: saving a setting works", any("Settings saved" in t for t in r) and far == "7", (r, far))
    local(sid)
    with slot("1409"):
        r = ui("await u.go(a.sid,'dashboard'); return await u.start()", sid=sid, timeout=1000); say(r["toasts"])
        c.ok(f"{how}: Start starts it on Fabric with the blocks still there", r["state"] == "running" and block_is(sid, 6, 160, 6, BLOCK) and block_is(sid, 7, 160, 6, "minecraft:gold_block"), r)
        stop(sid)
    acts = json.dumps(activity(sid), ensure_ascii=False)
    c.ok(f"{how}: nothing was taken off or updated first", mods_files(sid) == fabric_mods and listed(sid) == fabric_list and mc(sid) == "1.21.11", (mods_files(sid), listed(sid), acts[-600:]))
TYPES = (("Vanilla", "vanilla", 11, {}), ("Paper", "paper", 12, {}), ("NeoForge", "neoforge", 13, {}))
with slot("1409-all"):  # (all of them set up in one go)
    for n, l in [(f"Test 1409 {x[0]}", x[1]) for x in TYPES] + [("Test 1409 no updates", "vanilla"), ("Test 1409 command", "vanilla"), ("Test 1409 Fabric", "fabric")]: make(n, l, 0)
for label, loader, nth, k in TYPES:
    sid = make(f"Test 1409 {label}", loader, nth, **k); bring(sid)
    r = rollback(sid, name); say(r["question"], "=>", r["message"])
    c.ok(f"{label}: the question says that the type changes from {label} to Fabric", f"The server's type changes from {label} to Fabric" in r["question"], r["question"])
    c.ok(f"{label}: it ends with rolled back to, and no error", r["ok"] and "rolled back to" in r["message"].lower() and not any(t.startswith("⚠") for t in r["toasts"]), r)
    right(sid, label, loader); delete(sid)
sid = make("Test 1409 no updates", "vanilla", 11); no_auto(sid); bring(sid)
r = rollback(sid, name); say(r["message"]); c.ok("Vanilla with automatic updates off: rolled back too", r["ok"] and "rolled back to" in r["message"].lower() and "from Vanilla to Fabric" in r["question"], r); right(sid, "automatic updates off", "vanilla"); delete(sid)
sid = make("Test 1409 command", "vanilla", 11); bring(sid); down()
code, text = cli(sid, "restore", name, "-y"); up(); c.ok("craft-conductor restore with the panel closed", code == 0 and "from Vanilla to Fabric" in text and "rolled back to" in text.lower(), text); right(sid, "command line", "vanilla"); delete(sid)
sid = make("Test 1409 Fabric", "fabric", 11); bring(sid)
q = question(sid, name)["question"]; say(q); c.ok("in a new Fabric server the same backup's question says nothing of a type", "type" not in q, q); delete(sid)
c.done()
