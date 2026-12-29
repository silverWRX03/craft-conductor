"""Does Check itself notice what it should? (No panel needed; writes to a file of its own.)"""
import c as lib
from c import *
lines = []; lib.result = lambda *a, **k: lines.append((a, k))
W = sdir("test-1316") / "world" if (sdir("test-1316") / "world").exists() else root("test-1316") / "server.restoring" / "server" / "world"
c = Check(0); r = {"ok": True, "message": Page("Rolled back to X"), "toasts": []}
c.ok("a message", r["ok"] and "rolled BACK to" in r["message"], r)
c.ok("a block", block(W, 3, 160, 3) == "minecraft:emerald_block")
c.ok("always true, must be flagged", True, "x")
c.ok("or-ed with something true, must be flagged", "a" in "abc" or r["ok"], r)
c.ok("a list", all(x in ["a", "b"] for x in ["a"]) and not differ({"a": 1}, {"a": 1}), ["a"])
c.ok("wrong one", block(W, 3, 160, 3) == "minecraft:stone")
alive_ = 5 == 5; c.ok("a plain yes or no", alive_, alive_)
c.done(how="offline"); print(json.dumps(lines, ensure_ascii=False, indent=1)[:3500])
try: Check(1).done(); print("BAD: a line without checks")
except SystemExit as e: print("refused:", e)
