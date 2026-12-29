"""The "network cable" of one program: an HTTP(S) proxy on 127.0.0.1 that only programs started with HTTPS_PROXY/HTTP_PROXY pointing here use.
.cut(): everything that runs through it breaks off and nothing new gets through; .mend(): it works again. .when(function(host, bytes so far)) -> True cuts it by itself."""
import re, socket, threading, time, urllib.parse


class Net:
    def __init__(self, port):
        self.port, self.on, self.socks, self.hosts, self.bytes, self.when, self.cut_at, self.upstream = port, True, set(), [], 0, None, None, None
        self.s = socket.create_server(("127.0.0.1", port)); self.s.settimeout(0.5); self.live = True; threading.Thread(target=self._run, daemon=True).start()
    @property
    def env(self): return {k: f"http://127.0.0.1:{self.port}" for k in ("HTTPS_PROXY", "HTTP_PROXY")}
    def _run(self):
        while self.live:
            try: c, _ = self.s.accept()
            except (TimeoutError, socket.timeout): continue
            except OSError: return
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()
    def _shut(self, *ss):
        for s in ss:
            if s is None: continue
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            s.close(); self.socks.discard(s)
    def _pipe(self, a, b, host, count):
        try:
            while self.on and (d := a.recv(16384)):
                if count:
                    self.bytes += len(d)
                    if self.when and self.when(host, self.bytes): self.cut(); return
                b.sendall(d)
        except OSError: pass
        self._shut(a, b)
    def _serve(self, c):
        self.socks.add(c); o = None
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                d = c.recv(8192)
                if not d: return self._shut(c)
                head += d
            first = head.split(b"\r\n", 1)[0].decode("latin-1").split()
            if not self.on: self.hosts.append(["refused", first[1].split("/join/")[0]]); return self._shut(c)
            if first[0] == "CONNECT": host, _, port = first[1].rpartition(":")
            else: u = urllib.parse.urlsplit(first[1]); host, port = u.hostname, u.port or 80
            self.hosts.append(["", host]); on = self.upstream and first[0] == "CONNECT"; o = socket.create_connection(("127.0.0.1", self.upstream) if on else (host, int(port)), 30); o.settimeout(None); self.socks.add(o)
            if on: o.sendall(head)  # (the stand-in answers the CONNECT itself)
            elif first[0] == "CONNECT": c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            else:
                u = urllib.parse.urlsplit(first[1]); line, rest = head.split(b"\r\n", 1); path = (u.path or "/") + ("?" + u.query if u.query else "")
                o.sendall(f"{first[0]} {path} HTTP/1.1\r\n".encode("latin-1") + re.sub(rb"(?im)^(proxy-)?connection:.*\r\n", b"", rest).replace(b"\r\n\r\n", b"\r\nConnection: close\r\n\r\n", 1))
            threading.Thread(target=self._pipe, args=(c, o, host, False), daemon=True).start(); self._pipe(o, c, host, True)
        except (OSError, ValueError, IndexError): self._shut(c, o)
    def cut(self): self.on = False; self.cut_at = time.time(); self._shut(*list(self.socks))
    def mend(self): self.when = None; self.on = True
    def close(self): self.live = False; self.cut(); self.s.close()
