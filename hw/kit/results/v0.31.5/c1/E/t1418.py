"""1418: fourteen servers joined before, some with an address where nothing answers: each gets an answer within about a minute."""
from elib import *
import base64
if __name__ == "__main__":
    t = Test(1418); w = kit.session(T); fr = Friend("t1418"); b = Browser()
    try:
        for sid in ("test-1413", "test-1440"): fr.join(invite(w, sid)); fr.open(b); fr.add(b); fr.quit()
        f = fr.mc / "craft-conductor" / "invites.json"; real = json.loads(f.read_text(encoding="utf-8"))
        old = next(x for x in real if x["name"] == "Test 1440"); old["digest"] = "2:" + "0" * 20 + ":"  # (as set up before the server changed)

        def dead(n):
            # nothing answers: a port nobody listens on, addresses kept for documentation (never answered), a name that isn't there
            host, port = [("127.0.0.1", 9), ("192.0.2.%d" % n, 8766), ("198.51.100.%d" % n, 8766), ("no-such-server-%d.invalid" % n, 8766)][n % 4]
            raw = f"{host}|{port}|{'a' * 20}{n:04d}|{'b' * 43}"
            return {"name": f"Gone {n}", "code": "craft-conductor-" + base64.urlsafe_b64encode(raw.encode()).decode().rstrip("="), "at": time.time() - n, "digest": "2:" + "1" * 20 + ":"}
        items = [dead(n) for n in range(1, 13)]; items.insert(4, real[0]); items.append(real[1])
        f.write_text(json.dumps(items, indent=2), encoding="utf-8")
        fr.join(); t0 = time.time(); fr.open(b); st = fr.joined(b, wait_s=150); took = time.time() - t0; b.shot("1418", full=True)
        t.eq("servers listed", len(st), 14)
        t.ok("each says how it stands", lambda v: all(re.match(r"up to date|changed: update|can't reach it right now", x[1] or "") for x in v), st)
        t.ok("seconds until none said checking", lambda v: v < 75, round(took))
        said = dict((x[0], x[1]) for x in st); t.ok("the two real ones", lambda v: v[0] == "up to date" and v[1].startswith("changed"), [said["Test 1413"], said["Test 1440"]])
        t.eq("the twelve where nothing answers", sorted({v for k, v in said.items() if k.startswith("Gone")}), ["can't reach it right now"])
        t.done("t1418.py, 1418.png")
    finally: b.close(); fr.quit()
