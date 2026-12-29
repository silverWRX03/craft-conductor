"""Stands for GitHub, for one test program only: python3 ghstand.py <port> <folder with the builds>   (choose with: echo stop > <folder>/offer)
A proxy on 127.0.0.1: api.github.com is answered here with a release v0.31.6 (or TAG in the environment) made of <folder>/<offer>/*, every other address goes on to the real one.
The program is started with HTTPS_PROXY=http://127.0.0.1:<port> and SSL_CERT_FILE=<folder>/ca-all.pem; nothing on the computer itself changes."""
import json, os, shlex, socket, ssl, subprocess, sys, threading
port, D = int(sys.argv[1]), os.path.abspath(sys.argv[2])
def sh(c): subprocess.run(shlex.split(c), check=True, cwd=D, creationflags=0x08000000 if os.name == 'nt' else 0, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if not os.path.exists(D + "/ca-all.pem"):
    sh("openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem -days 30 -subj '/CN=cc test only' -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign")
    sh("openssl req -newkey rsa:2048 -nodes -keyout gh.key -out gh.csr -subj '/CN=api.github.com'")
    open(D + "/ext", "w").write("subjectAltName=DNS:api.github.com\nbasicConstraints=CA:FALSE\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n")
    sh("openssl x509 -req -in gh.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out gh.pem -days 30 -extfile ext")
    real = "/etc/ssl/certs/ca-certificates.crt"  # (Windows: its own list is used besides this file)
    open(D + "/ca-all.pem", "w").write((open(real).read() if os.path.exists(real) else "") + open(D + "/ca.pem").read())
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(D + "/gh.pem", D + "/gh.key")
def release():
    k = open(D + "/offer").read().strip()
    if k == "none": return b"[]"
    a = [{"name": f, "size": os.path.getsize(f"{D}/{k}/{f}"), "browser_download_url": f"https://api.github.com/file/{k}/{f}"} for f in os.listdir(f"{D}/{k}")]
    return json.dumps([{"tag_name": os.environ.get("TAG", "v0.31.6"), "prerelease": False, "draft": False, "html_url": "https://api.github.com/x", "body": f"test build {k}", "assets": a}]).encode()
def pipe(a, b):
    try:
        while (x := a.recv(65536)): b.sendall(x)
    except OSError: pass
    finally:
        for s in (a, b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
def one(c):
    try:
        h = b""
        while b"\r\n\r\n" not in h: h += c.recv(4096) or b"\r\n\r\n"
        where = h.split()[1].decode(); host, _, p = where.partition(":")
        if host != "api.github.com":
            s = socket.create_connection((host, int(p or 443)), 20); c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            threading.Thread(target=pipe, args=(s, c), daemon=True).start(); return pipe(c, s)
        c.sendall(b"HTTP/1.1 200 OK\r\n\r\n"); t = ctx.wrap_socket(c, server_side=True); r = b""
        while b"\r\n\r\n" not in r: r += t.recv(4096) or b"\r\n\r\n"
        path = r.split()[1].decode(); print("asked", path, flush=True)
        body = open(D + path[5:], "rb").read() if path.startswith("/file/") and ".." not in path else release()
        t.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body); t.close()
    except Exception as e: print("!", type(e).__name__, e, flush=True)
s = socket.create_server(("127.0.0.1", port)); print("ready", flush=True)
while True: threading.Thread(target=one, args=(s.accept()[0],), daemon=True).start()
