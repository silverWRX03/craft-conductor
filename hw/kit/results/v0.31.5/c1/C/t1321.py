"""1321: NeoForge: backups made on the command line, with and without their details, restored on the page and on the command line after an update."""
from c import *
sid = "test-1321"; c = Check(1321)
if not root(sid).exists():
    with slot("1321-make"): new("Test 1321", "neoforge", "1.21.10", 9, mods=["ferrite-core"])
local(sid); no_auto(sid)
def ferrite(): return [f for f in mods_files(sid) if "ferrite" in f.lower()]
def update(why):
    k = check(sid); say(why, "|", k["page"][:200].replace("\n", " "))
    r = apply(sid); say(r["message"])
    if status(sid)["state"] != "stopped": stop(sid)
    return r
if status(sid)["state"] != "stopped": stop(sid)
old, jar = mc(sid), ferrite(); say(old, jar); down()
for label in ("one", "two"): code, text = cli(sid, "backup", "--label", label); c.ok(f"craft-conductor backup --label {label}", code == 0 and "created" in text, text)
up(); bs = {k: next(b for b in backups(sid) if f"-{k}" in b["name"] or k in b["name"]) for k in ("one", "two")}
page = ui("await u.go(a.sid,'backups'); await page.waitForTimeout(1500); return await page.locator('table.backup-table').first().innerText()", sid=sid); say(page)
c.ok("both say which Minecraft and how many mods they hold", all(re.search(re.escape(b["name"]) + rf"\s+Minecraft {re.escape(old)} · 1 mod", page) for b in bs.values()), page)
note = bdir(sid) / (bs["two"]["name"] + ".json"); c.ok("backup two has its .tar.gz.json", note.exists(), note); note.unlink(missing_ok=True)
with slot("1321"):
    r = update("the first update"); new_mc = mc(sid); c.ok(f"updated to Minecraft {new_mc}, started and stopped", r["ok"] and new_mc != old, r); start(sid); stop(sid)
    r = rollback(sid, bs["one"]["name"]); say(r)
    dash = ui("await u.go(a.sid,'dashboard'); return await page.locator('.server-id').innerText() + ' ' + await u.text()", sid=sid); rs = rows(sid); row = next(x["text"] for x in rs if "Ferrite" in x["text"])
    c.ok(f"rolled back to one: the Dashboard says Minecraft {old}", r["ok"] and f"Minecraft {old}" in dash and new_mc not in dash.split("\n")[0], (r["message"], dash[:300]))
    c.ok("Manage Mods has the older build: " + row, ferrite() == jar and any(v in row for v in re.findall(r"\d+\.\d+\.\d+", jar[0])), (row, jar, ferrite()))
    start(sid); c.ok("and the server starts", status(sid)["state"] == "running"); stop(sid)
    r = update("again"); c.ok("updated again", r["ok"] and mc(sid) == new_mc, r)
    r = rollback(sid, bs["two"]["name"]); say(r)
    c.ok("restored from two (without its details): the message says to run an update check", r["ok"] and re.search(r"update check", r["question"] + r["message"] + " ".join(r["toasts"])), r)
    say("now", mc(sid), ferrite())
    r = update("what the check offers"); c.ok(f"what it offers goes in: {r['message']}", r["ok"], r); start(sid)
    c.ok("the server starts, and in its mods folder is one build of the mod: " + str(ferrite()), len(ferrite()) == 1, ferrite()); stop(sid)
    if mc(sid) != new_mc: update("the newest once more")
    down(); code, text = cli(sid, "restore", bs["one"]["name"], "-y"); c.ok("craft-conductor restore with backup one", code == 0 and "restored" in text, text)
    code, text = cli(sid, "status"); c.ok(f"craft-conductor status says Minecraft {old}", old in text and new_mc not in text, text)
    code, text = cli(sid, "update", "-y"); code2, text2 = cli(sid, "status"); c.ok(f"craft-conductor update brings it to {new_mc} again", code == 0 and new_mc in text2, (text[-600:], text2))
    up(); say(added(sid, "AppleSkin")); r = update("a second mod"); two = [f for f in mods_files(sid) if "appleskin" in f.lower()]; c.ok("a second mod added and installed", len(two) == 1, (r, mods_files(sid)))
    down(); code, text = cli(sid, "backup", "--label", "both"); c.ok("craft-conductor backup --label both", code == 0, text)
    up(); both = next(b["name"] for b in backups(sid) if "both" in b["name"]); r = removed(sid, "AppleSkin"); say(r["toasts"]); start(sid); stop(sid)
    c.ok("removed on the Mods page, started and stopped: its file is gone", not [f for f in mods_files(sid) if "appleskin" in f.lower()], mods_files(sid))
    down(); code, text = cli(sid, "restore", both, "-y"); lines = [l for l in text.splitlines() if two[0] in l]
    c.ok("restored that backup on the command line: one line names the file as not in the mod list: " + " / ".join(lines), code == 0 and len(lines) == 1 and "mod list" in lines[0], text)
    up(); start(sid); log = " ".join(l["text"] for l in w().get("/api/console?since=0", sid=sid)["lines"])
    c.ok("started from the panel: the file is still there and Minecraft runs with it", two[0] in mods_files(sid) and re.search(r"(?i)appleskin", log), (mods_files(sid), "in the console: " + str(bool(re.search(r"(?i)appleskin", log)))))
    k = check(sid); say(k["page"][:300]); c.ok("also after an update check", two[0] in mods_files(sid) and status(sid)["state"] == "running", mods_files(sid)); stop(sid); start(sid); c.ok("and after one more start", two[0] in mods_files(sid), mods_files(sid)); stop(sid)
c.done()
