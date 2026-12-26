"""#609: Craft Conductor ended by force leaves its Minecraft running. The next one notices, says so, ends it so that the
world is saved, and until then touches none of the server's files."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import access, backup, cli, config as configmod, doctor, leftover, lock as lockmod, schedule, snapshots, uninstall
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon, stop_request_path
from craft_conductor.discord import status_embed
from craft_conductor.java import process_mark
from craft_conductor.manager import LeftRunning, UpgradeError
from craft_conductor.web import NOT_WHILE_LEFT_RUNNING
from test_cli_uninstall import TOML, _answers, home  # noqa: F401  (home: the fixture)
from test_hub import login
from test_manager import manager, update
from test_web import wait_for
from test_web_uninstall import _finish, uhub  # noqa: F401  (uhub: the fixture)

SRC = Path(leftover.__file__).parents[1]
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
PYTHON = getattr(sys, "_base_executable", sys.executable)  # (a venv's own starts another process)

# Told to end (Ctrl+C in its console, SIGTERM), it saves the world first, as Minecraft does. "deaf": it hangs.
MINECRAFT = textwrap.dedent("""\
    import os, pathlib, signal, sys, time
    world = pathlib.Path("world")
    world.mkdir(exist_ok=True)

    def end(*_):
        if "deaf" not in sys.argv:
            (world / "level.dat").write_text("saved as it ended")
            os._exit(0)
    signal.signal(signal.SIGINT, end)
    signal.signal(signal.SIGTERM, end)
    print('[12:00:01] [Server thread/INFO]: Done (0.1s)! For help, type "help"', flush=True)
    until = time.time() + 300
    while time.time() < until:
        time.sleep(0.05)
    """)

# The Craft Conductor that starts it and is ended by force.
PANEL = textwrap.dedent("""\
    import os, sys
    from pathlib import Path
    from craft_conductor import leftover
    from craft_conductor.process import ServerProcess
    state, server = Path(sys.argv[1]), Path(sys.argv[2])
    leftover.hear_ctrl_c()
    p = ServerProcess(sys.argv[3:], server, echo=False)
    p.start()
    assert p.wait_ready(60), p.tail(20)
    leftover.note(state, server, p.proc.pid)
    print(p.proc.pid, flush=True)
    os._exit(1)
    """)


@pytest.fixture(autouse=True)
def no_browser(monkeypatch):
    """Whatever a process started here does, no page opens in this computer's browser."""
    monkeypatch.setenv("BROWSER", PYTHON.replace("python.exe", "pythonw.exe") if os.name == "nt" else "true")


@pytest.fixture
def leave():
    """leave(root folder, *words): a server's Minecraft, left running by a Craft Conductor that's gone. Its number."""
    left = []

    def start(root, *words):
        server, state = root / "server", root / ".craft-conductor"
        server.mkdir(parents=True, exist_ok=True)
        (server / "minecraft.py").write_text(MINECRAFT)
        done = subprocess.run([PYTHON, "-c", PANEL, str(state), str(server), PYTHON, "minecraft.py", *words], capture_output=True,
                              text=True, timeout=120, env={**os.environ, "PYTHONPATH": str(SRC)}, **NO_WINDOW)
        assert done.returncode == 1 and done.stdout.strip(), done.stderr
        pid = int(done.stdout)
        left.append((pid, process_mark(pid)))
        assert left[-1][1]
        return pid
    yield start
    for pid, mark in left:
        leftover.end_now(leftover.Leftover(pid, mark, 0.0))


def find(root):
    return leftover.find(root / ".craft-conductor", root / "server")


# ------------------------------------------------------------------ which process it is
def test_it_is_noticed_and_only_that_one(tmp_path, leave):
    a, b = tmp_path / "a", tmp_path / "b"
    pids = [leave(a), leave(b)]  # (two servers, each with its own)
    assert [find(a).pid, find(b).pid] == pids
    note = a / ".craft-conductor" / leftover.NOTE
    said = json.loads(note.read_text())
    # a copy of the server, with its note: not that server's
    (tmp_path / "copy" / ".craft-conductor").mkdir(parents=True)
    (tmp_path / "copy" / ".craft-conductor" / leftover.NOTE).write_text(note.read_text())
    assert find(tmp_path / "copy") is None
    # another program, or one looked after by a Craft Conductor in another window
    for change in ({"program": "C:/other/java.exe"}, {"by": {"pid": os.getppid(), "mark": process_mark(os.getppid()), "run": "other"}}):
        note.write_text(json.dumps({**said, **change}))
        assert find(a) is None and note.exists()
    for damaged in ("", "[]", "{}", '{"pid": "x"}'):
        note.write_text(damaged)
        assert find(a) is None


def test_a_number_another_program_has_now_is_left_alone(tmp_path):
    """After a restart (of the computer, or of a container, which starts with the same low numbers), the noted number
    is another program's: nothing is left running, and nobody ends that program."""
    root = tmp_path / "a"
    (root / "server").mkdir(parents=True)
    other = subprocess.Popen([PYTHON, "-c", "import time; time.sleep(120)"], **NO_WINDOW)
    try:
        leftover.note(root / ".craft-conductor", root / "server", other.pid)
        note = root / ".craft-conductor" / leftover.NOTE
        said = json.loads(note.read_text())
        assert find(root) is None  # (this Craft Conductor's own: not left by anyone)
        note.write_text(json.dumps({**said, "mark": said["mark"] + "1", "by": {"pid": 999999, "mark": "x", "run": "x"}}))
        env = {**os.environ, "PYTHONPATH": str(SRC), leftover.ASK_ENV: json.dumps([str(note.parent), str(root / "server"), os.getpid()])}
        assert subprocess.run([PYTHON, "-m", "craft_conductor", "--version"], env=env, timeout=60, **NO_WINDOW).returncode == 2  # (the helper looks for itself)
        assert find(root) is None and not note.exists()
        leftover.end_now(leftover.Leftover(other.pid, said["mark"] + "1", 0.0))
        time.sleep(0.5)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait(10)


def test_a_process_has_the_same_mark_each_time():
    me = process_mark(os.getpid())
    assert me and me == process_mark(os.getpid())
    # (one that starts later: the program that started this one can have the very same start, to the hundredth of a second)
    other = subprocess.Popen([PYTHON, "-c", "input()"], stdin=subprocess.PIPE, **NO_WINDOW)
    try:
        assert process_mark(other.pid) not in ("", me)
    finally:
        other.communicate(b"\n", timeout=30)
    assert process_mark(other.pid) != me and process_mark(999_999_999) == ""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="how Linux tells")
def test_on_linux_the_boot_counts_not_the_clock():
    assert process_mark(os.getpid()).startswith("linux " + Path("/proc/sys/kernel/random/boot_id").read_text().strip())


# ------------------------------------------------------------------ ending it
def test_told_to_stop_it_saves_the_world(tmp_path, leave):
    root = tmp_path / "a"
    leave(root)
    left, heard = find(root), []
    before = signal.signal(signal.SIGINT, lambda *_: heard.append("Ctrl+C"))
    try:
        assert leftover.ask(left, root / ".craft-conductor", root / "server") and leftover.wait(left, 30)
        time.sleep(0.2)
    finally:
        signal.signal(signal.SIGINT, before)
    assert (root / "server" / "world" / "level.dat").read_text() == "saved as it ended"
    assert not heard  # (Craft Conductor itself never gets it)
    assert find(root) is None and not (root / ".craft-conductor" / leftover.NOTE).exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows needs the helper")
def test_the_helper_can_never_open_a_control_panel(tmp_path, monkeypatch):
    """An older copy doesn't know what it's asked for: with no command it would start a panel and the browser."""
    ran = []
    monkeypatch.setattr(leftover.subprocess, "run",
                        lambda argv, **kw: ran.append((argv, kw)) or SimpleNamespace(returncode=0))
    monkeypatch.setattr(leftover.Leftover, "runs", lambda self: True)
    leftover.ask(leftover.Leftover(1, "x", 0.0), tmp_path, tmp_path)
    (argv, kw), = ran
    assert argv[-1] == "--version" and kw["env"]["PYTHONPATH"].split(os.pathsep)[0] == str(SRC)
    assert kw["creationflags"] & subprocess.CREATE_NO_WINDOW


# ------------------------------------------------------------------ the server's files meanwhile
@pytest.fixture
def server(make_config, http, modrinth):
    modrinth.project("AAA", "goodmod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    assert update(m).ok
    return m


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_nothing_is_written_while_it_runs(server, modrinth, leave):
    m, root = server, server.config.root
    note = root / ".craft-conductor" / leftover.NOTE
    assert not note.exists()  # (stopped as usual after the install's test start: no note stays)
    leave(root)
    modrinth.version("AAA", "1.1", ["1.21.1"])
    before = files(root)
    r = update(m)
    assert not r.ok and r.message == LeftRunning.WORDS
    for write in (m.start_server, m.recover):
        with pytest.raises(LeftRunning):
            write()
    d = Daemon(m)
    assert d.state == "still running"
    for job in (d.start_server, d.backup_now, lambda: d.check_for_updates(force=True)):
        with pytest.raises(LeftRunning):
            job()
    assert d.check_for_updates(allow_stopped=True).startswith("update available: it waits")  # (automatic: no error each time)
    assert files(root) == before


def test_what_starts_by_itself_waits(server, leave, monkeypatch):
    """Its hours, the timed backup: kept until that Minecraft has stopped, not failed; Stop in its hours stays stopped."""
    m = server
    leave(m.config.root)
    d = Daemon(m, autostart=False)
    asked = []
    monkeypatch.setattr(d, "submit", lambda name, *a: asked.append(name) or True)
    m.config.schedule.hours, m.config.schedule.hours_on = [{"x": 1}], True
    monkeypatch.setattr(schedule, "hours_on_at", lambda hours, now: True)
    d._backup_owed = True
    d._run_schedules()
    assert asked == [] and d._backup_owed
    assert "saved the world" in d.stop_server()
    d._run_schedules()
    assert asked == ["scheduled backup"]  # (and no "scheduled start": it was stopped by hand)


# ------------------------------------------------------------------ an update cut off half-way
def cut_off(m, monkeypatch):
    """An update that Craft Conductor was ended in the middle of, as its new version starts."""
    class Ended(BaseException):
        pass

    def killed(lock=None):
        raise Ended
    monkeypatch.setattr(m, "start_server", killed)
    decision, _ = m.check()
    with pytest.raises(Ended):
        m.apply(decision.plan)
    monkeypatch.undo()
    assert m.journal_path.exists()


def backups(m):
    return sorted(p.name for p in m.config.backups.dir.glob("*.tar.gz"))


def test_what_was_played_after_a_cut_off_update_is_kept(server, modrinth, http, monkeypatch):
    m = server
    world = m.server_dir / "world"
    world.mkdir()
    (world / "level.dat").write_text("before the update")
    os.utime(world / "level.dat", (time.time() - 3600,) * 2)
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cut_off(m, monkeypatch)
    (world / "level.dat").write_text("played on for hours")
    fresh = manager(configmod.load(m.config.root), http, ["1.21.1"])
    put_back = backup.restore
    # (the first goes can't put the backup back: a file is in use)
    monkeypatch.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(backup.RestoreError("in use")))
    for _ in range(2):
        with pytest.raises(UpgradeError):
            fresh.recover()
    monkeypatch.setattr(backup, "restore", put_back)
    said = fresh.recover()
    kept = [n for n in backups(m) if "world-before-putting-back" in n]
    assert len(kept) == 1 and kept[0] in said
    assert (world / "level.dat").read_text() == "before the update"
    assert (m.server_dir / "mods" / "AAA-1.0.jar").exists() and not (m.server_dir / "mods" / "AAA-1.1.jar").exists()
    with tarfile.open(m.config.backups.dir / kept[0]) as tar:
        assert tar.extractfile("server/world/level.dat").read() == b"played on for hours"
    # (and it can be put back, as any backup: the world, and the rest stays)
    snapshots.roll_back(m.config.backups.dir / kept[0], fresh)
    assert (world / "level.dat").read_text() == "played on for hours"
    assert (m.server_dir / "mods" / "AAA-1.0.jar").exists()


def test_a_world_that_did_not_change_needs_no_copy(server, modrinth, http, monkeypatch):
    m = server
    world = m.server_dir / "world"
    (world / "datapacks").mkdir(parents=True)
    (world / "level.dat").write_text("before the update")
    os.utime(world / "level.dat", (time.time() - 3600,) * 2)
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cut_off(m, monkeypatch)
    (world / "datapacks" / "new.zip").write_text("(an update puts them there)")
    assert manager(configmod.load(m.config.root), http, ["1.21.1"]).recover()
    assert not [n for n in backups(m) if "putting-back" in n]


def test_it_stays_as_it_is_when_the_world_cannot_be_copied(server, modrinth, http, monkeypatch):
    m = server
    world = m.server_dir / "world"
    world.mkdir()
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cut_off(m, monkeypatch)
    (world / "level.dat").write_text("played on for hours")
    monkeypatch.setattr(backup, "create", lambda *a, **kw: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    fresh = manager(configmod.load(m.config.root), http, ["1.21.1"])
    with pytest.raises(UpgradeError, match="played on since"):
        fresh.recover()
    assert (world / "level.dat").read_text() == "played on for hours" and fresh.journal_path.exists()


# ... or its backup couldn't be put back, and a world was copied there by hand (#680)
A_YEAR_AGO = time.time() - 365 * 86400


def copied_in(server_dir: Path, name: str) -> dict[str, bytes]:
    """A world of the person's own, copied there as Explorer does it: its files keep their dates. Its files."""
    files = {f"{name}/level.dat": b"by hand", f"{name}/region/r.7.7.mca": b"built for a year"}
    for rel, data in files.items():
        path = server_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        os.utime(path, (A_YEAR_AGO,) * 2)
    return files


def not_put_back(m, monkeypatch) -> None:
    """An update failed at its start, which had written to the world by then, and the disk was too full to put its backup back."""
    def start(lock=None):
        world = m.server_dir / "world"
        world.mkdir(exist_ok=True)
        (world / "level.dat").write_text("opened by the new version")
        raise UpgradeError("it stopped")
    decision, _ = m.check()
    with monkeypatch.context() as mp:
        mp.setattr(m, "start_server", start)
        mp.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        result = m.apply(decision.plan)
    assert not result.ok and "putting the backup" in result.message.lower() and m.journal_path.exists(), result.message


def put_back_later(m, http) -> tuple[str, list[dict[str, bytes]]]:
    """What's said, and what's in each backup of the world as it was."""
    said, kept = manager(configmod.load(m.config.root), http, ["1.21.1"]).recover(), []
    for name in (n for n in backups(m) if "world-before-putting-back" in n):
        with tarfile.open(m.config.backups.dir / name) as tar:
            kept.append({x.name.removeprefix("server/"): tar.extractfile(x).read() for x in tar if x.isfile()})
    return said, kept


@pytest.mark.parametrize("cut", [False, True], ids=["it failed", "it was cut off"])
@pytest.mark.parametrize("had_one", [False, True], ids=["no world before", "over the world before"])
@pytest.mark.parametrize("name", ["world", "world_nether", "Our Castle"])
def test_a_world_copied_there_by_hand_is_kept(server, modrinth, http, monkeypatch, name, had_one, cut):
    m = server
    if had_one:
        (m.server_dir / "world").mkdir()
        (m.server_dir / "world" / "level.dat").write_text("before the update")
    modrinth.version("AAA", "1.1", ["1.21.1"])
    (cut_off if cut else not_put_back)(m, monkeypatch)
    mine = copied_in(m.server_dir, name)
    said, kept = put_back_later(m, http)
    assert len(kept) == 1 and mine.items() <= kept[0].items(), kept
    assert "The world had changed since: as it was, it's in the backup" in said
    # (one by a name of its own stays in the folder too, #689: the server's own are as they were)
    assert (m.server_dir / name / "region").exists() == (name == "Our Castle")
    assert (m.server_dir / "mods" / "AAA-1.0.jar").exists()
    assert (m.server_dir / "world" / "level.dat").exists() == had_one


# What else a person can have put there: Windows' "Extract all", a world among others, only a part of one, a zip, anything.
PUT = {"a folder in a folder": "Castle/Castle/level.dat", "among saves": "saves/Castle/level.dat", "deeper": "Stuff/mine/saves/Castle/level.dat",
       "a game's whole folder": ".minecraft/saves/Castle/level.dat", "without a level.dat": "Castle/region/r.7.7.mca",
       "only level.dat_old": "Castle/level.dat_old", "a zip": "Castle.zip", "a zip in a folder": "Castle/Castle.zip", "a build": "tower.schem"}


def test_the_backup_with_what_was_played_is_named(server, modrinth, http, monkeypatch):
    """Ended once more when the backup from before the update was back already: the next start makes one more of the world,
    as it's another one than was played, and named only that."""
    m = server
    copied_in(m.server_dir, "world")
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cut_off(m, monkeypatch)
    (m.server_dir / "world" / "level.dat").write_bytes(b"played on for hours")

    class Ended(BaseException):
        pass
    for _ in range(2):  # (also when that happens twice)
        with monkeypatch.context() as mp:
            mp.setattr(backup, "rmtree", lambda *a, **k: (_ for _ in ()).throw(Ended))
            with pytest.raises(Ended):
                manager(configmod.load(m.config.root), http, ["1.21.1"]).recover()
        assert (m.server_dir / "world" / "level.dat").read_bytes() == b"by hand"
        for name in (".restoring", ".replaced"):
            shutil.rmtree(m.server_dir.with_name(m.server_dir.name + name), ignore_errors=True)
    said, kept = put_back_later(m, http)
    names = [n for n in backups(m) if "world-before-putting-back" in n]
    assert [x["world/level.dat"] for x in kept] == [b"played on for hours", b"by hand"]
    assert f"The world had changed since: as it was, it's in the backup {names[0]}, {names[1]}" in said, said
    assert (m.server_dir / "world" / "level.dat").read_bytes() == b"by hand"


@pytest.mark.parametrize("cut", [False, True], ids=["it failed", "it was cut off"])
@pytest.mark.parametrize("rel", PUT.values(), ids=PUT)
def test_whatever_is_put_there_is_kept(server, modrinth, http, monkeypatch, rel, cut):
    m = server
    (m.server_dir / "world").mkdir()
    (m.server_dir / "world" / "level.dat").write_text("before the update")
    modrinth.version("AAA", "1.1", ["1.21.1"])
    (cut_off if cut else not_put_back)(m, monkeypatch)
    mine = m.server_dir / rel
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_bytes(b"mine")
    os.utime(mine, (A_YEAR_AGO,) * 2)
    said, kept = put_back_later(m, http)
    assert len(kept) == 1 and kept[0].get(rel) == b"mine" and "it's in the backup" in said, (said, [list(x) for x in kept])
    stays = rel in ("Castle/Castle/level.dat", "saves/Castle/level.dat", ".minecraft/saves/Castle/level.dat", "Castle/level.dat_old", "Castle.zip")
    assert mine.exists() == stays  # (worlds and zips, #689)
    assert (m.server_dir / "world" / "level.dat").read_text() == "before the update"


@pytest.mark.parametrize("cut", [False, True], ids=["it failed", "it was cut off"])
def test_nothing_is_put_there(server, modrinth, http, monkeypatch, cut):
    """A start that failed may have written to the world: that's a copy, too (when in doubt). One that was cut off before it isn't."""
    m = server
    modrinth.version("AAA", "1.1", ["1.21.1"])
    (cut_off if cut else not_put_back)(m, monkeypatch)
    (m.server_dir / "libraries").mkdir(exist_ok=True)
    (m.server_dir / "libraries" / "new.jar").write_text("(an update puts them there)")
    said, kept = put_back_later(m, http)
    assert len(kept) == (not cut) and "was put back" in said and ("had changed" in said) == (not cut)
    assert not (m.server_dir / "world").exists()


@pytest.mark.parametrize("since", [False, True], ids=["there all along", "put there since"])
def test_a_folder_that_cannot_be_looked_into(server, modrinth, http, monkeypatch, since):
    """The worlds beside it were forgotten with it. It counts as changed itself, once."""
    m, scandir = server, os.scandir
    locked = m.server_dir / "Locked"

    def refuse(path="."):
        if str(path) == str(locked):
            raise PermissionError(13, "Permission denied", str(path))
        return scandir(path)
    if not since:
        locked.mkdir()
    (m.server_dir / "world").mkdir()
    (m.server_dir / "world" / "level.dat").write_text("before the update")
    modrinth.version("AAA", "1.1", ["1.21.1"])
    monkeypatch.setattr(os, "scandir", refuse)
    with monkeypatch.context() as mp:
        cut_off(m, mp)
    locked.mkdir(exist_ok=True)
    if not since:
        (m.server_dir / "world" / "level.dat").write_text("played on")
    with monkeypatch.context() as mp:
        mp.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(backup.RestoreError("in use")))
        for _ in range(2):
            with pytest.raises(UpgradeError, match="in use"):
                put_back_later(m, http)
    monkeypatch.setattr(os, "scandir", scandir)
    kept = [n for n in backups(m) if "world-before-putting-back" in n]
    assert len(kept) == 1
    with tarfile.open(m.config.backups.dir / kept[0]) as tar:
        assert tar.extractfile("server/world/level.dat").read() == (b"before the update" if since else b"played on")


def test_the_copy_was_deleted_before_the_backup_is_put_back(server, modrinth, http, monkeypatch):
    """To make room on the disk, say: what's in the server's folder is in no backup then."""
    m = server
    modrinth.version("AAA", "1.1", ["1.21.1"])
    not_put_back(m, monkeypatch)
    mine = copied_in(m.server_dir, "world")
    with monkeypatch.context() as mp:
        mp.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        with pytest.raises(UpgradeError):
            put_back_later(m, http)
    for name in (n for n in backups(m) if "world-before-putting-back" in n):
        (m.config.backups.dir / name).unlink()
    said, kept = put_back_later(m, http)
    assert len(kept) == 1 and mine.items() <= kept[0].items() and "it's in the backup" in said


def test_backups_kept_in_the_servers_own_folder_are_no_change(server, modrinth, http, monkeypatch):
    m = server
    m.config.backups.dir = m.server_dir / "my-backups"
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cut_off(m, monkeypatch)
    before = m._worlds()
    (m.config.backups.dir / "another.tar.gz").write_text("x")
    assert m._worlds() == before


def test_a_world_copied_there_stays_when_it_cannot_be_backed_up(server, modrinth, http, monkeypatch):
    m = server
    modrinth.version("AAA", "1.1", ["1.21.1"])
    not_put_back(m, monkeypatch)
    mine = copied_in(m.server_dir, "world")
    with monkeypatch.context() as mp:
        mp.setattr(backup, "create", lambda *a, **kw: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        with pytest.raises(UpgradeError, match="couldn't be backed up, so the backup .* wasn't put back"):
            put_back_later(m, http)
    assert m.journal_path.exists() and all((m.server_dir / rel).read_bytes() == data for rel, data in mine.items())
    assert len(put_back_later(m, http)[1]) == 1


def test_each_world_that_is_put_there_is_kept_once(server, modrinth, http, monkeypatch):
    """The backup can't be put back the next times either: another copy only for another world."""
    m = server
    modrinth.version("AAA", "1.1", ["1.21.1"])
    not_put_back(m, monkeypatch)
    with monkeypatch.context() as mp:
        mp.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(backup.RestoreError("in use")))
        for name in ("world", "Our Castle"):
            copied_in(m.server_dir, name)
            for _ in range(2):
                with pytest.raises(UpgradeError, match="in use"):
                    put_back_later(m, http)
    said, kept = put_back_later(m, http)
    assert len(kept) == 2 and "Our Castle/level.dat" not in kept[0] and "Our Castle/level.dat" in kept[1]


@pytest.mark.parametrize("played", [False, True])
def test_a_note_by_an_earlier_version_goes_by_the_dates(server, modrinth, http, monkeypatch, played):
    m = server
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cut_off(m, monkeypatch)
    note = json.loads(m.journal_path.read_text())
    del note["worlds"]
    m.journal_path.write_text(json.dumps(note))
    mine = copied_in(m.server_dir, "world")
    if played:
        os.utime(m.server_dir / "world" / "level.dat", (time.time() + 5,) * 2)
    kept = put_back_later(m, http)[1]
    assert len(kept) == played and all(mine.items() <= x.items() for x in kept)


# ------------------------------------------------------------------ in the control panel
def test_the_page_says_so_and_one_button_ends_it(hub_env, leave, monkeypatch):
    hub, c = hub_env
    login(c)
    d = hub.daemons["alpha"]
    root = d.m.config.root
    leave(root)
    before = {k: v for k, v in files(root / "server").items() if k != "world/level.dat"}
    s = c.get("/api/servers/alpha/status")[1]
    assert s["state"] == "still running"
    assert s["problem"]["kind"] == "left" and [a["kind"] for a in s["problem"]["actions"]] == ["end-left"]
    row = next(x for x in c.get("/api/hub")[1]["servers"] if x["id"] == "alpha")
    assert row["state"] == "still running" and "still running" in row["problem"]
    assert "🟢 **Alpha**" in status_embed([row])["description"]  # (people can join it)
    assert status_embed([row])["color"] == status_embed([{**row, "state": "running"}])["color"]
    assert row["players"] is None  # (not known: 0 would be nobody, and Stop wouldn't ask)

    # Nothing that writes the server's files, or copies them, whatever the page sends (an old one that's still open too)
    for path in NOT_WHILE_LEFT_RUNNING:
        if path in ("/api/mods/local",):  # (a file: sent another way)
            continue
        status, body, _ = c.post("/api/servers/alpha" + path.removeprefix("/api"), {})
        assert status == 409 and body["error"] == LeftRunning.WORDS, (path, status, body)
    for path, sent in (("/api/hub/delete", {"id": "alpha", "files": True}), ("/api/hub/delete", {"id": "alpha"})):
        status, body, _ = c.post(path, sent)
        assert status == 409 or "stop the server" in body.get("error", ""), body
    assert root.is_dir() and "alpha" in hub.daemons
    assert hub._busy({"alpha": d}) == ["Alpha is running"]
    assert {k: v for k, v in files(root / "server").items() if k != "world/level.dat"} == before
    assert c.post("/api/servers/alpha/updates/check", {})[0] == 200  # (looking is fine)
    wait_for(lambda: not d.job)

    # The pages that only knew "running" and "stopped" are told; what has to reach it says why it can't
    for page in ("players", "world/tools", "performance"):
        got = c.get(f"/api/servers/alpha/{page}")[1]
        assert got["left"] is True and got["running"] is False, (page, got)
    assert c.get("/api/servers/alpha/webmap")[1]["running"]  # (a map that doesn't answer isn't waiting for Start)
    for path, sent in (("command", {"command": "list"}), ("broadcast", {"message": "hi"}), ("world/rule", {"rule": "keepInventory", "value": "true"}),
                       ("world/border", {"diameter": 1000}), ("world/chunky", {"action": "start"}), ("performance/lag", {}), ("performance/spark", {})):
        status, body, _ = c.post(f"/api/servers/alpha/{path}", sent)
        assert status == 409 and body["error"] == LeftRunning.WORDS, (path, status, body)

    port = next(x for x in c.get("/api/servers/alpha/doctor")[1]["checks"] if x["id"] == "port")
    assert not port["action"] and "still running from before" in port["detail"]
    assert c.post("/api/servers/alpha/doctor/fix", {"action": "port"})[0] == 409

    for kind in ("end-left", "end-left-now"):  # (whoever may press Stop may end it)
        assert access.body_needs("/api/problem/fix", {"kind": kind}) == ["server.power"]
    assert c.post("/api/servers/alpha/problem/fix", {"kind": "end-left"})[0] == 200
    wait_for(lambda: not d.job and d.last_job["name"] == "stop", 60)
    assert d.last_job["ok"], d.last_job
    s = c.get("/api/servers/alpha/status")[1]
    assert s["state"] == "stopped" and s["problem"] is None
    assert not any(c.get(f"/api/servers/alpha/{page}")[1]["left"] for page in ("players", "world/tools", "performance"))
    assert (root / "server" / "world" / "level.dat").read_text() == "saved as it ended"
    assert c.post("/api/servers/alpha/server/start", {})[0] == 200
    wait_for(lambda: not d.job, 60)
    assert d.state == "running", d.last_job
    assert leftover._read(root / ".craft-conductor")["pid"] == d.proc.proc.pid
    c.post("/api/servers/alpha/server/stop", {})
    wait_for(lambda: not d.job and d.state == "stopped", 60)
    assert not (root / ".craft-conductor" / leftover.NOTE).exists()


def test_one_that_does_not_stop_is_ended_only_when_asked(hub_env, leave):
    hub, c = hub_env
    login(c)
    d = hub.daemons["alpha"]
    d.m.config.server.stop_timeout = 1.0
    pid = leave(d.m.config.root, "deaf")
    c.post("/api/servers/alpha/server/stop", {})
    wait_for(lambda: not d.job and d.last_job, 60)
    assert not d.last_job["ok"]
    problem = c.get("/api/servers/alpha/status")[1]["problem"]
    assert [a["kind"] for a in problem["actions"]] == ["end-left-now"] and "may be lost" in problem["words"]
    assert process_mark(pid)  # (nothing is killed by itself)
    assert c.post("/api/servers/alpha/problem/fix", {"kind": "end-left"})[0] == 409
    assert c.post("/api/servers/alpha/problem/fix", {"kind": "end-left-now"})[0] == 200
    wait_for(lambda: not d.job and d.last_job["ok"], 60)
    assert d.state == "stopped" and not process_mark(pid)


def test_quitting_leaves_it_and_its_note(server, leave):
    """Craft Conductor opened and quit again (or updated itself) while it runs: the next one still knows."""
    root = server.config.root
    pid = leave(root)
    d = Daemon(server, tick=0.05, autostart=False, hub_managed=True, server_id="x")
    d.stop_requested.set()
    d.run()
    assert find(root).pid == pid


def test_asked_to_stop_from_outside_it_ends_it(server, leave):
    """`craft-conductor stop`, and the uninstall, ask with a file."""
    root = server.config.root
    leave(root)
    d = Daemon(server, tick=0.05, autostart=False, hub_managed=True, server_id="x")
    stop_request_path(server).write_text("stop\nCraft Conductor is being removed")
    d._take_stop_request()
    assert find(root) is None and (root / "server" / "world" / "level.dat").read_text() == "saved as it ended"


def test_on_the_command_line(server, leave, capsys):
    root = server.config.root
    pid = leave(root)
    args = SimpleNamespace(root=root, quiet=True)
    assert cli.cmd_status(args) == 0
    assert f"still running from before (process {pid})" in capsys.readouterr().out
    assert cli.cmd_stop(args) == 0
    assert "stopped" in capsys.readouterr().out and find(root) is None
    assert cli.cmd_stop(args) == 1  # (as before: nothing runs)


def test_commands_leave_its_files_alone(server, modrinth, http, leave, capsys, monkeypatch):
    """This one has no port open, as Minecraft while it starts, and while it saves the world at the end."""
    root = server.config.root
    first = backup.create(server.server_dir, server.config.backups.dir, "day-one", [])
    leave(root)
    modrinth.version("AAA", "1.1", ["1.21.1"])
    monkeypatch.setattr(cli, "_manager", lambda args: manager(configmod.load(root), http, ["1.21.1"]))
    new = dict(loader="fabric", minecraft="1.21.1", accept_eula=True, force=True)
    before = files(root)
    for command, args in ((cli.cmd_update, dict(to=None, dry_run=False, yes=True)), (cli.cmd_restore, dict(archive=first.name, yes=True)),
                          (cli.cmd_backup, dict(list=False, label="manual")), (cli.cmd_player, dict(action="whitelist-on", name="", reason="")),
                          (cli.cmd_init, dict(server_dir=None, **new)), (cli.cmd_create, dict(dir=root, **new))):
        assert command(SimpleNamespace(root=root, quiet=True, **args)) == 1, command
        assert LeftRunning.WORDS in capsys.readouterr().out, command
        assert files(root) == before, command
    assert cli.cmd_backup(SimpleNamespace(root=root, quiet=True, list=True)) == 0  # (looking is fine)
    assert first.name in capsys.readouterr().out and find(root)
    assert cli.cmd_stop(SimpleNamespace(root=root, quiet=True)) == 0
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)  # (another server may run on this computer)
    assert cli.cmd_restore(SimpleNamespace(root=root, quiet=True, archive=first.name, yes=True)) == 0


# ------------------------------------------------------------------ an uninstall
@pytest.mark.parametrize("deaf", [False, True])
def test_the_page_uninstalls_with_one_left_running(uhub, leave, monkeypatch, deaf):
    """Listed, asked about, stopped so that its world is saved; one that doesn't stop is kept, whatever is ticked."""
    hub, c, runner, env, _ = uhub
    login(c)
    d = hub.get("alpha")
    root = d.m.config.root
    configmod.set_value(d.m.config.path, "server", "stop_timeout", '"2s"')
    d.m.config.server.stop_timeout = 2
    pid = leave(root, *(["deaf"] if deaf else []))
    plan = c.get("/api/hub/uninstall")[1]
    assert plan["running"] == [{"id": "alpha", "name": "Alpha", "players": None, "left": True}]
    ticked = {"password": "PASSWORD", "servers": True, "backups": True}
    status, body, _ = c.post("/api/hub/uninstall", ticked)
    assert status == 409 and body["confirm"] == "players" and body["error"].startswith("Players may still be on Alpha: "), body
    assert process_mark(pid) and not runner.calls
    monkeypatch.setattr(uninstall, "server_status", lambda root: None)  # (no port answers for it: what's noted decides)
    status, started, _ = c.post("/api/hub/uninstall", {**ticked, "stop_players": True})
    assert status == 200, started
    done = _finish(c, started["id"])
    assert done["state"] == "done", done
    assert bool(process_mark(pid)) == deaf == any(str(root) in line for line in done["report"]["failed"]), done
    assert runner.gone(root / "server" / "world") != deaf
    if not deaf:
        assert (root / "server" / "world" / "level.dat").read_text() == "saved as it ended"


@pytest.mark.parametrize("deaf", [False, True])
def test_the_command_uninstalls_with_one_left_running(home, leave, monkeypatch, capsys, deaf):
    (home.alpha / "craft-conductor.toml").write_text(TOML + '\n[server]\nstop_timeout = "2s"\n' if "[server]" not in TOML else
                                                     TOML.replace("[server]", '[server]\nstop_timeout = "2s"'), encoding="utf-8")
    pid = leave(home.alpha, *(["deaf"] if deaf else []))
    asked = _answers(monkeypatch, "y", "n")
    assert cli.main(["uninstall"]) == 1
    assert "Players may still be on the server in" in asked[1] and "alpha" in asked[1]
    out = capsys.readouterr().out
    assert "still running from before: its players can't be told first" in out and "Nothing was changed" in out
    assert "(players on them are told in game and given a minute, except where it says they can't be told):" in out
    assert process_mark(pid) and home.runner.calls == []
    assert cli.main(["uninstall", "--yes", "--delete-servers"]) == int(deaf)
    assert bool(process_mark(pid)) == deaf and home.runner.gone(home.alpha / "server" / "world") != deaf
    assert (f"the server in {home.alpha} is still running" in capsys.readouterr().out) == deaf


def test_check_my_setup_still_warns_about_another_program(server, monkeypatch):
    monkeypatch.setattr(doctor, "port_in_use", lambda port: True)
    port = next(c for c in doctor.run(server, "stopped") if c.id == "port")
    assert port.action == "port"
    assert lockmod.load(server.config.root).installed
