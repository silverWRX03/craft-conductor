import sys, c
for s in sys.argv[1:]:
    r = c.w().get("/api/backups/cloud?list=fresh", sid=s); c.say(s, [(b["name"], b["size"], b["own"]) for b in r.get("backups", [])], r.get("error"), r.get("problem"), {k: v.get("state") for k, v in r["copies"].items()})
