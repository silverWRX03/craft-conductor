"""``stop`` typed in the console, or an operator's /stop in the game, keeps the server off, as the Stop button does (#626)."""

import datetime
import textwrap
import time

import pytest

from craft_conductor.process import ServerProcess, TypedStop

import conftest
from test_hub import login
from test_web import wait_for

# The fake server with Minecraft's words at its end; what's written into "prints" is printed (then "exit <code>" ends it).
GAME = textwrap.dedent("""\
    import os, pathlib, threading, time
    with open("starts.txt", "a") as f:
        f.write("start\\n")
    def prints():
        while True:
            time.sleep(0.05)
            p = pathlib.Path("prints")
            if p.exists():
                time.sleep(0.05)
                text = p.read_text(encoding="utf-8")
                p.unlink()  # (not said again by one that's started meanwhile)
                for line in text.split("\\n"):
                    if line.startswith("exit "):
                        os._exit(int(line[5:]))
                    if line.startswith("wait "):
                        time.sleep(float(line[5:]))
                        continue
                    print("[12:00:05] [Server thread/INFO]: " + line, flush=True)
    threading.Thread(target=prints, daemon=True).start()
    """) + conftest.FAKE_SERVER.replace('elif cmd == "stop":', 'elif cmd == "stop" and not pathlib.Path("saving").exists():')
ENDS = "Stopping server\nSaving players\nSaving worlds\nexit 0"


class Server:
    def __init__(self, d, c):
        self.d, self.c, self.dir, self.sent = d, c, d.m.server_dir, []
        (self.dir / "fake_server.py").write_text(GAME)
        d.m.notifier.send = self.sent.append
        d.stop_requested.wait = lambda t=None: time.sleep(min(t or 0, 0.05)) or d.stop_requested.is_set()

    def start(self):
        assert self.c.post("/api/servers/alpha/server/start", {})[0] == 200
        wait_for(lambda: not self.d.job and self.d.state == "running", 60)
        self.sent.clear()

    def prints(self, text):
        (self.dir / "prints").write_text(text, encoding="utf-8")

    def starts(self):
        return (self.dir / "starts.txt").read_text().count("start")

    def ended(self):
        wait_for(lambda: self.d.proc.stopping or self.starts() > 1, 30)  # (noticed)
        time.sleep(0.5)
        wait_for(lambda: not self.d.job, 60)

    def activity(self):
        return [e["message"] for e in self.c.get("/api/servers/alpha/events")[1]["events"]]


@pytest.fixture
def server(hub_env):
    hub, c = hub_env
    login(c)
    s = Server(hub.get("alpha"), c)
    s.start()
    yield s
    del s.d.stop_requested.wait
    (s.dir / "saving").unlink(missing_ok=True)
    if s.d.proc.running:
        s.d.stop_server()


def stays_off(s, said):
    s.ended()
    d = s.d
    assert s.starts() == 1 and d.state == "stopped" and d.want_running is False, d.last_job
    assert d.crashed_at is None and d.problem is None and not d.crashes and s.sent == []  # (no crash: not on the bell or a phone)
    assert said in s.activity() and not any("crash" in x or "unexpectedly" in x for x in s.activity()), s.activity()
    assert not (d.m.config.state_dir / "server-process.json").exists()


@pytest.mark.parametrize("command", ["stop", "/stop"])
def test_typed_in_the_console(server, command):
    assert server.c.post("/api/servers/alpha/command", {"command": command})[0] == 200
    stays_off(server, "server stopped: stop was typed in its console")
    server.start()  # (Start brings it back, as after the Stop button)
    assert server.starts() == 2


@pytest.mark.parametrize("answer, said", [
    ("[Steve: Stopping the server]", "server stopped: Steve used /stop in the game"),
    ("[[Admin] Steve: Stopping the server]", "server stopped: [Admin] Steve used /stop in the game"),
    ("System chat: [.Bedrock_1: Stopping the server]", "server stopped: .Bedrock_1 used /stop in the game"),
    ("[Rcon: Stopping the server]", "server stopped over RCON: another program sent it stop"),
])
def test_used_in_the_game_or_over_rcon(server, answer, said):
    server.prints(f"{answer}\n{ENDS}")
    stays_off(server, said)


@pytest.mark.parametrize("text", [
    ENDS,  # (Minecraft says this after a crash too, and a mod can end it with 0)
    f"<Steve> [Bob: Stopping the server]\n{ENDS}",
    f"<Steve> hi]: [Bob: Stopping the server]\n{ENDS}",
    f"[Not Secure] <Steve> [x: Stopping the server]\n{ENDS}",
    f"[Discord] Bob: Stopping the server]\n{ENDS}",
    f"* Steve Stopping the server\n{ENDS}",
])
def test_anything_else_is_a_crash(server, text):
    server.prints(text)
    wait_for(lambda: server.starts() == 2 and server.d.state == "running" and not server.d.job, 60)
    assert len(server.d.crashes) == 1 and any("restarting" in x for x in server.sent), server.sent


def test_what_it_knows_goes_with_time(monkeypatch):
    now = [0.0]
    monkeypatch.setattr("craft_conductor.process.time", type("T", (), {"monotonic": staticmethod(lambda: now[0])}))
    line = "[12:00:05 INFO]: "  # (Paper's)
    t = TypedStop()
    assert t.by is None
    for x in ("say stop", "stop now", "stopsound @a", "Stop"):
        t.typed(x)
    assert t.by is None
    t.typed("minecraft:stop")
    assert t.by == ""
    now[0] = 61  # (it went on running, as one does that was only starting: it isn't why it ends later)
    assert t.by is None
    t.heard(line + "Stopping server")
    assert t.by is None
    t.heard(line + "[Steve: Stopping the server]")
    t.heard(line + "Stopping server")
    now[0] = 600  # (a big world takes its time to be saved)
    assert t.by == "Steve"
    # NeoForge writes one more part before its lines.
    t.heard("[23Dec2026 12:00:05.123] [Server thread/INFO] [net.minecraft.server.MinecraftServer/]: [Anna: Stopping the server]")
    assert t.by == "Anna"
    # Craft Conductor stops it just after (a restart's warning is over), before it said more.
    t.ends()
    now[0] = 900
    assert t.by == "Anna"
    t = TypedStop()
    t.ends()
    assert t.by is None


def test_craft_conductors_own_stop_is_not_a_typed_one(server):
    p: ServerProcess = server.d.proc
    server.d.stop_server()
    assert p.typed_stop.by is None and p.stopping


def saves(s, seconds=3):
    """/stop in the game, and a world that takes its time to be saved."""
    (s.dir / "saving").write_text("")  # (another "stop" changes nothing now)
    s.prints(f"[Steve: Stopping the server]\nStopping server\nSaving worlds\nwait {seconds}\nexit 0")
    wait_for(lambda: s.d.proc.typed_stop.by == "Steve", 30)


def off_for_good(s, starts=1):
    d = s.d
    wait_for(lambda: not d.job and (not d.proc.running or s.starts() > starts), 30)
    time.sleep(1)
    assert d.state == "stopped" and s.starts() == starts and d.want_running is False and not d.crashes, d.last_job
    assert s.activity().count("server stopped: Steve used /stop in the game") == 1, s.activity()
    assert not (d.m.config.state_dir / "server-process.json").exists()
    (s.dir / "saving").unlink()


def test_the_world_is_still_being_saved_when_it_would_restart(server, monkeypatch):
    """/stop just before the end of a restart's warning, or of a scheduled one's (#626)."""
    d = server.d
    monkeypatch.setattr("craft_conductor.daemon.RESTART_WARNING", 1)
    d.players.add("Steve")
    assert server.c.post("/api/servers/alpha/server/restart", {"warn": True})[0] == 200
    wait_for(lambda: d.restart_warning is not None, 20)
    saves(server)
    off_for_good(server)
    assert d.last_job["name"] == "restart" and d.last_job["message"] == "stopped"


@pytest.mark.parametrize("before", [False, True])
def test_the_world_is_still_being_saved_at_a_scheduled_restart(server, monkeypatch, before):
    d = server.d
    monkeypatch.setattr(d.m, "countdown", lambda proc, reason, stopping=False: None if before else saves(server))
    if before:  # (it was used just before the countdown)
        saves(server)
    d.started_at, d._restart_owed = None, time.time() + 60
    off_for_good(server)
    assert d.last_job["name"] == "scheduled restart" and d.last_job["message"] == "stopped"


def test_restart_pressed_after_it_starts_the_server(server):
    """What was asked for last counts, however long the world takes to be saved, and once it's off too."""
    d = server.d
    d.players.add("Steve")
    saves(server)
    assert server.c.post("/api/servers/alpha/server/restart", {"warn": True})[0] == 200
    (server.dir / "saving").unlink()
    wait_for(lambda: not d.job and server.starts() == 2 and d.state == "running", 60)
    server.prints(f"[Steve: Stopping the server]\n{ENDS}")
    wait_for(lambda: d.state == "stopped" and not d.want_running, 30)
    assert server.c.post("/api/servers/alpha/server/restart", {"warn": True})[0] == 200
    wait_for(lambda: not d.job and server.starts() == 3 and d.state == "running", 60)


@pytest.mark.parametrize("works", [True, False])
def test_the_world_is_still_being_saved_when_its_modpack_is_updated(server, modrinth, monkeypatch, works):
    from types import SimpleNamespace as N
    from craft_conductor import packupdate
    d = server.d
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    monkeypatch.setattr(d.m, "countdown", lambda proc, reason, stopping=False: (saves(server), (server.dir / "saving").unlink()))

    def write():
        if not works:
            raise OSError("no")
    change = N(p=N(minecraft="1.21.1", new=N(name="Pack 2", version="V2")), aside=[], world=False,
               settings=lambda: None, write=write, undo=lambda: None, done=lambda: None)
    said = []

    def job():
        try:
            said.append(packupdate._update(d, change))
        except packupdate.ModpackError as e:
            said.append(str(e))
    assert d.submit("pack update", job)
    wait_for(lambda: said and not d.job, 60)
    assert said[0].startswith("Updated the pack" if works else "Update failed"), said
    assert d.state == "stopped", d.state
    (server.dir / "saving").write_text("")
    off_for_good(server, starts=2)  # (what went in was tried; or the version from before was started again)


def test_what_comes_after_leaves_it_off(server, modrinth, monkeypatch):
    d = server.d
    # A restart at a set time, while players are warned.
    countdown = d.m.countdown

    def told_meanwhile(proc, reason, stopping=False):
        proc.send("stop")
        wait_for(lambda: not proc.running)
    monkeypatch.setattr(d.m, "countdown", told_meanwhile)
    d._restart_owed = time.time() + 60
    d.started_at = None
    wait_for(lambda: d.last_job and d.last_job["name"] == "scheduled restart" and not d.job, 60)
    assert d.state == "stopped" and server.starts() == 1 and not d.want_running
    # Its running hours: they go on, and don't start it.
    sch = d.m.config.schedule
    sch.hours_on, sch.hours, d._hours_was_on = True, [{"days": "mon,tue,wed,thu,fri,sat,sun", "from": "00:00", "to": "24:00"}], True
    monkeypatch.setattr("craft_conductor.schedule.hours_on_at", lambda hours, now: True)
    d._run_hours(datetime.datetime.now(), True)
    assert not d.job and d.state == "stopped"
    sch.hours_on = False
    # An update that warned the players when it was used: the update goes in, and the server is off after it.
    server.start()
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    message = d.check_for_updates(force=True)
    assert message.startswith("updated: ") and [m.key for m in d.m.lock.mods] == ["modrinth:AAA"], message
    assert d.state == "stopped" and not d.want_running
    monkeypatch.setattr(d.m, "countdown", countdown)


def test_without_a_control_panel_it_closes(server):
    """`craft-conductor run` in a terminal: nothing is left that could start the server again."""
    d = server.d
    d.web_enabled = False
    del d.stop_requested.wait
    d.stop_requested, real = type(d.stop_requested)(), d.stop_requested
    d.stop_requested.wait = real.wait
    try:
        d.send_command("stop")
        wait_for(lambda: d.stop_requested.is_set(), 30)
        assert d.exit_code == 0 and d.state == "stopped"
    finally:
        d.web_enabled = True
