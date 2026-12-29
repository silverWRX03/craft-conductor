"""1384, the last part alone, on a small server: what's put into the server's folder after the cut stays."""
from since import *
c = Check("1384-since", "t1384s.py"); sid = "test-1384-since"
if sid not in ids(): new("Test 1384 since", "vanilla", "latest", 34)
local(sid); no_auto(sid); name = backup_now(sid, "small")["backup"]["name"]; (sdir(sid) / "world" / "after the backup.txt").write_text("this is there before the roll back", encoding="utf-8")
since(c, sid, name); c.done("(The part of 1384 about what was put in since, on a small server.)")
