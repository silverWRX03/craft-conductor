import sys, c, time
for path in ("?list=1", "?list=fresh"):
    r = c.w().get("/api/backups/cloud" + path, sid=sys.argv[1]); c.say(path, [b["name"][-9:] for b in r.get("backups", [])], r.get("error"))
