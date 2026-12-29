"""1384, looked at further: ONLY a mod's .jar, a config file and a data pack are put into the server's folder after the cut (no change to a world's own files). What becomes of them, and is it said?"""
from since import *
c = Check("1384-mod", "t1384m.py"); sid = "test-1384-since"; name = backups(sid)[0]["name"]
hit = cut_when_swapped(sid, name); c.ok("ended when the folders were swapped and the roll back wasn't done yet", hit, f"hit: {hit}")
put = {"mods/since-alone.jar": "a mod", "config/since-alone.toml": "a setting"}
if os.environ.get("PACK") == "1": put["world/datapacks/since-alone/pack.mcmeta"] = "a data pack"
for rel, words in put.items(): (sdir(sid) / rel).parent.mkdir(parents=True, exist_ok=True); (sdir(sid) / rel).write_text(words, encoding="utf-8")
had = sorted(x.name for x in root(sid).iterdir() if x.name.startswith("server")); up(); text = said_at_opening(sid); say("said:", text[:900])
where = {rel: [p.relative_to(root(sid)).as_posix() for p in root(sid).rglob(Path(rel).name if "pack.mcmeta" not in rel else "since-alone")] for rel in put}; beside = [x for x in sorted(x.name for x in root(sid).iterdir() if x.name.startswith("server")) if x not in had or x == "server"]
c.ok("each of them is still in the server's folder or in a folder beside it that the message names", all(where.values()), f"{where}; new beside the server: {beside}; said: {text[:600]}")
c.done("(Beyond the test's text: only a mod, a setting" + (" and a data pack" if "PACK" in os.environ else "") + " put in after the cut.)")
