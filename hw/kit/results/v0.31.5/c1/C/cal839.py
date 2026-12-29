"""How long the program looks up a server's folder and list in the cloud just after it was opened, at some speeds (for t1328d.py: it must take longer than deleting the server by hand, about 10 s, and not be given up)."""
from c import *
with internet() as net:
    for n in sys.argv[1:] or ["3000"]:
        down(); up(); net.slow(int(n)) if n != "on" else net.on(); t = time.time()
        try: r = w().get("/api/backups/cloud?list=1", sid="test-1328r1"); got = (len(r.get("backups", [])), r.get("error") or r.get("problem") or "")
        except Exception as e: got = str(e)[:200]
        say(n, "bytes a second:", round(time.time() - t, 1), "s", got); net.on()
