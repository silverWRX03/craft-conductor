"""Makes the test servers this group needs (once): python prep.py"""
from flib import *
w = kit.session(T)
sid = server(w, "Test 1410", loader="vanilla", minecraft="26.1.2", properties={"white-list": "true"})
p = (HOME / "servers" / sid / "server" / "server.properties").read_text(encoding="utf-8")
log = (HOME / "servers" / sid / "server" / "logs" / "latest.log")
say(sid, re.findall(r"(?m)^(?:server-ip|server-port|white-list|online-mode)=.*$", p))
say([x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if "Starting Minecraft server on" in x])
