"""1271: craft-conductor.lock.json held open again and again by a program: an update, a mod added and one removed all work."""
from c import *
sid = "test-1271"; c = Check(1271)
if not root(sid).exists():
    with slot("1271-make"): new("Test 1271", "fabric", "1.21.10", 2, mods=["ferrite-core", "lithium"])
local(sid); no_auto(sid)
say(listed(sid), mc(sid)); b = backup_now(sid, "before"); say(b["backup"]["name"])  # (1385 rolls back to it)
SNIP = r'''while ($true) { $f = [IO.File]::Open("$pwd\craft-conductor.lock.json", 'Open', 'Read', 'Read'); Start-Sleep -Milliseconds 100; $f.Close(); Start-Sleep -Milliseconds 200 }'''
since = (OUT / 'panel.out').stat().st_size
p = subprocess.Popen(["powershell", "-NoProfile", "-Command", SNIP], cwd=root(sid), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, creationflags=NW)
try:
    k = check(sid); target = re.search(r"→ ([\d.]+)", k["page"])[1]; say(k["message"], "|", k["page"][:300])
    old = listed(sid), mc(sid)
    with slot("1271"):
        r = apply(sid); say(r)
        s = status(sid); say(s["state"])
        c.ok(f"the update works: {r['message']}", r["ok"] and mc(sid) == target, r)
        if s["state"] != "stopped": stop(sid)
    c.ok(f"and stays (Minecraft {old[1]} to {mc(sid)}, mods too)", mc(sid) == target and all(listed(sid)[k] != v for k, v in old[0].items() if k in ("Lithium", "FerriteCore")), (old, listed(sid)))
    r = added(sid, "AppleSkin"); say(r)
    rs = rows(sid); c.ok("a mod added on the Mods page: " + " / ".join(r["toasts"]).replace("\n", " "), any("AppleSkin" in x["text"] for x in rs) and not any("⚠" in t for t in r["toasts"]), (r, rs))
    r = removed(sid, "AppleSkin"); say(r)
    c.ok("and removed again: " + " / ".join(r["toasts"]).replace("\n", " "), not any("AppleSkin" in x["text"] for x in rows(sid)) and not any("⚠" in t for t in r["toasts"]) and any("Removed AppleSkin" in t for t in r["toasts"]), (r["toasts"], [x["text"] for x in rows(sid)]))
    say("OBSERVED the open list right after:", [x["text"] for x in r["rows"] if "AppleSkin" in x["text"]])
    alive = p.poll() is None; c.ok("the other program went on holding the file all the while", alive, f"still running: {alive}")
finally:
    p.kill()
log = (OUT / "panel.out").read_bytes()[since:].decode("utf-8", "replace")
said = json.dumps(activity(sid), ensure_ascii=False)
c.ok('nothing says "Access is denied" (page, Activity, the program\'s own output)', not re.search("access is denied|WinError 5\\b", said + log, re.I), re.findall(r".*(?:ccess is denied|WinError 5\b).*", said + log)[:3])
c.done()
