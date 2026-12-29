"""1243: what a person chose under Notify this device about stays theirs: after Turn off and on, and when someone else signs in there."""
from flib import *
t = Test(1243); w = kit.session(T); no_devices(w); d = Devices(); sid = "test-1410"; KEPT = ["A friend asks to join, or was let in", "A backup doesn't look right"]
ticked = lambda n: [k for k, on in d.choices(n).items() if on]
try:
    with network(w, "1243: an invite link for a person") as r: invite_person(w, r, "Vera 1243", "vera1243", {sid: caps(w, "Viewer")})
    d.open("t1243", fresh=True); d.goto("t1243"); d.signin("t1243", password()); d.settings("t1243", d.NOTIFY); d.turn_on("t1243"); usual = d.choices("t1243")
    d.choose("t1243", KEPT); d.settings("t1243", d.NOTIFY)
    t.eq("ticked after unticking all but two (page opened again)", ticked("t1243"), KEPT); d.shot("1243-two", "t1243")
    d.turn_off("t1243"); d.settings("t1243", d.NOTIFY); t.eq("after Turn off and a reload it's on", d.is_on("t1243"), False)
    d.turn_on("t1243"); t.eq("Turn on notifications here pressed: ticked", ticked("t1243"), KEPT)
    d.signout("t1243"); d.goto("t1243"); d.signin("t1243", secret("vera1243"), "vera1243"); d.settings("t1243", d.NOTIFY)
    t.eq("signed in as the invited person: notifications are on without pressing anything", d.is_on("t1243", 4), True)
    first = [k for k, on in usual.items() if on]; t.eq("their choices are the usual ones (as on this device before anything was unticked), not the owner's", ticked("t1243"), first); t.ok("the usual ones aren't the owner's two", lambda v: len(v) > 2 and v[0].startswith("A server crashed"), first); d.shot("1243-person", "t1243")
    t.eq("whose device it is now", [x[1].split(":")[0] for x in push_list(w)], ["user"])
    d.signout("t1243"); d.goto("t1243"); d.signin("t1243", password()); d.settings("t1243", d.NOTIFY)
    t.eq("signed in as the owner again: on", d.is_on("t1243", 4), True); t.eq("the owner's own two are back", ticked("t1243"), KEPT)
    t.eq("errors on the pages", d.js("return S.errors", None, None), []); d.turn_off("t1243"); t.done()
finally:
    d.close()
    for p in w.get("/api/hub/users")["people"]:
        if p["name"] == "Vera 1243": w.post("/api/hub/users/remove", {"id": p["id"]})
