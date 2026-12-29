"""Stands for the three sites that say this network's public address, for my own panel only: python ipstand.py <port> <folder>   (<folder>/say: {"api.ipify.org": "...", ...}; an empty address: that site doesn't answer)
A proxy on 127.0.0.1, as helpers\\linux0315\\ghstand.py; every other address goes on to the real one. The panel gets HTTPS_PROXY and SSL_CERT_FILE; nothing on the computer itself changes."""
import json, os, shlex, socket, ssl, subprocess, sys, threading
port, D = int(sys.argv[1]), os.path.abspath(sys.argv[2]); HOSTS = ("api.ipify.org", "api64.ipify.org", "ifconfig.co"); os.makedirs(D, exist_ok=True)
def sh(c): subprocess.run(shlex.split(c), check=True, cwd=D, creationflags=0x08000000, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if not os.path.exists(D + "/ca.pem"):
    sh("openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem -days 30 -subj '/CN=cc test only' -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign -addext subjectKeyIdentifier=hash")
    sh("openssl req -newkey rsa:2048 -nodes -keyout ip.key -out ip.csr -subj '/CN=api.ipify.org'")
    open(D + "/ext", "w").write("subjectAltName=" + ",".join("DNS:" + h for h in HOSTS) + "\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n")
    sh("openssl x509 -req -in ip.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out ip.pem -days 30 -extfile ext")
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(D + "/ip.pem", D + "/ip.key")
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
        if host not in HOSTS:
            s = socket.create_connection((host, int(p or 443)), 20); c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            threading.Thread(target=pipe, args=(s, c), daemon=True).start(); return pipe(c, s)
        ip = json.load(open(D + "/say")).get(host, "")
        c.sendall(b"HTTP/1.1 200 OK\r\n\r\n"); t = ctx.wrap_socket(c, server_side=True); r = b""
        while b"\r\n\r\n" not in r: r += t.recv(4096) or b"\r\n\r\n"
        body = json.dumps({"ip": ip}).encode(); print("asked", host, "->", "v6" if ":" in ip else "v4" if ip else "no answer", flush=True)
        t.sendall((b"HTTP/1.1 200 OK" if ip else b"HTTP/1.1 503 No") + b"\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body); t.close()
    except Exception as e: print("!", type(e).__name__, e, flush=True)
s = socket.create_server(("127.0.0.1", port)); print("ready", flush=True)
while True: threading.Thread(target=one, args=(s.accept()[0],), daemon=True).start()
