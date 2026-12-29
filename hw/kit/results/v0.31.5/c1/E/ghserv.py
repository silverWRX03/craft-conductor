"""The two servers that 1413, 1414, 1415, 1422, 1438, 1440, 1269, 1263 and 1275 share (on GitHub's computers; here prep.py has made them)."""
from elib import *
from prep import SERVERS
if __name__ == "__main__":
    w = kit.session(T)
    for name in ("Test 1413", "Test 1440"): sid = server(w, name, **SERVERS[name]); no_trial_start(sid); say(name, sid, m.installed(w, sid))
