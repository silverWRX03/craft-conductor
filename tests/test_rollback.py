"""An update that doesn't work puts the previous Craft Conductor back (rollback.py)."""

import errno
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from craft_conductor import rollback, selfupdate, service
from craft_conductor.selfupdate import Updater


# ------------------------------------------------------- keeping and restoring the previous version
def make_site(root: Path, version: str, body: str):
    pkg = root / "craft_conductor"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{version}"\n')
    (pkg / "core.py").write_text(body)
    info = root / f"craft_conductor-{version}.dist-info"
    info.mkdir(exist_ok=True)
    (info / "METADATA").write_text(f"Version: {version}\n")
    return pkg, info


def test_the_installed_package_is_put_back(tmp_path):
    site = tmp_path / "site-packages"
    pkg, info = make_site(site, "0.24.0", "OLD")
    backup = rollback.backup_dir(tmp_path / "state")
    rollback.keep_previous(backup, False, Path(sys.executable), "0.24.0", package=pkg, dist_info=info)
    # the update: files changed and added, the old metadata replaced by the new
    (pkg / "core.py").write_text("NEW")
    (pkg / "extra.py").write_text("new file")
    import shutil
    shutil.rmtree(info)
    make_site(site, "0.25.0", "NEW")
    assert rollback.restore(backup) == "Craft Conductor 0.24.0 is back"
    assert (pkg / "core.py").read_text() == "OLD" and not (pkg / "extra.py").exists()
    assert (pkg / "__init__.py").read_text() == '__version__ = "0.24.0"\n'
    assert sorted(p.name for p in site.glob("*.dist-info")) == ["craft_conductor-0.24.0.dist-info"]


def test_the_executable_is_put_back(tmp_path):
    exe = tmp_path / "craft-conductor-linux-x64"
    exe.write_bytes(b"old program")
    backup = rollback.backup_dir(tmp_path / "state")
    rollback.keep_previous(backup, True, exe, "0.24.0")
    exe.write_bytes(b"new program")
    rollback.restore(backup)
    assert exe.read_bytes() == b"old program" and os.access(exe, os.X_OK)


def test_nothing_kept_means_nothing_is_put_back(tmp_path):
    with pytest.raises(rollback.RollbackError, match="no kept copy"):
        rollback.restore(rollback.backup_dir(tmp_path))


# ------------------------------------------------------------------ trying the new version first
def said(version, code=0, err=""):
    return lambda argv, **kw: subprocess.CompletedProcess(argv, code, f"Craft Conductor {version}\n", err)


def test_the_new_version_must_start_and_say_what_it_is():
    rollback.check_new_version("9.9.9", said("9.9.9"))
    rollback.check_new_version("0.25.0b1", said("0.25.0-beta.1"))  # (the same version, spelled differently)
    with pytest.raises(rollback.RollbackError, match="it said 0.24.0, not 9.9.9"):
        rollback.check_new_version("9.9.9", said("0.24.0"))
    with pytest.raises(rollback.RollbackError, match="ImportError"):
        rollback.check_new_version("9.9.9", said("", 1, "ImportError: no module named x"))

    def hangs(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)
    with pytest.raises(rollback.RollbackError, match="couldn't be started"):
        rollback.check_new_version("9.9.9", hangs)


# --------------------------------------------------------------------------- the update's outcome
def test_the_outcome_is_announced_once(tmp_path):
    state = tmp_path
    rollback.write_pending(state, "0.24.0", "9.9.9", ["craft-conductor", "start"])
    assert rollback.settle(state, "0.24.0") is None  # (not the new copy, nothing to say yet)
    done = rollback.settle(state, "9.9.9")
    assert done["ok"] is True and done["to"] == "9.9.9"
    assert rollback.pending(state)["confirmed"]["pid"] == os.getpid()
    assert rollback.settle(state, "9.9.9") is None
    assert rollback.public(rollback.result(state))["ok"] is True and "announced" not in rollback.public(rollback.result(state))
    # a copy that was put back hears of the failure once
    rollback.record_result(state, False, "0.24.0", "9.9.9", "it didn't work", reverted=True)
    failed = rollback.settle(state, "0.24.0")
    assert failed["ok"] is False and failed["reverted"] is True
    assert rollback.settle(state, "0.24.0") is None


# --------------------------------------------------------------------------------- the guard
class Clock:
    def __init__(self):
        self.t = 1000.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def guarded(tmp_path, monkeypatch, **pending):
    """A state folder with a kept executable, an update to 9.9.9 pending, and a guard clock."""
    state = tmp_path / "state"
    exe = tmp_path / "craft-conductor"
    exe.write_bytes(b"old program")
    rollback.keep_previous(rollback.backup_dir(state), True, exe, "0.24.0")
    exe.write_bytes(b"new program")
    rollback.write_pending(state, "0.24.0", "9.9.9", [str(exe), "start"], pid=pending.pop("pid", os.getpid()))
    data = rollback.pending(state)
    data.update(pending)
    rollback._write(state / rollback.PENDING, data)
    stopped, started = [], []
    monkeypatch.setattr(rollback, "_stop", lambda pid, **kw: stopped.append(pid))
    return state, exe, Clock(), stopped, started


def run_guard(state, clock, started, **kw):
    return rollback.guard(state, now=clock.now, sleep=clock.sleep, popen=lambda argv, **k: started.append((argv, k)), **kw)


def test_a_new_copy_that_never_comes_up_is_replaced_by_the_previous_one(tmp_path, monkeypatch):
    clock = Clock()
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=Clock().t - 1)
    assert run_guard(state, clock, started, guard_seconds=180) == "reverted"
    assert exe.read_bytes() == b"old program"                       # the previous version is back...
    assert started[0][0] == [str(exe), "start"]                     # ...and started again, as before
    assert started[0][1]["env"][selfupdate.RESTARTED_ENV] == "1"    # (no new browser tab for that either)
    out = rollback.result(state)
    assert out["ok"] is False and out["reverted"] is True and "0.24.0 is back" in out["message"]
    assert rollback.pending(state) is None and stopped                 # the broken copy was stopped first


def test_a_new_copy_that_confirms_and_stays_up_is_kept(tmp_path, monkeypatch):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 5)
    rollback.settle(state, "9.9.9")  # (the new copy says it's up; this test process stands in for it)
    data = rollback.pending(state)
    data["confirmed"]["at"] = clock.now()
    rollback._write(state / rollback.PENDING, data)
    assert run_guard(state, clock, started, stable_seconds=15) == "confirmed"
    assert exe.read_bytes() == b"new program" and started == []
    assert rollback.pending(state) is None and not rollback.backup_dir(state).exists()  # the kept copy is let go


def test_a_new_copy_that_dies_right_after_starting_is_replaced(tmp_path, monkeypatch):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 5)
    rollback.settle(state, "9.9.9")
    data = rollback.pending(state)
    data["confirmed"] = {"at": clock.now(), "pid": 2 ** 22 + 12345}   # (a process that isn't running)
    rollback._write(state / rollback.PENDING, data)
    assert run_guard(state, clock, started) == "reverted"
    assert exe.read_bytes() == b"old program"


@pytest.mark.parametrize("ends, out, program", [("rollback.closed(state)", "abandoned", b"new program"),
                                                ("os._exit(0)", "reverted", b"old program")])
def test_closing_the_new_copy_in_its_first_seconds_is_no_crash(tmp_path, monkeypatch, ends, out, program):
    """#748: Quit right after the update keeps it closed, on the new version. One that just ends is still replaced."""
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch)
    rollback.mark_restarting(state)
    copy = subprocess.Popen([sys.executable, "-c", "import os, sys, time; from pathlib import Path; from craft_conductor import rollback; "
                             f"state = Path(sys.argv[1]); assert rollback.settle(state, '9.9.9'); time.sleep(1); {ends}", str(state)],
                            env={**os.environ, "PYTHONPATH": str(Path(rollback.__file__).parents[1])},
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    rollback.note_new_copy(state, copy.pid)
    threading.Thread(target=copy.wait, daemon=True).start()  # (or else it's still there for the Mac once it has ended)
    said = rollback.guard(state, popen=lambda argv, **k: started.append(argv), poll=0.1)
    assert copy.wait(20) == 0
    assert (said, exe.read_bytes(), bool(started)) == (out, program, out == "reverted")
    assert rollback.pending(state) is None and rollback.result(state)["ok"] is (out == "abandoned")


def test_a_computer_thats_switched_off_is_no_crash(tmp_path, monkeypatch):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 5,
                                                  confirmed={"at": 1000.0, "pid": 2 ** 22 + 12345})
    assert rollback._switching_off() is False
    monkeypatch.setattr(rollback, "_switching_off", lambda: True)
    assert run_guard(state, clock, started) == "abandoned"
    assert exe.read_bytes() == b"new program" and not started and rollback.pending(state) is None


def test_closing_for_the_next_update_leaves_that_ones_note(tmp_path):
    rollback.write_pending(tmp_path, "0.24.0", "9.9.9", ["craft-conductor", "start"])
    rollback.closed(tmp_path)  # (this copy isn't what that update installs)
    assert rollback.pending(tmp_path)["to"] == "9.9.9"


def test_a_new_copy_that_dies_before_it_says_its_up_is_replaced_at_once(tmp_path, monkeypatch):
    """#194: the guard knows the process the restart started, so it doesn't wait out the 3 minutes."""
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 5)
    rollback.note_new_copy(state, 2 ** 22 + 23456)  # (ended in Task Manager: not running)
    assert run_guard(state, clock, started, guard_seconds=180) == "reverted"
    assert clock.t - 1000.0 < 10                         # within seconds, not minutes
    assert exe.read_bytes() == b"old program" and started
    assert "stopped right after starting" in rollback.result(state)["message"]
    assert not (state / rollback.NEW_COPY).exists()


def test_a_new_copy_still_starting_is_given_its_time(tmp_path, monkeypatch):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 5)
    rollback.note_new_copy(state, os.getpid())  # (running, but hasn't said it's up)
    assert run_guard(state, clock, started, guard_seconds=180) == "reverted"
    assert clock.t - 1000.0 > 170 and "didn't start in time" in rollback.result(state)["message"]


def test_nothing_is_undone_when_craft_conductor_was_closed_before_restarting(tmp_path, monkeypatch):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, pid=2 ** 22 + 54321)  # (never restarted, gone)
    assert run_guard(state, clock, started) == "abandoned"
    assert exe.read_bytes() == b"new program" and started == []


def test_a_rollback_that_cannot_happen_is_said_plainly(tmp_path, monkeypatch):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 500)
    rollback.forget(rollback.backup_dir(state))  # (the kept copy is gone)
    assert run_guard(state, clock, started) == "abandoned"
    out = rollback.result(state)
    assert out["ok"] is False and out["reverted"] is False and "couldn't be put back" in out["message"]
    assert started == []


def test_the_guard_starts_from_the_kept_version(tmp_path):
    state = tmp_path / "state"
    exe = tmp_path / "craft-conductor"
    exe.write_bytes(b"old program")
    rollback.keep_previous(rollback.backup_dir(state), True, exe, "0.24.0")
    calls = []
    rollback.spawn_guard(state, rollback.backup_dir(state), popen=lambda argv, **kw: calls.append((argv, kw)))
    argv, kw = calls[0]
    assert argv == [str(rollback.backup_dir(state) / "previous" / "craft-conductor")]      # the OLD program, not the new one
    assert kw["env"][rollback.GUARD_ENV] == str(state)


def test_the_kept_package_runs_the_guard_by_itself(tmp_path):
    """The previous version's own copy of the package can be run alone: that's what watches an update."""
    info = tmp_path / "craft_conductor-0.24.0.dist-info"   # (stands in for the installed metadata)
    info.mkdir()
    (info / "METADATA").write_text("Version: 0.24.0\n")
    state = tmp_path / "state"
    state.mkdir()
    rollback.keep_previous(rollback.backup_dir(state), False, Path(sys.executable), "0.24.0",
                           package=Path(rollback.__file__).resolve().parent, dist_info=info)
    env = {**os.environ, rollback.GUARD_ENV: str(state),
           "PYTHONPATH": str(rollback.backup_dir(state) / "previous")}
    done = subprocess.run([sys.executable, "-c", "import craft_conductor, sys; print(craft_conductor.__file__); "
                           "from craft_conductor import cli; sys.exit(cli.main([]))"],
                          capture_output=True, text=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr  # (no update pending: the guard has nothing to do and ends)
    assert str(rollback.backup_dir(state)) in done.stdout   # (it was the kept copy that ran)


# ---------------------------------------------- the updater: try it, then guard the restart, or put it back
@pytest.fixture
def exe_update(tmp_path, monkeypatch):
    """An update of an 'executable': the installer replaces it; the new version's check is decided by the test."""
    exe = tmp_path / "craft-conductor"
    exe.write_bytes(b"old program")
    state = tmp_path / "state"

    def install(release, **kw):
        kw["progress"]("downloading", 1, 2)
        selfupdate._keep_previous  # (the real installer keeps the previous version here)
        rollback.keep_previous(kw["backup"], True, exe, "0.24.0")
        exe.write_bytes(b"new program")
        return f"installed Craft Conductor {release.version}"
    monkeypatch.setattr(selfupdate, "install", install)
    monkeypatch.setattr(selfupdate, "_GUARDED_STATE", None)
    u = Updater()
    u.offer({"version": "9.9.9", "tag": "v9.9.9", "url": "", "notes": "", "current": "0.24.0", "can_install": True, "reason": ""})
    assert u.begin("9.9.9")
    return u, exe, state


def test_a_new_version_that_wont_start_is_never_restarted_into(exe_update, monkeypatch):
    u, exe, state = exe_update

    def broken(expected, *a, **k):
        raise rollback.RollbackError("the new version doesn't start properly (it said nothing, not 9.9.9)")
    monkeypatch.setattr(rollback, "check_new_version", broken)
    guards = []
    monkeypatch.setattr(rollback, "spawn_guard", lambda *a, **k: guards.append(a))
    with pytest.raises(selfupdate.SelfUpdateError, match="doesn't start properly"):
        u.run_install(object(), state)
    assert exe.read_bytes() == b"old program"                 # put back, while this copy was still running
    snap = u.snapshot()
    assert snap["phase"] == "failed" and snap["failure"]["reverted"] is True and "put back" in snap["error"]
    assert guards == [] and rollback.pending(state) is None and snap["version"] == "9.9.9"  # still available for another try


def test_a_good_new_version_is_guarded_through_its_restart(exe_update, monkeypatch):
    u, exe, state = exe_update
    monkeypatch.setattr(rollback, "check_new_version", lambda *a, **k: None)
    guards = []
    monkeypatch.setattr(rollback, "spawn_guard", lambda *a, **k: guards.append(a))
    assert u.run_install(object(), state) == "installed Craft Conductor 9.9.9"
    assert u.snapshot()["phase"] == "restarting" and len(guards) == 1
    pending = rollback.pending(state)
    assert pending["from"] == "0.24.0" and pending["to"] == "9.9.9" and pending["restart_at"] is None
    monkeypatch.setattr(sys, "argv", ["craft-conductor", "start"])
    monkeypatch.setattr(selfupdate, "WINDOWS", False)
    monkeypatch.setattr(os, "execve", lambda *a: None)
    selfupdate.restart()
    assert rollback.pending(state)["restart_at"] is not None   # (the new copy's time starts when this one ends)


def no_room(*a, **k):
    raise OSError(errno.ENOSPC, "No space left on device")


@pytest.mark.parametrize("copies", [True, False])
@pytest.mark.parametrize("at", ["note", "guard"])
def test_a_full_disk_as_the_update_is_noted_ends_it(exe_update, monkeypatch, at, copies):
    """#749: it stayed at "installing", and pressing Update again did nothing. The new program was in place already."""
    u, exe, state = exe_update
    monkeypatch.setattr(rollback, "check_new_version", lambda *a, **k: None)
    real, full, guards = Path.write_text, [True], []

    def write_text(path, *a, **k):
        if full[0] and at == "note" and path.name == rollback.PENDING + ".tmp":
            path.write_bytes(b"{")  # (what fitted)
            no_room()
        return real(path, *a, **k)
    monkeypatch.setattr(Path, "write_text", write_text)
    monkeypatch.setattr(rollback, "spawn_guard", lambda *a, **k: no_room() if full[0] and at == "guard" else guards.append(a))
    with monkeypatch.context() as m:
        if not copies:  # (nor is there room for a copy of the old program)
            m.setattr(rollback.shutil, "copy2", lambda src, dst: no_room() if str(dst).endswith(".reverting") else shutil.copyfile(src, dst))
        with pytest.raises(selfupdate.SelfUpdateError, match="the disk is full"):
            u.run_install(object(), state)
    assert exe.read_bytes() == b"old program"
    snap = u.snapshot()
    assert snap["phase"] == "failed" and snap["failure"]["reverted"] is True
    assert snap["error"] == "the disk is full: free some space, then try again. Craft Conductor 0.24.0 was put back."
    assert not [p.name for p in [*state.glob("self-update*"), *exe.parent.glob("*.reverting")]]
    assert selfupdate._GUARDED_STATE is None and guards == []

    full[0] = False
    assert u.begin("9.9.9")  # (Try again)
    u.run_install(object(), state)
    assert u.snapshot()["phase"] == "restarting" and exe.read_bytes() == b"new program" and len(guards) == 1
    assert rollback.pending(state)["to"] == "9.9.9"


def test_a_full_disk_doesnt_keep_the_new_version_from_starting(tmp_path, monkeypatch):
    rollback.write_pending(tmp_path, "0.24.0", "9.9.9", ["craft-conductor", "start"])
    monkeypatch.setattr(selfupdate, "_GUARDED_STATE", tmp_path)
    monkeypatch.setattr(selfupdate, "WINDOWS", False)
    monkeypatch.setattr(rollback, "_write", no_room)
    ran = []
    monkeypatch.setattr(os, "execve", lambda *a: ran.append(a))
    selfupdate.restart()
    assert ran


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds a program that runs")
def test_an_update_after_one_that_was_put_back(tmp_path, monkeypatch):
    """This copy runs as craft-conductor.old.exe then (Windows), and that file can't be removed."""
    exe = tmp_path / "craft-conductor.exe"
    exe.write_bytes(b"old program")
    selfupdate.old_binary(exe).write_bytes(b"old program")
    monkeypatch.setattr(selfupdate, "asset_name", lambda: "it.exe")
    monkeypatch.setattr(selfupdate, "_keep_previous", lambda *a: None)

    def download(release, name, http, folder, progress=None):
        (folder / name).write_bytes(b"new program")
        return folder / name
    monkeypatch.setattr(selfupdate, "_download_verified", download)
    release = selfupdate.Release(version="99.0.0", tag="v99.0.0", url="", notes="", assets={"it.exe": "x"})
    with open(selfupdate.old_binary(exe), "rb"):  # (held, as a running program is)
        selfupdate.install_binary(release, exe, None)
    assert exe.read_bytes() == b"new program"


def test_an_install_that_fails_part_way_puts_the_previous_version_back(exe_update, monkeypatch):
    u, exe, state = exe_update

    def failing(release, **kw):
        rollback.keep_previous(kw["backup"], True, exe, "0.24.0")
        exe.write_bytes(b"half a program")
        raise selfupdate.SelfUpdateError("pip could not install Craft Conductor 9.9.9")
    monkeypatch.setattr(selfupdate, "install", failing)
    with pytest.raises(selfupdate.SelfUpdateError):
        u.run_install(object(), state)
    assert exe.read_bytes() == b"old program" and u.snapshot()["failure"]["reverted"] is True


def test_a_download_that_fails_has_nothing_to_put_back(exe_update, monkeypatch):
    u, exe, state = exe_update
    # (a stale kept copy from an earlier try must not be mistaken for this one's)
    rollback.keep_previous(rollback.backup_dir(state), True, exe, "0.1.0")

    def failing(release, **kw):
        raise selfupdate.VerificationError("the download doesn't match its checksum")
    monkeypatch.setattr(selfupdate, "install", failing)
    exe.write_bytes(b"the program that's running")
    with pytest.raises(selfupdate.VerificationError):
        u.run_install(object(), state)
    assert exe.read_bytes() == b"the program that's running" and u.snapshot()["failure"]["reverted"] is False


def test_a_plan_that_names_other_files_is_refused(tmp_path):
    """Only Craft Conductor's own program files are ever replaced: a changed plan can't point elsewhere."""
    backup = rollback.backup_dir(tmp_path / "state")
    exe = tmp_path / "craft-conductor"
    exe.write_bytes(b"old")
    rollback.keep_previous(backup, True, exe, "0.24.0")
    plan = rollback._read(backup / "plan.json")
    other = tmp_path / "important-file"
    other.write_bytes(b"mine")
    rollback._write(backup / "plan.json", {**plan, "exe": str(other)})
    with pytest.raises(rollback.RollbackError):
        rollback.restore(backup)
    assert other.read_bytes() == b"mine"
    site = tmp_path / "site"
    pkg, info = make_site(site, "0.24.0", "OLD")
    rollback.keep_previous(backup, False, Path(sys.executable), "0.24.0", package=pkg, dist_info=info)
    plan = rollback._read(backup / "plan.json")
    victim = tmp_path / "documents"
    victim.mkdir()
    (victim / "thesis.txt").write_text("irreplaceable")
    rollback._write(backup / "plan.json", {**plan, "package": str(victim), "site": str(tmp_path)})
    with pytest.raises(rollback.RollbackError):
        rollback.restore(backup)
    assert (victim / "thesis.txt").read_text() == "irreplaceable"


def test_the_saved_reason_of_a_failed_start_says_why():
    """It read "server did not finish starting:" with nothing after the colon (the details were on later lines)."""
    from craft_conductor.manager import UpgradeError, failure_reason
    err = UpgradeError("server did not finish starting:\n[12:00:00] [main/INFO]: Loading\n"
                       "Error occurred during initialization of VM\nCould not reserve enough space for 1048576KB object heap\n"
                       "[12:00:01] [main/INFO]: done")
    assert failure_reason(err) == "server did not finish starting:\nCould not reserve enough space for 1048576KB object heap"
    assert failure_reason(UpgradeError("server did not finish starting:\n")) == "server did not finish starting:\n(the server printed nothing)"
    assert failure_reason(UpgradeError("server did not finish starting. Sodium is client-only:\nUnknown line\nlast line")) == \
        "server did not finish starting. Sodium is client-only:\nlast line"
    assert failure_reason(UpgradeError("Update failed: no space")) == "Update failed: no space"
    assert failure_reason(RuntimeError("")) == "RuntimeError('')"


def test_the_copy_that_failed_is_removed_at_the_next_start(tmp_path, monkeypatch):
    """On Windows, putting the previous version back moves the one that failed aside as
    ….failed.exe; like ….old.exe after an update that worked, it goes when Craft Conductor next
    starts (#193)."""
    exe = tmp_path / "craft-conductor-windows-x64.exe"
    exe.write_bytes(b"the version put back")
    failed, old = selfupdate.failed_binary(exe), selfupdate.old_binary(exe)
    failed.write_bytes(b"the version that failed")
    old.write_bytes(b"the one before")
    assert failed.name == "craft-conductor-windows-x64.failed.exe"
    monkeypatch.setattr(selfupdate, "frozen", lambda: True)
    monkeypatch.setattr(sys, "executable", str(exe))
    selfupdate.cleanup_after_update()
    assert exe.exists() and not failed.exists() and not old.exists()


def test_a_failed_rollback_keeps_the_copy_it_points_to(tmp_path, monkeypatch):
    """The update failed and putting the previous version back failed too: its message says where the
    kept copy is, to put back by hand. That copy was deleted all the same."""
    exe = tmp_path / "craft-conductor-linux-x64"
    exe.write_bytes(b"old program")
    backup = rollback.backup_dir(tmp_path / "state")
    rollback.keep_previous(backup, True, exe, "0.24.0")

    def broken(_):
        raise rollback.RollbackError(f"couldn't put Craft Conductor 0.24.0 back (in use); the copy is in {backup}")
    monkeypatch.setattr(rollback, "restore", broken)
    u = Updater()
    u._put_back(backup, RuntimeError("the new version didn't start"))
    assert not u._reverted and (backup / "plan.json").exists()

    monkeypatch.undo()
    u._put_back(backup, RuntimeError("the new version didn't start"))
    assert u._reverted and not backup.exists()


# ---------------------------------------------- as a systemd service (#712)
class Systemd:
    """systemctl and systemd-run: what was asked, for a service whose main process is ``main``."""
    def __init__(self, main, runs_apart=True, transient="no", file="/etc/systemd/system/craft_conductor.service"):
        self.main, self.runs_apart, self.asked, self.transient, self.file = main, runs_apart, [], transient, file

    def __call__(self, argv, **kw):
        self.asked.append(argv)
        ok = argv[0] == "systemctl" or self.runs_apart
        return subprocess.CompletedProcess(argv, 0 if ok else 1, f"MainPID={self.main}\nTransient={self.transient}\nFragmentPath={self.file}\n"
                                           if "show" in argv else "", "")


def proc_of(tmp_path, monkeypatch, line, parents=()):
    """A stand-in for /proc: this process's control group, and the programs it came from [(pid, exe)...]."""
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    (proc / "self" / "cgroup").write_text(line + "\n")
    exes, pid = {}, os.getpid()
    for parent, exe in parents:
        (proc / str(pid)).mkdir()
        (proc / str(pid) / "stat").write_text(f"{pid} (a (b) c) S {parent} 1 1 0")
        exes[str(proc / str(parent) / "exe")] = exe
        pid = parent
    monkeypatch.setattr(service, "supported", lambda: True)
    real = os.readlink
    monkeypatch.setattr(service.os, "readlink", lambda p, *a, **k: exes[str(p)] if str(p) in exes else real(p, *a, **k))
    return proc


SYSTEM = "0::/system.slice/craft_conductor.service"
USER = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/craft_conductor.service"


def test_a_service_knows_itself_and_nothing_else_does(tmp_path, monkeypatch):
    me = os.getpid()
    for n, (line, main, want) in enumerate([
            (SYSTEM, me, "system:craft_conductor.service"), (USER, me, "user:craft_conductor.service"),
            ("4:memory:/x\n1:name=systemd:/system.slice/craft-conductor-a.service", me, "system:craft-conductor-a.service"),
            (SYSTEM, me + 1, None),  # (another service's main process: started from a terminal in it)
            ("0::/user.slice/user-1000.slice/session-3.scope", me, None), ("0::/", me, None)]):
        with monkeypatch.context() as mp:
            assert service.running_as(Systemd(main), proc_of(tmp_path / str(n), mp, line)) == want, line
    assert service.running_as(Systemd(me), tmp_path / "none") is None


@pytest.mark.parametrize("unit", [
    {"transient": "yes", "file": "/run/user/1000/systemd/transient/app-craft.service"}, {"transient": "yes"}, {"file": ""},
    {"file": "/run/user/1000/systemd/generator.late/app-craft@autostart.service"}])
def test_a_unit_made_for_one_start_isnt_a_service(tmp_path, monkeypatch, unit):
    """A Linux desktop can start a menu entry as one: once stopped, systemd couldn't start it again."""
    proc = proc_of(tmp_path, monkeypatch, USER)
    assert service.running_as(Systemd(os.getpid(), file="/home/a/.config/systemd/user/craft_conductor.service"), proc)
    assert service.running_as(Systemd(os.getpid(), **unit), proc) is None


def test_windows_has_no_such_service(tmp_path, monkeypatch):
    monkeypatch.setattr(service.sys, "platform", "win32")
    asked = Systemd(os.getpid())
    assert service.running_as(asked, tmp_path) is None and asked.asked == []


def test_the_one_file_program_is_the_service_through_its_own_processes_only(tmp_path, monkeypatch):
    """It's two processes, and one more after an update without a new start of the service."""
    monkeypatch.setattr(selfupdate, "frozen", lambda: True)
    monkeypatch.setattr(sys, "executable", "/opt/cc/craft-conductor")
    ours = [(70002, "/opt/cc/craft-conductor"), (70001, "/opt/cc/craft-conductor (deleted)")]
    with monkeypatch.context() as mp:
        assert service.running_as(Systemd(70001), proc_of(tmp_path / "a", mp, SYSTEM, ours)) == "system:craft_conductor.service"
    with monkeypatch.context() as mp:
        shell = [(70002, "/opt/cc/craft-conductor"), (70001, "/usr/bin/bash"), (70000, "/opt/cc/craft-conductor")]
        assert service.running_as(Systemd(70000), proc_of(tmp_path / "b", mp, SYSTEM, shell)) is None


@pytest.mark.parametrize("said, whose", [("system:craft_conductor.service", []), ("user:craft_conductor.service", ["--user"])])
def test_a_services_guard_gets_a_unit_of_its_own(tmp_path, monkeypatch, said, whose):
    """systemd ended it with the service, so nobody put the old version back."""
    state, exe = tmp_path / "state", tmp_path / "craft-conductor"
    exe.write_bytes(b"old program")
    rollback.keep_previous(rollback.backup_dir(state), True, exe, "0.24.0")
    asked, popened = Systemd(0), []
    monkeypatch.setattr(service, "running_as", lambda: said)
    apart = service.run_apart
    monkeypatch.setattr(service, "run_apart", lambda *a: apart(*a, runner=asked))
    monkeypatch.setenv("CRAFT_CONDUCTOR_TEST_SECRET", "not-to-be-seen")
    rollback.spawn_guard(state, rollback.backup_dir(state), popen=lambda argv, **kw: popened.append(argv))
    argv = asked.asked[0]
    program = str(rollback.backup_dir(state) / "previous" / "craft-conductor")
    assert argv[:1 + len(whose)] == ["systemd-run", *whose] and argv[argv.index("--") + 1:] == [program.replace("$", "$$")]
    assert f"--setenv={rollback.GUARD_ENV}={state}" in argv and f"--setenv={rollback.SERVICE_ENV}={said}" in argv
    assert popened == [] and not any("not-to-be-seen" in a for a in argv)  # (others on the computer can see a command)
    asked.runs_apart = False  # (systemd won't: as before)
    rollback.spawn_guard(state, rollback.backup_dir(state), popen=lambda argv, **kw: popened.append(argv))
    assert popened == [[program]]


@pytest.mark.parametrize("kept", [True, False])
def test_a_services_guard_has_systemd_stop_and_start_it(tmp_path, monkeypatch, kept):
    state, exe, clock, stopped, started = guarded(tmp_path, monkeypatch, restart_at=1000.0 - 5)
    rollback.note_new_copy(state, 2 ** 22 + 23456)  # (it crashed)
    if not kept:
        rollback.forget(rollback.backup_dir(state))
    verbs = []
    monkeypatch.setenv(rollback.SERVICE_ENV, "user:craft_conductor.service")
    monkeypatch.setattr(service, "control", lambda said, verb, **kw: verbs.append((said, verb, exe.read_bytes()))
                        or subprocess.CompletedProcess([], 0, "", ""))
    assert run_guard(state, clock, started) == ("reverted" if kept else "abandoned")
    assert started == []  # (systemd starts it: one more beside the service would hold its port)
    assert verbs == [("user:craft_conductor.service", "stop", b"new program"),
                     ("user:craft_conductor.service", "start", b"old program" if kept else b"new program")]
