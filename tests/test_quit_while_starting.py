"""#619: Craft Conductor closing while a server is starting: no Minecraft stays on, whatever was starting it."""

import textwrap
import threading
import time

import pytest

import craft_conductor.daemon as daemonmod
from craft_conductor import preview, rehearsal, trial
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.manager import ClosingDown
from craft_conductor.process import ServerProcess

import conftest
from test_manager import manager, update
from test_web import wait_for

# The fake server, taking its time to start: it comes up once there's a file "go", or ends without having with a file "end".
SLOW = textwrap.dedent("""\
    import pathlib, sys, time
    pathlib.Path("launched").write_text("x")
    until = time.time() + 60
    while not pathlib.Path("go").exists():
        time.sleep(0.05)
        if pathlib.Path("end").exists() or time.time() > until:
            sys.exit(1)
""") + conftest.FAKE_SERVER


@pytest.fixture
def m(make_config, http, modrinth, monkeypatch):
    """A stopped server's Manager; every process it launches is in ``started``."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    assert update(m).ok
    m.started = []
    real = ServerProcess.start

    def start(self):
        real(self)
        m.started.append(self)
    monkeypatch.setattr(ServerProcess, "start", start)
    yield m
    (m.server_dir / "end").write_text("")
    for p in m.started:
        if p.running:
            p.stop(5)


def slow(m):
    (m.server_dir / "fake_server.py").write_text(SLOW)
    return lambda: (m.server_dir / "launched").exists()


def close(m, how, then: str = "") -> None:
    """Craft Conductor closes (``how``: its part of that for this server). Meanwhile, half a second later, the
    server that's starting comes up (``then`` "go") or ends without having ("end")."""
    t = threading.Thread(target=how, daemon=True)
    t.start()
    if then:
        time.sleep(0.5)
        (m.server_dir / then).write_text("")
    t.join(45)
    assert not t.is_alive()


def finished(d):
    wait_for(lambda: d.job is None, timeout=30)
    return d.last_job


def test_a_start_that_had_not_come_to_java_yet(m, monkeypatch):
    d, there, go = Daemon(m, autostart=False), threading.Event(), threading.Event()
    monkeypatch.setattr(m, "recover", lambda: (there.set(), go.wait(20)))  # (on the way to starting it)
    d.submit("start", d.start_server)
    assert there.wait(20)
    close(m, d._close_server)
    go.set()
    job = finished(d)
    assert not m.started and job["message"] == "not started: Craft Conductor is closing"
    assert d.problem is None and not list(m.config.state_dir.glob("logs/*.txt"))  # (nothing went wrong)


@pytest.mark.parametrize("press", ["start", "restart"])
def test_a_start_that_is_under_way_is_stopped(m, press):
    d = Daemon(m, autostart=False)
    if press == "restart":
        d.start_server()
    launched = slow(m)
    d.submit(press, d.start_server if press == "start" else d.restart_server)
    wait_for(launched, timeout=20)
    close(m, d._close_server, "go")
    assert not m.started[-1].running
    finished(d)
    assert not (m.config.state_dir / "server-process.json").exists() and d.problem is None


def test_an_update_that_is_being_tried_is_taken_back(m, modrinth):
    """Its start is cut short, or never made: the files are as before, and it isn't kept from being tried again."""
    d = Daemon(m, autostart=False)
    d.want_running = True
    modrinth.version("AAA", "1.1", ["1.21.1"])
    before = {p.name: p.read_bytes() for p in m.mods_dir.glob("*.jar")}
    said = []
    m.notifier.listeners.append(said.append)
    launched = slow(m)
    d.submit("update", d.check_for_updates, True)
    wait_for(launched, timeout=30)
    close(m, d._close_server, "end")
    assert not m.started[-1].running and d.job is None  # (closing waited for the files)
    assert {p.name: p.read_bytes() for p in m.mods_dir.glob("*.jar")} == before
    assert "Craft Conductor is closing" in d.last_job["message"]
    assert not m.lock.failed_plans and not m.journal_path.exists() and not any("failed" in s for s in said)


def test_closing_leaves_nothing_of_the_restart_after_a_crash(m, monkeypatch):
    d = Daemon(m, autostart=False)
    d.web_enabled = True
    d.stop_requested = type("Now", (threading.Event,), {"wait": lambda self, t=None: False})()  # (no pause before it)
    d.start_server()
    launched = slow(m)
    d.proc.proc.kill()
    d.proc.proc.wait(10)
    d._handle_crash()
    wait_for(launched, timeout=20)
    close(m, d._close_server, "end")
    assert len(m.started) == 2 and not m.started[-1].running


def test_a_server_that_opens_with_craft_conductor(m):
    """Quit straight after opening: the server that starts by itself is stopped too."""
    launched = slow(m)
    d = Daemon(m, tick=0.05, autostart=True, hub_managed=True)
    d.web_enabled = True
    from craft_conductor import notice
    notice.accept(m.config.root)
    t = threading.Thread(target=d.run, daemon=True)
    t.start()
    wait_for(launched, timeout=20)
    close(m, lambda: (d.stop_requested.set(), t.join(40)), "go")
    assert not t.is_alive() and not m.started[-1].running


@pytest.mark.parametrize("what", ["a mod test", "an update's copy", "a map"])
def test_throwaway_servers(m, what):
    """The servers Craft Conductor makes for a while: stopped while they start, and not started after."""
    launched = slow(m)
    if what == "a mod test":
        job = trial.Trial.__new__(trial.Trial)
        job.cancel, job.proc, job.m = threading.Event(), None, m
        m.on_process = lambda p: setattr(job, "proc", p)
        start, stop = m.start_server, job.stop
    elif what == "an update's copy":
        job = rehearsal.Rehearsal.__new__(rehearsal.Rehearsal)
        job.cancel, job.proc, job.copy = threading.Event(), None, m
        m.on_process = lambda p: setattr(job, "proc", p)
        start, stop = m.start_server, job.close
    else:
        job = preview.MapSession(None, "0" * 12, m, None)
        start, stop = lambda: job.generate(None, 16), job.close
    came = []

    def run():
        try:
            start()
        except (ClosingDown, InterruptedError) as e:
            came.append(e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    wait_for(launched, timeout=20)
    close(m, stop, "end")
    t.join(20)
    assert came and not m.started[-1].running
    run()
    assert len(came) == 2 and len(m.started) == 1


def test_the_control_panel_waits_long_enough(hub_env, monkeypatch):
    """A server that's still starting may take its whole time to come up, and as long again to stop."""
    hub, _ = hub_env
    d = hub.get("alpha")
    d.m.config.server.stop_timeout = 100
    waits = []

    class Thread:
        def join(self, timeout=None):
            waits.append(timeout)
    monkeypatch.setattr(hub, "_threads", {"alpha": Thread()})
    was = d.stop_requested
    d.stop_requested = threading.Event()
    hub._stop_all()
    d.stop_requested = was
    assert waits[0] > 2 * 100 + daemonmod.CLOSE_WAIT
