"""Put into the server's folder after a roll back was cut off: it stays (used by t1384.py and t1384s.py)."""
from c import *
from c import _re
def since(c, sid, name, tag=""):
    """What's put into the server's folder after the cut, the program still closed: there afterwards, or in the folder that the message names (its own is undone)."""
    before = fingerprint(sdir(sid), OWN); hit = cut_when_swapped(sid, name); c.ok(f"{tag}ended when the folders were swapped and the roll back wasn't done yet", hit, f"hit: {hit}")
    if not hit: return
    put = {"world/put in since.txt": "in the world", "world-since/level.txt": "a folder of its own", "mods/since.jar": "a mod", "world/datapacks/since/pack.mcmeta": "a data pack"}
    for rel, words in put.items(): (sdir(sid) / rel).parent.mkdir(parents=True, exist_ok=True); (sdir(sid) / rel).write_text(words, encoding="utf-8")
    up(); text = said_at_opening(sid); say("said:", text[:900]); named = [Path(x) for x in dict.fromkeys(_re.findall(r"[A-Z]:\\\S*?server\.restoring-\d{8}-\d{6}", text))]; places = [sdir(sid), *(p / "server" for p in named)]
    where = {rel: [str(p.relative_to(root(sid))) for p in places if (p / rel).is_file() and (p / rel).read_text(encoding="utf-8") == words] for rel, words in put.items()}; beside = sorted(x.name for x in root(sid).iterdir() if x.name.startswith("server")); say("where they are:", where, "| beside the server:", beside)
    c.ok(f"{tag}a message says that the roll back was interrupted and all was put back as it was before it", "interrupted" in text and "put back as it was before it" in text, text[:600])
    c.ok(f"{tag}what was put into the world since is still in the server's folder, or in the folder that the message names", where["world/put in since.txt"] and where["world-since/level.txt"], f"{where}; beside the server: {beside}; said: {text[:500]}")
    now = fingerprint(sdir(sid), OWN); other = [x for x in differ(before, now) if x not in put]; c.ok(f"{tag}the rest of the server's folder is as it was before the roll back", not other, f"other than before: {other[:8]}")
    say("a mod and a data pack put in since:", where["mods/since.jar"] or "GONE", where["world/datapacks/since/pack.mcmeta"] or "GONE")
OWN = ("logs", "session.lock")
