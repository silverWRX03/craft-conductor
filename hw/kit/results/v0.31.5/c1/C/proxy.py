"""python proxy.py PORT MODEFILE: the program's own way to the internet (HTTPS_PROXY), for "turn the internet off" without touching this PC's.
MODEFILE says: on | off (every connection is refused with 503... closed) | slow:<bytes per second>. Each host asked for goes to stdout."""
import socket, sys, threading, time
from pathlib import Path
port, mode = int(sys.argv[1]), Path(sys.argv[2])
def now():
    try: return mode.read_text().strip()
    except OSError: return "on"
def pump(a, b, host=""):
    try:
        m = now()  # (cut:<host>:<bytes>: a connection from that host closes after so many bytes, in the middle of a file)
        if m.startswith("cut:") and m.split(":")[1] in host:
            left = int(m.split(":")[2])
            while left and (d := a.recv(min(65536, left))): b.sendall(d); left -= len(d)
            if not left: print("cut", host, flush=True)
            for s in (a, b): s.close()
            return
        while (d := a.recv(65536)):
            m = now()
            if m == "off": break
            if m.startswith("slow:"):
                r = int(m[5:])
                for i in range(0, len(d), 4096): b.sendall(d[i:i+4096]); time.sleep(4096 / r)
            else: b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def serve(c):
    try:
        head = b""
        while b"\r\n\r\n" not in head:
            d = c.recv(4096)
            if not d: return
            head += d
        verb, target = head.split(b" ")[:2]; m = now(); print(m, verb.decode(), target.decode()[:120], flush=True)
        if m == "off": return
        if verb == b"CONNECT": host, p = target.decode().rsplit(":", 1); s = socket.create_connection((host, int(p)), 30); s.settimeout(None); c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        else:
            u = target.decode().split("/", 3); host, _, p = u[2].partition(":"); s = socket.create_connection((host, int(p or 80)), 30); s.settimeout(None)
            s.sendall(head.replace(target, b"/" + (u[3].encode() if len(u) > 3 else b""), 1))
        threading.Thread(target=pump, args=(c, s), daemon=True).start(); pump(s, c, host)
    except OSError as e: print("error", e, flush=True)
    finally: c.close()
l = socket.create_server(("127.0.0.1", port))
while True: threading.Thread(target=serve, args=(l.accept()[0],), daemon=True).start()
