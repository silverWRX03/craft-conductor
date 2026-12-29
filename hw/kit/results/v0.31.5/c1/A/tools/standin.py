"""Tester A's own proxy on 127.0.0.1 for the panel only (HTTPS_PROXY in the panel's environment; nothing of the PC changes).

It does two things, told by state.json beside it (read at every connection):
  offline      true: every connection from the panel is refused ("the internet is off"); or a list of host name parts
  slow         {"host part": bytes per second}: that host's downloads trickle
  all          bytes per second for everything together (a slow line: every connection shares it)
  delay        {"path part": seconds}: a stand-in pack's answer waits
  cut          {part of a host name: bytes}: its connections are closed in the middle after so many bytes, as a site does that gives up on a slow line
  stall        true: nothing moves any more, on open connections and new ones, and nobody is told (a network cable pulled)
and it adds packs that tester A made (packs/packs.json) to Modrinth: only their own addresses are answered here, everything else
on api.modrinth.com and cdn.modrinth.com goes to the real Modrinth. Other sites are passed through untouched (a plain tunnel).
    python standin.py serve | cert     (cert: a throwaway certificate authority, used by the panel through SSL_CERT_FILE only)"""
import http.client, json, os, re, select, socket, ssl, subprocess, sys, threading, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE, PACKS, CERTS, PORT = HERE / "state.json", HERE.parent / "packs", HERE / "certs", 30112
MINE = ("api.modrinth.com", "cdn.modrinth.com")
NW = 0x08000000


def state():
    for _ in range(5):
        try: return json.loads(STATE.read_text(encoding="utf-8"))
        except FileNotFoundError: return {}
        except (OSError, ValueError): time.sleep(0.05)
    return {}


def packs():
    try: return json.loads((PACKS / "packs.json").read_text(encoding="utf-8"))
    except OSError: return []


def cert():
    CERTS.mkdir(exist_ok=True)
    def o(*a): subprocess.run(["openssl", *a], cwd=CERTS, check=True, capture_output=True, creationflags=NW, env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    o("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-days", "30", "-subj", "/CN=tester A throwaway",
      "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    o("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "site.key", "-out", "site.csr", "-subj", "/CN=api.modrinth.com")
    (CERTS / "ext.txt").write_text("subjectAltName=" + ",".join("DNS:" + h for h in MINE) + "\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n"
                                   "authorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n")
    o("x509", "-req", "-in", "site.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-out", "site.pem", "-days", "30", "-extfile", "ext.txt")


def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)


def is_off(host, s):
    off = s.get("offline")
    return off is True or (isinstance(off, list) and any(x in host for x in off))


def version(p, v):
    f = v["file"]
    return {"id": v["id"], "project_id": p["id"], "author_id": "TestrAAA", "featured": False, "name": v.get("name") or v["number"], "version_number": v["number"],
            "changelog": v.get("changelog", ""), "date_published": v["date"], "downloads": 1, "version_type": "release", "status": "listed",
            "files": [{"hashes": {"sha1": v["sha1"], "sha512": v["sha512"]}, "url": f"https://cdn.modrinth.com/data/{p['id']}/versions/{v['id']}/{urllib.parse.quote(f)}",
                       "filename": f, "primary": True, "size": v["size"], "file_type": None}],
            "dependencies": [{"version_id": None, "project_id": d, "file_name": None, "dependency_type": "required"} for d in v.get("needs", [])],
            "game_versions": [v["minecraft"]], "loaders": [v["loader"]]}


def project(p):
    vs = p["versions"]
    return {"id": p["id"], "slug": p["slug"], "project_type": p.get("type", "modpack"), "team": "TestrAAA", "title": p["title"], "description": p["about"], "body": p["about"],
            "published": vs[0]["date"], "updated": vs[-1]["date"], "status": "approved", "license": {"id": "MIT", "name": "MIT", "url": None}, "client_side": "optional",
            "server_side": "required", "downloads": 1, "followers": 0, "categories": [], "additional_categories": [], "game_versions": sorted({v["minecraft"] for v in vs}),
            "loaders": sorted({v["loader"] for v in vs}), "versions": [v["id"] for v in vs], "icon_url": None, "issues_url": None, "source_url": None, "wiki_url": None,
            "discord_url": None, "donation_urls": [], "gallery": []}


def hit(p):
    v = p["versions"][-1]
    return {"project_id": p["id"], "project_type": p.get("type", "modpack"), "slug": p["slug"], "author": "tester-a", "title": p["title"], "description": p["about"], "categories": [v["loader"]],
            "display_categories": [], "versions": [v["minecraft"]], "downloads": 1, "follows": 0, "icon_url": "", "date_created": v["date"], "date_modified": v["date"],
            "latest_version": v["id"], "license": "MIT", "client_side": "optional", "server_side": "required", "gallery": []}


def ours(host, method, path):
    """The answer for one of tester A's packs, or None: (kind, body or file)."""
    u = urllib.parse.urlsplit(path); q = dict(urllib.parse.parse_qsl(u.query)); ps = packs(); parts = u.path.strip("/").split("/")
    if host.startswith("cdn"):
        if len(parts) == 5 and parts[0] == "data":
            for p in ps:
                for v in p["versions"]:
                    if (p["id"], v["id"]) == (parts[1], parts[3]): return "file", PACKS / v["file"]
        return None
    kind = "modpack" if "project_type:modpack" in q.get("facets", "") else "mod" if "project_type:mod" in q.get("facets", "") else ""
    if parts[:2] == ["v2", "search"] and "cc-test" in q.get("query", "").lower() and kind:
        want = q["query"].lower().replace("cc-test", "").strip()
        hits = [hit(p) for p in ps if (want in p["title"].lower() or want == p["slug"]) and p.get("type", "modpack") == kind]
        return "json", {"hits": hits, "offset": 0, "limit": 20, "total_hits": len(hits)}
    if len(parts) >= 3 and parts[1] == "project":
        p = next((p for p in ps if parts[2] in (p["id"], p["slug"])), None)
        if p: return "json", project(p) if len(parts) == 3 else [version(p, v) for v in reversed(p["versions"])] if parts[3] == "version" else []
    if len(parts) == 3 and parts[1] == "version":
        return next((("json", version(p, v)) for p in ps for v in p["versions"] if v["id"] == parts[2]), None)
    return None


STALL = [0.0, False, 0]
LINE, NEXT = threading.Lock(), [0.0]


def stalled():
    if time.time() - STALL[0] > 0.5:
        s = state(); STALL[:] = [time.time(), s.get("stall") is True, int(s.get("all") or 0)]
    return STALL[1]


def share(n):
    """Wait for ``n`` bytes' turn on the slow line that all connections share."""
    stalled(); rate = STALL[2]
    if not rate: return
    with LINE: at = NEXT[0] = max(NEXT[0], time.time()) + n / rate
    time.sleep(max(0, at - time.time()))


HIDDEN = ("enmcv",)  # real packs that Modrinth marks as for players' computers only, though files of theirs run on servers: Craft Conductor's search asks for packs with a server side, so it wouldn't show them


def widened(path):
    """A search for one of HIDDEN without the question's "has a server side"; everything else as it was asked."""
    u = urllib.parse.urlsplit(path); q = dict(urllib.parse.parse_qsl(u.query))
    if u.path != "/v2/search" or q.get("query", "").strip().lower() not in HIDDEN: return path
    q["facets"] = json.dumps([f for f in json.loads(q.get("facets") or "[]") if not all(x.startswith("server_side") for x in f)]); log("asked without the server side", q["query"])
    return u.path + "?" + urllib.parse.urlencode(q)


def added(method, path, body):
    """For the questions that name several projects, versions or files at once: what to do with the real Modrinth's answer, so ours are in it too. None: nothing of ours."""
    u = urllib.parse.urlsplit(path); q = dict(urllib.parse.parse_qsl(u.query)); ps = packs(); all_v = [(p, v) for p in ps for v in p["versions"]]
    if u.path == "/v2/projects":
        ids = json.loads(q.get("ids", "[]")); m = [project(p) for p in ps if p["id"] in ids or p["slug"] in ids]; return (lambda d: d + m) if m else None
    if u.path == "/v2/versions":
        ids = json.loads(q.get("ids", "[]")); m = [version(p, v) for p, v in all_v if v["id"] in ids]; return (lambda d: d + m) if m else None
    if u.path == "/v2/version_files" and method == "POST":
        h = json.loads(body or b"{}").get("hashes", []); m = {v["sha1"]: version(p, v) for p, v in all_v if v["sha1"] in h}; return (lambda d: {**d, **m}) if m else None
    return None


def pump(a, b, rate=0, cut=0):
    """Both ways until one closes; ``rate``: bytes per second towards the panel (a); ``cut``: closed in the middle after so many bytes towards it."""
    n, t0, came, last, why = 0, time.time(), 0, time.time(), 'nothing for 300 s'
    try:
        while True:
            while stalled(): time.sleep(0.5)
            r, _, _ = select.select([a, b], [], [], 300)
            if not r: return
            for x in r:
                d = x.recv(4096 if STALL[2] else 65536 if not rate or x is a else max(1024, min(16384, rate // 4)))
                if not d: why = 'the site closed it' if x is b else 'the program closed it'; return
                if x is b:
                    last = time.time(); share(len(d)); came += len(d)
                    if cut and came >= cut: log("cut off after", came, "bytes"); return
                (b if x is a else a).sendall(d)
                if rate and x is b:
                    n += len(d); ahead = n / rate - (time.time() - t0)
                    while ahead > 0: time.sleep(min(ahead, 0.5)); ahead -= 0.5
    except OSError as e: why = f'{type(e).__name__} {e}'
    finally:
        if time.time() - t0 > 20: log('a long connection ended:', why, came, 'bytes in', round(time.time() - t0), 's, the last ones', round(time.time() - last), 's ago')
        for x in (a, b):
            try: x.close()
            except OSError: pass


def headers(f):
    out = []
    while (l := f.readline()) not in (b"\r\n", b"\n", b""): out.append(l.decode("latin-1").rstrip("\r\n").split(": ", 1))
    return [x for x in out if len(x) == 2]


CTX = None


def talk(c, host):
    """TLS with the panel for Modrinth's own two names: our packs from here, the rest from the real Modrinth."""
    s = CTX.wrap_socket(c, server_side=True); f = s.makefile("rb")
    try:
        while line := f.readline():
            method, path, _ = line.decode("latin-1").split(" ", 2); hs = headers(f)
            while stalled(): time.sleep(0.5)
            h = {k.lower(): v for k, v in hs}; body = f.read(int(h.get("content-length") or 0)); st = state()
            if is_off(host, st): return
            mine = ours(host, method, path)
            if mine:
                for k, sec in (st.get("delay") or {}).items():
                    if k in path: time.sleep(sec)
                kind, what = mine
                data = json.dumps(what).encode() if kind == "json" else what.read_bytes()
                log("ours", method, host + path, len(data)); status, extra = "200 OK", ""
                if m := re.fullmatch(r"bytes=(\d+)-(\d+)", h.get("range", "")) if kind == "file" else None:
                    a, b = int(m[1]), min(int(m[2]), len(data) - 1); extra = f"Content-Range: bytes {a}-{b}/{len(data)}\r\n"; data, status = data[a:b + 1], "206 Partial Content"
                s.sendall(f"HTTP/1.1 {status}\r\nContent-Type: {'application/json' if kind == 'json' else 'application/octet-stream'}\r\n{extra}Content-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode())
                rate = next((r for k, r in (st.get("slow") or {}).items() if k in host + path), 0)
                if method != "HEAD":
                    if not rate: s.sendall(data)
                    else:
                        step = max(1, rate // 4)
                        for i in range(0, len(data), step):
                            s.sendall(data[i:i + step]); time.sleep(0.25)
                            if is_off(host, state()): return
                return
            path = widened(path) if host.startswith("api") else path
            plus = added(method, path, body) if host.startswith("api") else None
            r = http.client.HTTPSConnection(host, timeout=60)
            r.request(method, path, body or None, {k: v for k, v in hs if k.lower() not in ("connection", "host", "content-length", *(["accept-encoding"] if plus else []))})
            a = r.getresponse(); log("real", method, host + path[:110], a.status)
            if plus and a.status == 200:
                data = json.dumps(plus(json.loads(a.read()))).encode(); log("ours in it", host + path[:60])
                s.sendall(f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + data); return
            s.sendall((f"HTTP/1.1 {a.status} {a.reason}\r\n" + "".join(f"{k}: {v}\r\n" for k, v in a.getheaders() if k.lower() not in ("connection", "transfer-encoding", "keep-alive"))
                       + "Connection: close\r\n\r\n").encode("latin-1"))
            rate, n, t0 = next((r for k, r in (st.get("slow") or {}).items() if k in host + path), 0), 0, time.time()
            while d := a.read(min(4096 if STALL[2] else 65536, rate or 65536)):
                while stalled(): time.sleep(0.5)
                share(len(d))
                s.sendall(d); n += len(d)
                if rate and (ahead := n / rate - (time.time() - t0)) > 0: time.sleep(ahead)
                if is_off(host, state()): return
            return
    except (OSError, ValueError, http.client.HTTPException) as e: log("ended", host, type(e).__name__, str(e)[:100])
    finally:
        try: s.close()
        except OSError: pass


def one(c):
    try:
        c.settimeout(60); f = c.makefile("rb", 0); line = f.readline().decode("latin-1").split(" ")
        if len(line) < 3: return c.close()
        headers(f); st = state()
        while st.get("stall") is True: time.sleep(0.5); st = state()
        if line[0] != "CONNECT":
            log("plain http refused", line[1][:100]); c.sendall(b"HTTP/1.1 502 no\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"); return c.close()
        host, port = line[1].rsplit(":", 1)
        if is_off(host, st):
            log("OFF", host); return c.close()
        if host in MINE and packs() and not st.get("tunnel_only"):
            c.sendall(b"HTTP/1.1 200 ok\r\n\r\n"); return talk(c, host)
        b = socket.create_connection((host, int(port)), 30); c.sendall(b"HTTP/1.1 200 ok\r\n\r\n"); log("tunnel", host); c.settimeout(None); b.settimeout(None)
        pump(c, b, next((r for k, r in (st.get("slow") or {}).items() if k in host), 0), next((n for k, n in (st.get("cut") or {}).items() if k in host), 0))
    except (OSError, ValueError, ssl.SSLError) as e:
        log("error", type(e).__name__, str(e)[:120])
        try: c.close()
        except OSError: pass


if __name__ == "__main__":
    if sys.argv[1:] == ["cert"]: cert(); print("made", CERTS / "ca.pem"); sys.exit()
    if not (CERTS / "ca.pem").exists(): cert()
    CTX = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); CTX.load_cert_chain(CERTS / "site.pem", CERTS / "site.key")
    l = socket.create_server(("127.0.0.1", PORT)); (HERE / "standin.pid").write_text(str(os.getpid())); log("listening", PORT)
    while True: threading.Thread(target=one, args=(l.accept()[0],), daemon=True).start()
