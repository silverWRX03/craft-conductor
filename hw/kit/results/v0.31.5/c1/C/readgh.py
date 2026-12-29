"""python readgh.py <run or 'here'> [id ...]: each test's words beside what its checks read."""
import json, glob, sys
R = "E:/craft-conductor/"; cat = json.load(open(R + "wt-fix0315/testing/catalog.json", encoding="utf-8")); T = {}
def walk(x):
    if isinstance(x, dict):
        if "id" in x and "step" in x: T[str(x["id"])] = x["step"]
        for v in x.values(): walk(v)
    elif isinstance(x, list):
        for v in x: walk(v)
walk(cat); want = set(sys.argv[2:])
for f in sorted(glob.glob(R + "results/v0.31.5/" + ("c1/C" if sys.argv[1] == "here" else f"gh/{sys.argv[1]}/kit-C-*") + "/practice/results.jsonl")):
    rows = [json.loads(l) for l in open(f, encoding="utf-8")]
    if sys.argv[1] == "here": rows = [x for x in rows if x["exe"] == "63c31bc3"]
    for x in rows:
        i = str(x["id"])
        if want and i not in want: continue
        print("=====", f.replace("\\", "/").split("/")[-3], i, x["status"], x["exe"], "can't fail:", x.get("cant_fail"), "| not seen:", x.get("not_seen")); print("TEST:", T.get(i.split("-")[0])); print("HOW:", str(x.get("how"))[:400])
        for c in x["checks"]: print("  ", "ok " if c["ok"] else "BAD", c["check"][:240], "||", c["read"][:260])
