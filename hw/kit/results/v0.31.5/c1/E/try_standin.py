"""The stand-in for Modrinth by itself: ours is answered here, the rest passes through, and only its own CA is trusted for the two names."""
import json, os, ssl, subprocess, sys, time, urllib.request
from pathlib import Path
B = Path(__file__).parent; D = B / "friends" / "standin-try"; P = 30153
(D / "standin.pid").unlink(missing_ok=True)
(D / "project.json").write_text(json.dumps({"id": "E1416pck", "slug": "capitals-e1416", "title": "Capitals"})); (D / "versions.json").write_text(json.dumps([{"id": "E1416v01", "date_published": "2026-01-01T00:00:00Z"}])); (D / "a.mrpack").write_bytes(b"x" * 1000)
p = subprocess.Popen([sys.executable, str(B / "tools" / "standin.py"), str(P), str(D)], creationflags=0x08000000 | 0x4000, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=open(D / "err.txt", "wb"))
try:
    end = time.time() + 20
    while not (D / "standin.pid").exists() and time.time() < end: time.sleep(0.2)
    o = urllib.request.build_opener(urllib.request.ProxyHandler({"https": f"http://127.0.0.1:{P}"}), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(B / "tools" / "ca" / "ca.pem"))))
    get = lambda u: o.open(urllib.request.Request(u, headers={"User-Agent": "cc-test"}), timeout=30)
    for u in ("https://api.modrinth.com/v2/project/E1416pck", "https://api.modrinth.com/v2/project/E1416pck/version", "https://api.modrinth.com/v2/version/E1416v01", "https://cdn.modrinth.com/data/E1416pck/versions/E1416v01/a.mrpack", "https://api.modrinth.com/v2/project/ferrite-core"):
        with get(u) as r: d = r.read(); print(r.status, len(d), d[:60])
    try: get("https://meta.fabricmc.net/v2/versions/loader/26.1.2").read(); print("fabric: ok")
    except Exception as e: print("fabric:", e)
finally: p.terminate(); p.wait(10); print((D / "err.txt").read_text()[-600:]); print((D / "standin.log").read_text()[-900:])
