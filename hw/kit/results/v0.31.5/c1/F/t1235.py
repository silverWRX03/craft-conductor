"""1235: an invite link made for 1 day that really runs out.   python t1235.py make   (the link, the join, and all that needs no waiting)
python t1235.py check   (a day later: after the time it prints; panel F has to run). The two servers stay stopped; friends' computers: friends\\t1235a (the day), t1235b (the rest).
A second link beside the first, with its own server and friends (t1235c, t1235d): python t1235.py make second, python t1235.py check second."""
from packlib import *
MODE, SECOND = sys.argv[1], sys.argv[2:] == ["second"]; assert SECOND or not sys.argv[2:]
SHORT, OTHER, DAY, REST, NOTE = ("Test 1235 day two", "Test 1235 other", "t1235c", "t1235d", "t1235second") if SECOND else ("Test 1235 day", "Test 1235 other", "t1235a", "t1235b", "t1235"); w = kit.session(T); b = Browser()
def friend(tag, fresh): return Friend(tag, fresh=fresh)
def link(sid, days):
    c = w.get("/api/client", sid=sid)
    if not c.get("enabled"): w.post("/api/client", {"enabled": True}, sid=sid)
    return w.post("/api/client/new-link", {"days": days}, sid=sid)["links"]["local"]
def says(fr, name):
    """The friend opens Craft Conductor: what Servers you've joined says about the server."""
    fr.quit(); fr.join(); fr.open(b); return dict(map(tuple, fr.joined(b))).get(name)
def sharing(on, *but):
    """Friends' downloads of every other server on this panel: off for a moment (or on again)."""
    had = []
    for s in w.get("/api/hub")["servers"]:
        if s["id"] in but: continue
        if w.get("/api/client", sid=s["id"]).get("enabled") != on: had.append(s["id"]); w.post("/api/client", {"enabled": on}, sid=s["id"])
    return had
if MODE == "make":
    t = Test(1235); a = o = None
    try:
        day, other = (server(w, n, minecraft="26.1.2") for n in (SHORT, OTHER)); a, o = friend(DAY, True), friend(REST, True)
        a.join(link(day, 1)); until = w.get("/api/client", sid=day)["expires"]; a.open(b); r = a.add(b); t.eq("joined from a link made for 1 day", r["ends"], [["Prism Launcher", "ready"]])
        t.eq("opened once more: the list says", says(a, SHORT), "up to date"); t.ok("the link ends in (hours)", lambda v: 23.5 < v <= 24, round((until - time.time()) / 3600, 2)); a.quit()
        # what needs no waiting, with the other server and the other friend
        o.join(link(other, 1)); o.open(b); o.add(b); t.eq("the other server: the list says", says(o, OTHER), "up to date"); old = link(other, 3); said = says(o, OTHER)
        t.ok("New links pressed meanwhile: the old one says", lambda v: "the server doesn't recognise this invite any more" in v, said); o.quit()
        o.join(old); o.open(b); o.add(b); o.quit(); kit.down(T); t.eq("the owner's Craft Conductor off and a link that works: it says", says(o, OTHER), "can't reach it right now"); kit.up(T); w = kit.session(T)
        t.eq("on again:", says(o, OTHER), "up to date"); keep(**{NOTE: {"until": until, "good": t.good, "bad": t.bad, "exe": SHA}}); say("check it after", time.strftime("%m-%d %H:%M", time.localtime(until + 60)), "with: python t1235.py check" + (" second" if SECOND else "")); t.unseen("the day is over: do it with python t1235.py check" + (" second" if SECOND else "") + " after " + time.strftime("%m-%d %H:%M", time.localtime(until + 60))); t.done()
    finally:
        b.close()
        for f in (a, o):
            if f: f.quit()
        if not (kit.pid(T) and kit.alive(kit.pid(T))): kit.up(T)
else:
    k = next(d[NOTE] for d in (json.loads(f.read_text(encoding="utf-8")) for f in (KEEP, BASE / "keep-practice.json") if f.exists()) if NOTE in d)  # (the link may have been made in the practice phase)
    t = Test(1235); t.good += [x + f" (done with the link, {k['exe']})" for x in k["good"]]; t.bad += k["bad"]
    if time.time() < k["until"]: sys.exit("not yet: the link works until " + time.strftime("%m-%d %H:%M", time.localtime(k["until"])))
    a = friend(DAY, False); day = server(w, SHORT); had = []
    try:
        had = sharing(False, day); time.sleep(3); alone = says(a, SHORT); t.ok("the day is over, nothing else shared: the list says", lambda v: "your link has probably run out: ask the server's owner for a new one" in v and "right now" not in v, alone); b.shot(NOTE + "-alone")
        for s in had: w.post("/api/client", {"enabled": True}, sid=s)
        had = []; time.sleep(3); both = says(a, SHORT); t.ok("another server is shared: the list says", lambda v: "this invite has expired" in v and "right now" not in v, both); b.shot(NOTE + "-other")
        link(day, 3); t.ok("New links pressed: the old one says", lambda v: "the server doesn't recognise this invite any more" in v, says(a, SHORT)); t.done()
    finally:
        for s in had: w.post("/api/client", {"enabled": True}, sid=s)
        b.close(); a.quit()
