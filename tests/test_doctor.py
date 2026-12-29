"""Check my setup: plain-words checks, the internet test (only when asked), and a report
for bug reports with the secrets taken out."""

import io
import socket
import zipfile

from craft_conductor import doctor

from test_hub import login


def test_checks_and_report(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    d.m.config.client.token = "fake-" + "x" * 20  # (the invite secret lives in the config)
    with d.m.config.path.open("a", encoding="utf-8") as f:
        f.write("# Zoë's server ☕\n")  # (UTF-8, as Craft Conductor writes it)
    checks = {x["id"]: x for x in c.get("/api/servers/alpha/doctor")[1]["checks"]}
    assert checks["installed"]["status"] == "ok" and checks["disk"]["status"] in ("ok", "warn", "bad")
    assert "port" in checks and checks["memory"]["status"] in ("ok", "warn", "bad")

    status, body, headers = c.call("GET", "/api/servers/alpha/doctor/report")
    assert status == 200 and headers["Content-Type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(body if isinstance(body, bytes) else body.encode("latin-1")))
    assert {"checks.json", "system.json", "latest.log"} <= set(z.namelist())
    everything = b"".join(z.read(n) for n in z.namelist())
    assert b"fake-xxxxxxxx" not in everything
    assert "craft-conductor.toml" in z.namelist()  # the config, secrets taken out (see test_secrets_are_taken_out)
    assert "Zoë's server ☕" in z.read("craft-conductor.toml").decode("utf-8")  # (not garbled on Windows)
    from craft_conductor import access
    assert access.server_route_need("GET", "/api/doctor/report") == access.OWNER  # (only the owner's)


def test_a_crash_report_keeps_non_english_text(tmp_path):
    """Minecraft writes crash reports in UTF-8; read in Windows' own code page, a path such as
    C:\\Users\\Zoë came out garbled in the explanation."""
    from craft_conductor import diagnose
    (tmp_path / "crash-reports").mkdir()
    (tmp_path / "crash-reports" / "crash-2026-11-01.txt").write_text("C:\\Users\\Zoë ☕", encoding="utf-8")
    assert "Zoë ☕" in diagnose._crash_report(tmp_path, 0)


def test_a_busy_port_is_found(hub_env):
    hub, c = hub_env
    d = hub.get("alpha")
    with socket.socket() as s:  # another program on the server's port
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        props = d.m.server_dir / "server.properties"
        text = props.read_text() if props.exists() else ""
        props.write_text(text + f"\nserver-port={port}\n")
        checks = {x.id: x for x in doctor.run(d.m, "stopped", total_gb=64)}
    assert checks["port"].status == "bad" and "Another program" in checks["port"].detail
    assert checks["memory"].status == "ok"
    tight = {x.id: x for x in doctor.run(d.m, "stopped", total_gb=4.5)}["memory"]
    assert tight.status == "bad" and "less memory" in tight.fix


def test_a_starting_servers_port_is_its_own(hub_env, monkeypatch):
    """Minecraft opens its port well before it's up: Check my setup called it another program's, and its button
    gave the server another port while it was starting (#612)."""
    from craft_conductor.properties import read_properties, write_properties
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    props = d.m.server_dir / "server.properties"
    now = ["starting"]
    monkeypatch.setattr(type(d), "state", property(lambda self: now[0] if self is d else "stopped"))
    port_line = lambda: next(x for x in c.get("/api/servers/alpha/doctor")[1]["checks"] if x["id"] == "port")  # noqa: E731
    with socket.socket() as s:  # (its own Minecraft, taking connections already)
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        write_properties(props, {"server-port": str(port)})
        line = port_line()
        assert line["status"] == "info" and not line["action"] and "The server is starting" in line["detail"]
        assert c.post("/api/servers/alpha/doctor/fix", {"action": "port"})[0] == 409
        now[0] = "running"
        assert port_line()["status"] == "ok"
        # offered while it was stopped, pressed as somebody else starts it
        monkeypatch.setattr(type(hub.ui.api_for("alpha")), "_doctor_checks", lambda self, **kw: [doctor.Check("port", "", "bad", "", "", "port")])
        now[0] = "starting"
        assert c.post("/api/servers/alpha/doctor/fix", {"action": "port"})[0] == 409
        assert read_properties(props)["server-port"] == str(port)
        now[0] = "stopped"  # (another program has it: a free one, as before)
        assert c.post("/api/servers/alpha/doctor/fix", {"action": "port"})[0] == 200
    assert int(read_properties(props)["server-port"]) > port


def test_the_internet_test(http):
    http.json[doctor.PORT_CHECK.format(port=25565)] = {"ip": "203.0.113.7", "port": 25565, "reachable": False}
    r = doctor.internet_check(http, 25565, running=True)
    assert r.status == "bad" and "Forward TCP port 25565" in r.fix
    http.json[doctor.PORT_CHECK.format(port=25565)] = {"ip": "203.0.113.7", "port": 25565, "reachable": True}
    assert doctor.internet_check(http, 25565, running=True).status == "ok"
    assert doctor.internet_check(http, 25565, running=False).status == "info"  # nothing to connect to


def test_the_internet_test_asks_again_each_time():
    """#284: a port just closed (or forwarded) is seen at once, not after the 5-minute cache."""
    seen = []

    class Recording:
        def get_json(self, url, params=None, headers=None, cache=True):
            seen.append(cache)
            return {"ip": "203.0.113.7", "port": 25565, "reachable": True}

    doctor.internet_check(Recording(), 25565, running=True)
    assert seen == [False]


def test_secrets_are_taken_out():
    text = "\n".join([
        '[client]', 'token = "abcdefghijklmnopqrstuv"', 'enabled = true',
        'discord_webhook = "https://discord.com/api/webhooks/123/abc"',
        'curseforge_api_key = "k" ', 'motd = "My server"',
        'seen https://mc.example.com:8766/join/Abcdefghijklmnop/pack.json',
        'invite craft-conductor-' + "Q" * 60,
        '[Server thread/INFO]: Steve[/203.0.113.44:51234] logged in; also [2001:db8::7]:25565',
        'listening on 127.0.0.1:8765',
        r'friend at 198.51.100.9. Java C:\cc\java\25\jdk-25.0.4.1+1\jdk-25.0.4.1+1-jre\bin\java.exe, mods/some-mod-1.2.3.4.jar',
    ])
    out = doctor.redact(text)
    for secret in ("abcdefghijklmnopqrstuv", "webhooks/123/abc", "Abcdefghijklmnop", "Q" * 60, "203.0.113.44", "2001:db8::7",
                   "198.51.100.9"):
        assert secret not in out
    assert 'motd = "My server"' in out and "enabled = true" in out and "127.0.0.1:8765" in out
    assert r"jdk-25.0.4.1+1\jdk-25.0.4.1+1-jre" in out and "some-mod-1.2.3.4.jar" in out  # (version numbers, not addresses)
    assert doctor.redact("[11:13:43] [Server thread/INFO]: hi") == "[11:13:43] [Server thread/INFO]: hi"  # (a time)


def test_a_fix_button_doesnt_wait_for_the_firewall(hub_env, monkeypatch):
    """#842: accepting the EULA read all of Windows Firewall's rules first, for seconds. A Start pressed meanwhile was refused,
    and what that start said was gone from the Dashboard once the button was done."""
    from craft_conductor import doctor, firewall
    hub, c = hub_env
    login(c)
    d, read = hub.get("alpha"), []
    monkeypatch.setattr(firewall, "available", lambda: True)
    monkeypatch.setattr(firewall, "read", lambda **kw: read.append(kw))
    eula = d.m.server_dir / "eula.txt"

    def fix(button, **kw):
        return c.post(f"/api/servers/alpha/{button}/fix", {"action": "eula", "kind": "eula", "accept": True, **kw})[0]
    eula.write_text("eula=false\n")
    assert fix("doctor") == 200 and "eula=true" in eula.read_text() and read == []
    eula.write_text("eula=false\n")
    old = {"cause": "eula", "title": "old", "time": 1, "actions": [{"kind": "eula", "label": "x"}]}
    d.problem = dict(old)
    assert fix("problem") == 200 and "eula=true" in eula.read_text() and read == []
    assert d.problem == {**old, "fixed": "EULA accepted"}
    # Another one comes up while the button works: it stays.
    eula.write_text("eula=false\n")
    d.problem, newer, run = dict(old), {**old, "title": "newer", "time": 2}, doctor.run

    def slow(*a, **kw):
        d.problem = dict(newer)
        return run(*a, **kw)
    with monkeypatch.context() as mp:
        mp.setattr(doctor, "run", slow)
        assert fix("problem") == 200 and d.problem == newer
    # The page itself and the firewall's own buttons do read them.
    assert c.get("/api/servers/alpha/doctor")[0] == 200 and len(read) == 1
    assert fix("doctor", action="firewall") == 409 and len(read) == 2


def test_fix_buttons(hub_env, monkeypatch):
    from craft_conductor.properties import read_properties, write_properties
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    props = d.m.server_dir / "server.properties"
    fix = lambda action, **kw: c.post("/api/servers/alpha/doctor/fix", {"action": action, **kw})  # noqa: E731
    assert fix("rm -rf")[0] == 400
    assert fix("online-mode")[0] == 409  # nothing to fix
    # accounts not checked -> turned on
    write_properties(props, {"online-mode": "false"})
    checks = {x["id"]: x for x in c.get("/api/servers/alpha/doctor")[1]["checks"]}
    assert checks["online-mode"]["action"] == "online-mode" and checks["online-mode"]["action_label"]
    assert fix("online-mode")[0] == 200 and read_properties(props)["online-mode"] == "true"
    # a busy port -> the next free one
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        write_properties(props, {"server-port": str(busy)})
        status, r, _ = fix("port")
        assert status == 200, r
    assert int(read_properties(props)["server-port"]) > busy
    # the EULA needs saying yes to
    (d.m.server_dir / "eula.txt").write_text("eula=false\n")
    assert fix("eula")[0] == 400
    assert fix("eula", accept=True)[0] == 200 and "eula=true" in (d.m.server_dir / "eula.txt").read_text()
    # too much memory for this computer
    monkeypatch.setattr("craft_conductor.setup.total_ram_gb", lambda: 4.5)
    checks = {x["id"]: x for x in c.get("/api/servers/alpha/doctor")[1]["checks"]}
    if checks["memory"]["action"]:
        assert fix("memory")[0] == 200 and hub.get("alpha").m.config.server.memory == "1G"
    from craft_conductor import access
    assert access.server_route_need("POST", "/api/doctor/fix") == access.OWNER
