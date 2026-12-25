"""#611: the note of the process number stayed behind (the computer went off), and another program has that number now.
Craft Conductor opens all the same, `stop` asks nobody, and the server isn't "run by another window"."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import cli, config as configmod, daemon, hub as hubmod, rollback
from craft_conductor.daemon import drop_pid, note_pid, noted_pid, running_pid_in
from craft_conductor.uninstall import run_elsewhere
from test_hub import login
from test_web import wait_for

SRC = Path(hubmod.__file__).parents[1]
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
PYTHON = getattr(sys, "_base_executable", sys.executable)  # (a venv's own starts another process)
NOTE_AND_WAIT = "import sys, time; from pathlib import Path; from craft_conductor.daemon import note_pid; " \
                "note_pid(Path(sys.argv[1])); print('noted', flush=True); time.sleep(120)"


@pytest.fixture
def program():
    """program(): another program that runs; program(path): another Craft Conductor, which noted itself there."""
    started = []

    def start(note=None):
        argv = [PYTHON, "-c", NOTE_AND_WAIT, str(note)] if note else [PYTHON, "-c", "import time; print(1, flush=True); time.sleep(120)"]
        p = subprocess.Popen(argv, env={**os.environ, "PYTHONPATH": str(SRC)}, stdout=subprocess.PIPE, text=True, **NO_WINDOW)
        started.append(p)
        assert p.stdout.readline()
        return p
    yield start
    for p in started:
        p.kill()
        p.wait(10)
        p.stdout.close()


def before_it_went_off(path, number, earlier_version):
    """The note a Craft Conductor left when the computer went off, whose ``number`` is another program's now."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(number))
    if earlier_version:  # (which noted the number alone; the program that has it now started later)
        os.utime(path, (time.time() - 3600,) * 2)
    else:
        path.with_name(path.name + ".started").write_text(json.dumps({"pid": number, "mark": "that one's start"}))


OLD = pytest.mark.parametrize("earlier_version", [False, True], ids=["now", "earlier-version"])


@OLD
def test_another_programs_number_is_not_ours(tmp_path, program, earlier_version):
    other = program()
    note = tmp_path / ".craft-conductor" / "daemon.pid"
    before_it_went_off(note, other.pid, earlier_version)
    assert noted_pid(note) is None and running_pid_in(note.parent) is None
    assert not run_elsewhere(tmp_path)  # (the uninstall: it can be stopped, and removed)
    assert other.poll() is None


def test_one_that_runs_is_found(tmp_path, program):
    note = tmp_path / "daemon.pid"
    own = program(note)
    assert noted_pid(note) == own.pid == int(note.read_text())  # (a number alone, as earlier versions read it)
    mark = note.with_name("daemon.pid.started")
    said = mark.read_text()
    # an earlier version wrote the number after this one did (put back meanwhile): its note counts, not the start beside it
    mark.write_text(json.dumps({"pid": own.pid + 1, "mark": "another"}))
    assert noted_pid(note) == own.pid
    for damaged in ("", "[]", '{"pid": 1}'):
        mark.write_text(damaged)
        assert noted_pid(note) == own.pid
    mark.write_text(said)
    own.kill()
    own.wait(10)
    assert noted_pid(note) is None
    note_pid(note)
    assert noted_pid(note) == os.getpid()
    drop_pid(note)
    assert noted_pid(note) is None and not list(tmp_path.glob("daemon.pid*"))


@OLD
def test_stop_asks_nobody(tmp_path, program, monkeypatch, capsys, earlier_version):
    home = tmp_path / "home"
    monkeypatch.setenv("CRAFT_CONDUCTOR_HOME", str(home))
    other = program()
    before_it_went_off(hubmod.hub_pid_path(home), other.pid, earlier_version)
    (home / configmod.CONFIG_NAME).write_text(configmod.render_template("vanilla", "1.21.1"))
    assert hubmod.running_hub(home) is None
    assert cli.cmd_stop(SimpleNamespace(root=home, quiet=True)) == 1
    assert "asked Craft Conductor" not in capsys.readouterr().out
    assert not hubmod.hub_stop_path(home).exists() and other.poll() is None
    panel = program(hubmod.hub_pid_path(home))  # (one that runs is asked, as before)
    assert cli.cmd_stop(SimpleNamespace(root=home, quiet=True)) == 0
    assert f"asked Craft Conductor (pid {panel.pid})" in capsys.readouterr().out and hubmod.hub_stop_path(home).exists()


@OLD
def test_a_servers_own_note(hub_env, program, earlier_version):
    hub, c = hub_env
    login(c)
    alpha = hub.get("alpha").m.config.root
    for name in ("beta", "gamma"):
        shutil.copytree(alpha, alpha.with_name(name))
        drop_pid(alpha.with_name(name) / ".craft-conductor" / "daemon.pid")
    before_it_went_off(alpha.with_name("beta") / ".craft-conductor" / "daemon.pid", program().pid, earlier_version)
    program(alpha.with_name("gamma") / ".craft-conductor" / "daemon.pid")
    hub.scan()
    servers = lambda: {s["id"]: s for s in c.get("/api/hub")[1]["servers"]}  # noqa: E731
    wait_for(lambda: {"beta", "gamma"} <= set(servers()))
    assert servers()["beta"]["state"] == "stopped" and not servers()["beta"].get("problem")
    assert servers()["gamma"]["state"] == "unavailable"  # (that one really is run by another Craft Conductor)


def test_closing_leaves_no_note(hub_env):
    hub, _ = hub_env
    note = hubmod.hub_pid_path(hub.home)
    assert noted_pid(note) == os.getpid() and note.with_name("hub.pid.started").exists()
    d = hub.get("alpha")
    own = d.m.config.state_dir / "daemon.pid"
    wait_for(lambda: noted_pid(own) == os.getpid())
    hub.stop_requested.set()
    wait_for(lambda: not note.exists() and not own.exists(), 30)
    assert not note.with_name("hub.pid.started").exists() and not own.with_name("daemon.pid.started").exists()


@OLD
def test_an_update_put_back_ends_nobody_else(tmp_path, program, monkeypatch, earlier_version):
    """An update that didn't work: the version before it is put back, and the new copy ended, by its note."""
    ended = []
    monkeypatch.setattr(rollback, "_stop", lambda pid, **kw: ended.append(pid))
    monkeypatch.setattr(rollback, "restore", lambda backup: None)
    data = {"from": "0.31.4", "to": "0.31.5", "argv": ["craft-conductor"]}

    def put_back():
        ended.clear()
        assert rollback._revert(tmp_path, tmp_path, data, "it didn't start", time.time, time.sleep, lambda *a, **kw: None) == "reverted"
        return [pid for pid in ended if pid]
    before_it_went_off(tmp_path / "hub.pid", program().pid, earlier_version)
    assert put_back() == []
    copy = program(tmp_path / "hub.pid")  # (the new copy itself is still found, and ended)
    assert put_back() == [copy.pid]


ago = time.time() - 3600


def an_update(state, **said):
    """An update to 0.31.5 that restarted a while ago, as its file says it."""
    rollback._write(state / rollback.PENDING, {"from": "0.31.4", "to": "0.31.5", "argv": ["craft-conductor"], "started": ago,
                                               "restart_at": time.time() - 20, "confirmed": None, **said})


@pytest.fixture
def guard(monkeypatch):
    """guard(state): the guard of an update, with the version before it "put back". What it did, the numbers it ended,
    and the seconds it took."""
    monkeypatch.setattr(rollback, "restore", lambda backup: None)

    def run(state, **kw):
        ended, clock = [], [time.time()]
        monkeypatch.setattr(rollback, "_stop", lambda pid, **kw: ended.append(pid))
        said = rollback.guard(state, now=lambda: clock[0], sleep=lambda s: clock.append(clock.pop() + s), popen=lambda *a, **kw: None, **kw)
        return said, [pid for pid in ended if pid], clock[0] - time.time()
    return run


@OLD
@pytest.mark.parametrize("which", ["the copy that restarted", "the new copy", "the new copy, up"])
def test_an_updates_own_numbers_are_checked_too(tmp_path, program, guard, which, earlier_version):
    """The copy that restarted has ended since, and so has the new one: another program that got its number is left alone,
    and isn't taken for the new copy."""
    other = program()
    mark = {} if earlier_version else {"mark": "that one's start"}
    if which == "the copy that restarted":
        an_update(tmp_path, pid=other.pid, **mark)
        said, ended, took = guard(tmp_path)
        assert took > 150  # (nothing is known of the new copy: it had its time)
    elif which == "the new copy":
        an_update(tmp_path, pid=0)
        before_it_went_off(tmp_path / rollback.NEW_COPY, other.pid, earlier_version)
        said, ended, took = guard(tmp_path)
        assert took < 10
    else:
        an_update(tmp_path, pid=0, confirmed={"at": ago, "pid": other.pid, **mark})
        said, ended, took = guard(tmp_path)
        assert took < 10
    assert said == "reverted" and ended == [] and other.poll() is None
    assert not list(tmp_path.glob(rollback.NEW_COPY + "*"))


def test_a_new_copy_that_hangs_before_its_note_is_ended(tmp_path, program, guard):
    """It never got as far as hub.pid: the restart noted which process it started."""
    new = program()
    an_update(tmp_path, pid=0)
    rollback.note_new_copy(tmp_path, new.pid)
    said, ended, took = guard(tmp_path)
    assert (said, ended) == ("reverted", [new.pid]) and took > 150


def test_the_copy_that_never_restarted_is_ended(tmp_path, program, guard):
    old = program()
    rollback.write_pending(tmp_path, "0.31.4", "0.31.5", ["craft-conductor"], pid=old.pid)
    rollback.mark_restarting(tmp_path)  # (it hung there)
    assert guard(tmp_path)[:2] == ("reverted", [old.pid])


def test_one_that_cannot_be_told_apart_is_not_ended(tmp_path, program, guard, monkeypatch):
    new = program()
    an_update(tmp_path, pid=new.pid, mark="its start")
    (tmp_path / "hub.pid").write_text(str(new.pid))
    rollback.note_new_copy(tmp_path, new.pid)
    monkeypatch.setattr("craft_conductor.daemon.process_mark", lambda pid: None)
    monkeypatch.setattr("craft_conductor.java._started", lambda pid: None)
    said, ended, took = guard(tmp_path)
    assert (said, ended) == ("reverted", []) and took > 150  # (looked for, it counts as running: the new copy has its time)
    an_update(tmp_path, pid=0, confirmed={"at": time.time(), "pid": new.pid, "mark": "its start"})
    assert guard(tmp_path)[0] == "confirmed"


def test_a_restart_into_a_new_version_is_the_same_process(monkeypatch):
    """Outside Windows the process stays the same, but macOS then says another program's name after its start."""
    monkeypatch.setattr("craft_conductor.daemon.process_mark", lambda pid: "macos Thu Dec 24 09:46:01 2026 /venv/bin/python3.12")
    assert daemon.is_noted(os.getpid(), "macos Thu Dec 24 09:46:01 2026 /venv/bin/python", time.time())
    assert not daemon.is_noted(os.getpid(), "macos Thu Dec 24 09:46:00 2026 /venv/bin/python3.12", time.time())


def test_when_a_program_started_on_a_mac():
    """Read from what its ps says, so an earlier version's note (a number alone) can be told from another program there too."""
    from craft_conductor.java import _macos_started
    assert _macos_started("macos Thu Dec 24 09:46:01 2026 /venv/bin/python3.12") == 1798105561.0
    assert _macos_started("macos Fri Jan 1 00:00:00 2027 /Applications/An App.app/x") == 1798761600.0
    for unknown in ("", None, "macos", "macos /bin/x"):
        with pytest.raises(ValueError):
            _macos_started(unknown)
