"""A stand-in for Modrinth between the program and the internet: an HTTPS proxy on 127.0.0.1 that answers api.modrinth.com and
cdn.modrinth.com itself for one made-up modpack (files in <folder>) and passes everything else on. Only programs started with
HTTPS_PROXY and SSL_CERT_FILE pointing here use it.   standin.py <port> <folder>   (folder: project.json, versions.json, the .mrpack files)"""
import json, os, re, socket, ssl, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
PORT, DATA = int(sys.argv[1]), Path(sys.argv[2])
CA = Path(__file__).parent / "ca"
MITM = ("api.modrinth.com", "cdn.modrinth.com", "github.com")  # (github.com: only for /f-test/..., files of mine that friends have to download by hand)
LOG = open(DATA / "standin.log", "a", encoding="utf-8")


def certs():
    """Our own authority, and a certificate for both names (made once; only in this folder)."""
    if (CA / "site.pem").exists() and time.time() - (CA / "site.pem").stat().st_mtime < 20 * 86400: return
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc); name = lambda s: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, s)])
    ck, sk = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    base = lambda sub, key: x509.CertificateBuilder().subject_name(name(sub)).issuer_name(name("Test stand-in CA")).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
    ku = lambda ca: x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=ca, crl_sign=ca, encipher_only=False, decipher_only=False)
    ca = (base("Test stand-in CA", ck).add_extension(x509.BasicConstraints(ca=True, path_length=0), True).add_extension(ku(True), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ck.public_key()), False).sign(ck, hashes.SHA256()))
    site = (base("modrinth stand-in", sk).add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in MITM]), False).add_extension(x509.BasicConstraints(ca=False, path_length=None), True).add_extension(ku(False), True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), False).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ck.public_key()), False).sign(ck, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (CA / "ca.pem").write_bytes(ca.public_bytes(pem))
    (CA / "site.pem").write_bytes(sk.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + site.public_bytes(pem))


def ours():
    p = json.loads((DATA / "project.json").read_text(encoding="utf-8")); vs = json.loads((DATA / "versions.json").read_text(encoding="utf-8"))
    return p, sorted(vs, key=lambda v: v["date_published"], reverse=True)


def answer(host, path):
    """(status, type, body) for something of ours, else None."""
    p, vs = ours(); u = urllib.parse.urlsplit(path); q = dict(urllib.parse.parse_qsl(u.query)); j = lambda x: (200, "application/json", json.dumps(x).encode())
    if host == "github.com":
        m = re.fullmatch(r"/f-test/handmod/releases/download/[\w.]+/([\w.-]+)", u.path)
        return (200, "application/java-archive", (DATA / m.group(1)).read_bytes()) if m and (DATA / m.group(1)).exists() else None
    if host.startswith("cdn"):
        m = re.fullmatch(rf"/data/{p['id']}/versions/(\w+)/([^/]+)", u.path)
        return (200, "application/octet-stream", (DATA / urllib.parse.unquote(m.group(2))).read_bytes()) if m else None
    if u.path in (f"/v2/project/{p['id']}", f"/v2/project/{p['slug']}"): return j(p)
    if u.path in (f"/v2/project/{p['id']}/version", f"/v2/project/{p['slug']}/version"): return j(vs)
    if m := re.fullmatch(r"/v2/version/(\w+)", u.path):
        if v := next((v for v in vs if v["id"] == m.group(1)), None): return j(v)
    if u.path in ("/v2/projects", "/v2/versions") and "ids" in q:
        mine = [x for x in ([p] if u.path.endswith("projects") else vs) if x["id"] in json.loads(q["ids"])]
        if mine:
            rest = [x for x in json.loads(q["ids"]) if x not in {y["id"] for y in mine}]
            return j(mine + (json.loads(upstream("GET", host, u.path + "?ids=" + urllib.parse.quote(json.dumps(rest)), {}, b"")[2]) if rest else []))
    return None


def upstream(method, host, path, headers, body):
    r = urllib.request.Request(f"https://{host}{path}", data=body or None, method=method, headers={k: v for k, v in headers.items() if k.lower() in ("user-agent", "content-type", "accept", "range")})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=60) as x: return x.status, x.headers.get("Content-Type", "application/octet-stream"), x.read()
    except urllib.error.HTTPError as e: return e.code, e.headers.get("Content-Type", "text/plain"), e.read()


def pipe(a, b):
    try:
        while d := a.recv(65536): b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass


def serve(c, ctx):
    try:
        f = c.makefile("rb"); line = f.readline().decode("latin-1").split()
        while f.readline() not in (b"\r\n", b"\n", b""): pass
        if len(line) < 2 or line[0] != "CONNECT": c.sendall(b"HTTP/1.1 405 No\r\nContent-Length: 0\r\n\r\n"); return
        host, _, port = line[1].rpartition(":")
        if host not in MITM:
            s = socket.create_connection((host, int(port)), 30); s.settimeout(None); c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            threading.Thread(target=pipe, args=(s, c), daemon=True).start(); pipe(c, s); return
        c.sendall(b"HTTP/1.1 200 OK\r\n\r\n"); t = ctx.wrap_socket(c, server_side=True); f = t.makefile("rb")
        while True:
            line = f.readline().decode("latin-1").split()
            if len(line) < 2: return
            h = {}
            while (x := f.readline()) not in (b"\r\n", b"\n", b""): k, _, v = x.decode("latin-1").partition(":"); h[k.strip()] = v.strip()
            body = f.read(int(next((v for k, v in h.items() if k.lower() == "content-length"), 0)))
            got = answer(host, line[1]); LOG.write(f"{time.strftime('%H:%M:%S')} {'OURS' if got else 'on  '} {line[0]} {host}{line[1][:150]}\n"); LOG.flush()
            st, ty, data = got or upstream(line[0], host, line[1], h, body)
            t.sendall(f"HTTP/1.1 {st} X\r\nContent-Type: {ty}\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + (b"" if line[0] == "HEAD" else data)); t.close(); return
    except (OSError, ValueError) as e: LOG.write(f"{time.strftime('%H:%M:%S')} error {e!r}\n"); LOG.flush()
    finally:
        try: c.close()
        except OSError: pass


if __name__ == "__main__":
    certs(); ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(CA / "site.pem")
    s = socket.create_server(("127.0.0.1", PORT)); (DATA / "standin.pid").write_text(str(os.getpid()))
    while True:
        c, _ = s.accept(); threading.Thread(target=serve, args=(c, ctx), daemon=True).start()
