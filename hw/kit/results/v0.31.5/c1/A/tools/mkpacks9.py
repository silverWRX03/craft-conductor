"""1237's pack: 1.0 (26.1.2) with Lithium, Krypton, Clumps and a settings file; 1.1 (26.2) without Krypton and Clumps, and its settings file is another one. Only this pack is added to packs.json."""
import json, os
from mkpacks import P
from mkpacks2 import make, mod

A, B = "26.1.2", "26.2"; cfg = lambda v, w: {"overrides/config/cc-left.toml": f'version = {v}\nmy_switch = false\nwords = "{w}"\n'}
base = lambda mc: [mod("fabric-api", mc), mod("ferrite-core", mc), mod("lithium", mc)]
vs = [("TstLef10", "1.0", A, base(A) + [mod("krypton", A), mod("clumps", A)], cfg(1, "as in 1.0")), ("TstLef11", "1.1", B, base(B), cfg(2, "as in 1.1"))]
new = {"id": "TstPkLef", "slug": "cc-test-left", "title": "CC-Test Left Out Pack", "about": "Made by tester A.", "versions": [{"id": i, "date": f"2026-12-{10 + n:02d}T12:00:00Z", **make("cc-test-left", "CC-Test Left Out Pack", *v)} for n, (i, *v) in enumerate(vs)]}
f = P / "packs.json"; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] != new["id"]]
t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + [new], indent=1), encoding="utf-8"); os.replace(t, f)
for v, (_, n, mc, mods, _c) in zip(new["versions"], vs): print(n, mc, v["loader"], v["size"], [m["path"][5:] for m in mods])
