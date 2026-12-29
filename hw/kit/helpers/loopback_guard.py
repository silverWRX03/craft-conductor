"""Keeps every test server on 127.0.0.1 (the owner's rule): each server.properties in the testers' homes gets server-ip=127.0.0.1 as soon as the
setup has written it, before Minecraft starts. A server that needs to listen on more: put a file named LISTEN-ON-ALL in the server's folder (ask the main agent first).
python -u loopback_guard.py   (ends when helpers/loopback_guard.stop is there)"""
import glob, os, re, sys, time
sys.path.insert(0, "E:/craft-conductor/helpers"); import kit0315 as kit
STOP = "E:/craft-conductor/helpers/loopback_guard.stop"; LOG = "E:/craft-conductor/results/v0.31.5/c1/guard.log"; WANT = b"127.0.0.1"; FINE = (WANT, b"10.9.8.7", b"203.0.113.9")  # (tests 1341 and 1257: addresses this PC doesn't have, so nothing can listen on them)
homes = [str(kit.home(t)) for t in kit.T]; seen, told = {}, {}
def once():
    for h in homes:
        for p in glob.glob(h + "/servers/*/server/server.properties") + glob.glob(h + "/_far/*/server/server.properties") + glob.glob(h + "/.craft-conductor/trials/*/server/server.properties"):
            try:
                st = os.stat(p); mark = (st.st_mtime_ns, st.st_size)
                if seen.get(p) == mark or time.time() - st.st_mtime < 0.15: continue
                b = open(p, "rb").read(); m = re.search(rb"(?m)^server-ip=([^\r\n]*)", b)
                if m and m[1].strip() in FINE or os.path.exists(os.path.join(os.path.dirname(os.path.dirname(p)), "LISTEN-ON-ALL")): seen[p] = mark; continue
                n = re.sub(rb"(?m)^server-ip=[^\r\n]*", b"server-ip=" + WANT, b) if m else b.rstrip(b"\r\n") + (b"\r\n" if b"\r\n" in b else b"\n") + b"server-ip=" + WANT + b"\n"
                if os.stat(p).st_mtime_ns != st.st_mtime_ns: continue
                with open(p, "r+b") as f: f.write(n); f.truncate()
                st = os.stat(p); seen[p] = (st.st_mtime_ns, st.st_size); told[p] = told.get(p, 0) + 1
                with open(LOG, "a", encoding="utf-8") as f: f.write(f"{time.strftime('%H:%M:%S')} {p[len(h)-12:]} was {m[1].decode('latin-1') if m else 'not there'!r}\n")
            except OSError: pass
if __name__ == "__main__":
    if os.path.exists(STOP): os.remove(STOP)
    while not os.path.exists(STOP): once(); time.sleep(0.25)
