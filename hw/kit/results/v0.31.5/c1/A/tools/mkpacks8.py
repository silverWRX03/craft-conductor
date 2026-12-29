"""1336's pack made again: Lucky Blocks and Fast IP Ping, whose files Modrinth lists for 26.1.x only (TT20's file is listed for 26.2 too since December). Only this pack changes in packs.json."""
import json, os
from mkpacks import P
from mkpacks2 import make, mod

A, B = "26.1.2", "26.2"; base = lambda mc: [mod("fabric-api", mc), mod("ferrite-core", mc)]; same = [mod("luckyblocks", A), mod("fast-ip-ping", A, "players")]
f = P / "packs.json"; packs = json.loads(f.read_text(encoding="utf-8")); p = next(x for x in packs if x["id"] == "TstPkSam")
p["versions"] = [{**old, **make(p["slug"], p["title"], n, mc, base(mc) + same, {})} for old, n, mc in zip(p["versions"], ("1.0", "1.1"), (A, B))]
t = f.with_suffix(".tmp"); t.write_text(json.dumps(packs, indent=1), encoding="utf-8"); os.replace(t, f); print([(v["id"], v["number"], v["minecraft"], v["date"]) for v in p["versions"]], [x["path"] for x in same])
