"""A small relay on 127.0.0.1 for the tests: a phone's way to the panel (as a reverse proxy: the panel sees another device), or a friend's way
to the server or the internet, that can be cut. Relay(port, (host, port), says_other=True).  .cut() / .hold() / .mend()"""
import re, socket, threading, time


class Relay:
    def __init__(self, port, to, other_device=False):
        self.to, self.other, self.state, self.open, self.lock, self.bytes = to, other_device, "on", set(), threading.Lock(), 0
        self.cut_after = None   # (cut by itself after so many bytes to the client)
        self.seen = []          # (the paths asked for, with the time)
        self.s = socket.create_server(("127.0.0.1", port)); threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try: c, _ = self.s.accept()
            except OSError: return
            if self.state == "cut": self._drop(c); continue
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    @staticmethod
    def _drop(c):
        """As a line that's gone: a reset, no answer."""
        try: c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00"); c.close()
        except OSError: pass

    def _wait(self):
        while self.state == "hold": time.sleep(0.05)

    def _serve(self, c):
        try: u = socket.create_connection(self.to, 20)
        except OSError: self._drop(c); return
        u.settimeout(None)
        with self.lock: self.open |= {c, u}
        threading.Thread(target=self._back, args=(u, c), daemon=True).start()
        try:
            f = c.makefile("rb")
            while True:  # (each request: its first line and headers, one more header, its body)
                head = []
                while (x := f.readline()) not in (b"\r\n", b"\n", b""): head.append(x)
                if not head: break
                n = next((int(h.split(b":")[1]) for h in head if h.lower().startswith(b"content-length:")), 0); body = f.read(n) if n else b""
                self.seen.append((time.time(), head[0].split()[1].decode("latin-1")))
                self._wait()
                if self.other: head.append(b"X-Forwarded-For: 203.0.113.7\r\n")
                u.sendall(b"".join(head) + b"\r\n" + body)
        except (OSError, ValueError): pass
        self._end(c, u)

    def _back(self, u, c):
        try:
            while d := u.recv(65536):
                self._wait(); self.bytes += len(d); c.sendall(d)
                if self.cut_after is not None and self.bytes >= self.cut_after: self.cut()
        except OSError: pass
        self._end(c, u)

    def _end(self, *socks):
        for s in socks:
            with self.lock: self.open.discard(s)
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            try: s.close()
            except OSError: pass

    def cut(self):
        self.state = "cut"
        with self.lock: now, self.open = list(self.open), set()
        for s in now: self._drop(s)

    def hold(self): self.state = "hold"
    def mend(self): self.cut_after = None; self.state = "on"
    def close(self): self.cut(); self.s.close()
