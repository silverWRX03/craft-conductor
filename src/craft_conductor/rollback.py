"""Putting the previous Craft Conductor back when an update didn't work.

Before an update replaces anything, the version that's running is kept aside (``update-backup/previous``
in the state folder): the executable, or the installed Python package with its metadata. Then

1. **Before restarting**, the freshly installed version is asked for its version in a new process
   (``check_new_version``). A copy that can't even do that is never started: the previous version is
   put back at once, and the running Craft Conductor carries on.
2. **After restarting**, a small guard process (started from the *previous* version, so it works even when
   the new one is broken) waits for the new copy to confirm that it's up (``confirm``). If that doesn't
   happen in ``GUARD_SECONDS`` of the restart, or the new copy dies in its first seconds (being closed isn't
   that: ``closed``), the guard stops it, puts the previous version back, starts that, and leaves the outcome
   in ``update-result.json`` so the restored copy can tell the person (and their phones) what happened. When
   Craft Conductor is a systemd service, the guard runs in a unit of its own, and has systemd stop and start
   the service (#712).

All of it is in the state folder, nothing is sent anywhere, and every file touched is Craft
Conductor's own program files. Whatever can't be put back is said plainly, never hidden.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

from . import private
from .desktop import NO_WINDOW
from .java import process_mark
from .removal import rmtree

log = logging.getLogger(__name__)

PENDING = "self-update.json"        # an update whose new copy hasn't proven itself yet
NEW_COPY = "self-update-new.pid"    # the process the restart started (kept apart: it never overwrites PENDING)
RESULT = "update-result.json"       # how the last update ended (read by the page and the phones)
BACKUP = "update-backup"
GUARD_ENV = "CRAFT_CONDUCTOR_UPDATE_GUARD"   # set to the state folder: this process is the guard
SERVICE_ENV = "CRAFT_CONDUCTOR_UPDATE_SERVICE"  # for the guard: the systemd service that's updated (service.running_as)
STOP_SECONDS = 240       # how long systemd may take to stop it (its unit gives the Minecraft servers 180)
GUARD_SECONDS = 180      # how long the new copy has, after the restart, to say it's up
STABLE_SECONDS = 15      # and how long it must then stay up before the previous version is let go
PREFLIGHT_SECONDS = 90


class RollbackError(Exception):
    pass


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(private.read_text(path))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=1), "utf-8")
        private.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def backup_dir(state_dir: Path) -> Path:
    return Path(state_dir) / BACKUP


# ------------------------------------------------------------------ keeping the previous version
def keep_previous(backup: Path, frozen: bool, exe: Path, version: str,
                  package: Path | None = None, dist_info: Path | None = None) -> None:
    """Copy what's running aside, before anything is replaced."""
    rmtree(backup, ignore_errors=True)
    prev = backup / "previous"
    prev.mkdir(parents=True)
    plan: dict = {"kind": "binary" if frozen else "wheel", "version": version}
    if frozen:
        shutil.copy2(exe, prev / exe.name)
        plan["exe"] = str(exe)
    else:
        package = package or Path(__file__).resolve().parent
        dist_info = dist_info or Path(str(metadata.distribution("craft-conductor")._path))  # (the .dist-info next to the package)
        shutil.copytree(package, prev / package.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(dist_info, prev / dist_info.name)
        plan.update(package=str(package), dist_info=dist_info.name, site=str(package.parent))
    _write(backup / "plan.json", plan)


def restore(backup: Path) -> str:
    """Put the kept version back over the new one. Returns what was done; raises RollbackError when it
    couldn't (the message says what to do by hand)."""
    plan = _read(Path(backup) / "plan.json")
    prev = Path(backup) / "previous"
    if not plan or not prev.is_dir():
        raise RollbackError("there's no kept copy of the previous version to put back")
    try:
        # (only ever Craft Conductor's own files: a plan that names anything else is refused)
        if plan["kind"] == "binary":
            exe = Path(plan["exe"])
            if not exe.name.lower().startswith("craft-conductor") or not (prev / exe.name).is_file():
                raise RollbackError("the kept plan doesn't name a Craft Conductor program")
            tmp = exe.with_name(exe.name + ".reverting")
            try:
                shutil.copy2(prev / exe.name, tmp)
            except OSError:  # (no room for a copy: the kept file itself, which takes none on the same drive)
                tmp.unlink(missing_ok=True)
                os.link(prev / exe.name, tmp)
            tmp.chmod(0o755)
            if os.name == "nt":  # (a running program can be renamed out of the way, not overwritten)
                from .selfupdate import failed_binary
                failed = failed_binary(exe)  # (removed when Craft Conductor next starts: cleanup_after_update)
                failed.unlink(missing_ok=True)
                if exe.exists():
                    exe.rename(failed)
            os.replace(tmp, exe)
        else:
            package, site = Path(plan["package"]), Path(plan["site"])
            if package.name != "craft_conductor" or package.parent != site or not (prev / package.name / "__init__.py").is_file() \
                    or not re.fullmatch(r"craft_conductor-[0-9A-Za-z.+!]+\.dist-info", str(plan["dist_info"])):
                raise RollbackError("the kept plan doesn't name the Craft Conductor package")
            rmtree(package, ignore_errors=True)
            shutil.copytree(prev / package.name, package)
            for stale in site.glob("craft_conductor-*.dist-info"):
                rmtree(stale, ignore_errors=True)
            shutil.copytree(prev / plan["dist_info"], site / plan["dist_info"])
    except (OSError, KeyError) as e:
        raise RollbackError(f"couldn't put Craft Conductor {plan.get('version', '')} back ({e}); "
                            f"the copy is in {prev}") from e
    return f"Craft Conductor {plan.get('version', '')} is back"


def forget(backup: Path) -> None:
    rmtree(backup, ignore_errors=True)


# ------------------------------------------------------------------ before restarting
def check_new_version(expected: str, runner=subprocess.run, timeout: int = PREFLIGHT_SECONDS) -> None:
    """Run what was just installed, in its own process, and require it to say it's ``expected``."""
    from . import selfupdate
    if selfupdate.frozen():
        argv = [sys.executable, "--version"]
    else:
        argv = [sys.executable, "-m", "craft_conductor", "--version"]
    try:
        proc = runner(argv, capture_output=True, text=True, errors="replace", timeout=timeout, env=selfupdate.restart_env(),
                      **NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        raise RollbackError(f"the new version couldn't be started ({e})") from e
    said = (proc.stdout or "").strip().splitlines()
    version = said[-1].split()[-1] if said else ""
    if proc.returncode != 0 or not selfupdate.same_version(version, expected):
        detail = "\n".join(((proc.stderr or "") + (proc.stdout or "")).strip().splitlines()[-6:])
        raise RollbackError(f"the new version doesn't start properly (it said {version or 'nothing'}, "
                            f"not {expected})" + (f":\n{detail}" if detail else ""))


# ------------------------------------------------------------------ the pending update
def write_pending(state_dir: Path, old: str, new: str, argv: list[str], pid: int | None = None) -> None:
    from .daemon import drop_pid
    drop_pid(Path(state_dir) / NEW_COPY)
    pid = pid or os.getpid()
    _write(Path(state_dir) / PENDING, {"from": old, "to": new, "argv": argv, "pid": pid, "mark": process_mark(pid),
                                       "started": time.time(), "restart_at": None, "confirmed": None})


def drop_pending(state_dir: Path) -> None:
    """The update isn't restarted into after all: there's nothing to watch."""
    try:
        private.unlink(Path(state_dir) / PENDING)
    except OSError as e:
        log.warning("couldn't remove %s: %s", PENDING, e)


def pending(state_dir: Path) -> dict | None:
    return _read(Path(state_dir) / PENDING)


def mark_restarting(state_dir: Path) -> None:
    """The running copy is about to be replaced: the new one has ``GUARD_SECONDS`` from now."""
    data = pending(state_dir)
    if data is not None:
        data["restart_at"] = time.time()
        _write(Path(state_dir) / PENDING, data)


def note_new_copy(state_dir: Path, pid: int | None) -> None:
    """The restart started the new copy as ``pid``: if it's gone before it says it's up, the guard puts
    the previous version back at once instead of waiting out ``GUARD_SECONDS`` (#194)."""
    from .daemon import note_pid
    if pid:
        try:
            note_pid(Path(state_dir) / NEW_COPY, int(pid))
        except OSError:
            pass  # (the guard then waits the full time, as before)


def _new_copy_ended(state_dir: Path) -> bool:
    """The process the restart started was noted, and it's gone (never so when the note can't be read)."""
    from .daemon import noted_pid
    path = Path(state_dir) / NEW_COPY
    try:
        return int(path.read_text().strip()) > 0 and not noted_pid(path)
    except (OSError, ValueError):
        return False


def result(state_dir: Path) -> dict | None:
    return _read(Path(state_dir) / RESULT)


def record_result(state_dir: Path, ok: bool, old: str, new: str, message: str, reverted: bool = False) -> dict:
    data = {"ok": ok, "from": old, "to": new, "message": message, "reverted": reverted, "at": time.time(),
            "announced": False}
    _write(Path(state_dir) / RESULT, data)
    return data


def record_failure(state_dir: Path, old: str, new: str, message: str, reverted: bool) -> None:
    """An update that didn't work before the restart, which who's here is told of now. (A disk that's too full for this
    note mustn't keep that from being said.)"""
    try:
        record_result(state_dir, False, old, new, message, reverted)
        mark_announced(state_dir)
    except OSError as e:
        log.warning("couldn't note how the update ended: %s", e)


def mark_announced(state_dir: Path) -> None:
    data = result(state_dir)
    if data and not data.get("announced"):
        data["announced"] = True
        _write(Path(state_dir) / RESULT, data)


def confirm(state_dir: Path, version: str) -> dict | None:
    """Called by a freshly started copy once it's up: if it's the version a pending update was
    installing, say so (the guard then lets the previous version go). Returns the recorded result."""
    from . import selfupdate
    data = pending(state_dir)
    if not data or data.get("confirmed") or not selfupdate.same_version(data.get("to", ""), version):
        return None  # (not the version being installed, or it already said so)
    data["confirmed"] = {"at": time.time(), "pid": os.getpid(), "mark": process_mark(os.getpid())}
    _write(Path(state_dir) / PENDING, data)
    return record_result(state_dir, True, data.get("from", ""), version, f"Craft Conductor was updated to {version}")


def closed(state_dir: Path) -> None:
    """The new copy is closed as it should be (Quit, Ctrl+C, the service stopped) before the guard let the previous version
    go: that's no crash. It came up, so it stays, and nothing is started again. Said by taking the note away, which a guard
    of any version understands (#748). Not the note of a next update, which this copy is closed for."""
    if ((pending(state_dir) or {}).get("confirmed") or {}).get("pid") == os.getpid():
        drop_pending(state_dir)


def settle(state_dir: Path, version: str) -> dict | None:
    """What a copy that has just started has to tell people: it's the one a pending update was installing
    (confirmed here, so the guard lets the previous version go), or it's the previous version that was put
    back. Returns that outcome once (None when there's nothing new to say)."""
    confirm(state_dir, version)
    data = result(state_dir)
    if data and not data.get("announced"):
        mark_announced(state_dir)
        return data
    return None


def public(data: dict | None) -> dict | None:
    """The part of an outcome the page and phones may see."""
    if not data:
        return None
    return {k: data.get(k) for k in ("ok", "from", "to", "message", "reverted", "at")}


# ------------------------------------------------------------------ the guard
def spawn_guard(state_dir: Path, backup: Path, popen=subprocess.Popen) -> None:
    """Start the guard, from the kept previous version: it works whatever state the new one is in."""
    from . import selfupdate, service
    plan = _read(Path(backup) / "plan.json")
    if not plan:
        return
    env = selfupdate.restart_env()
    env[GUARD_ENV] = str(state_dir)
    prev = Path(backup) / "previous"
    if plan["kind"] == "binary":
        argv = [str(prev / Path(plan["exe"]).name)]
    else:
        argv = [sys.executable, "-m", "craft_conductor"]
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(prev), env.get("PYTHONPATH", "")]))
    if said := service.running_as():
        # (a unit starts with an environment of its own: only what the guard needs goes along)
        own = {k: env[k] for k in ("PATH", "HOME", "LANG", "TMPDIR", "PYTHONPATH", "PYINSTALLER_RESET_ENVIRONMENT") if env.get(k)}
        if service.run_apart(said, argv, {**own, GUARD_ENV: os.path.abspath(state_dir), SERVICE_ENV: said}):
            return
        log.warning("systemd couldn't start what watches the update apart from %s: if the new version doesn't start, the one from "
                    "before may have to be put back by hand", said)
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env}
    if os.name == "nt":
        # (a console of its own with no window, not DETACHED_PROCESS: with no console at all, what it starts gets a window)
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    popen(argv, **kwargs)


def _runs(said: dict | None, when: str, unsure: bool = True) -> int | None:
    """The process an update's note names (its number, its start, and ``when`` it was noted), while it runs and is that
    very Craft Conductor: another program can have its number by now (#611). ``unsure``: whether one that can't be
    told apart counts. It does when it's only looked for; it never does when it would be ended."""
    from .daemon import is_noted
    pid = (said or {}).get("pid")
    return pid if pid and is_noted(pid, said.get("mark"), said.get(when), unsure) else None


def _noted(path: Path, unsure: bool = True) -> int | None:
    """The same for a Craft Conductor's note of its own (hub.pid), and the one the restart leaves of the new copy."""
    from .daemon import noted_pid
    try:
        return noted_pid(path, unsure)
    except OSError:
        return None


def _to_end(state_dir: Path, data: dict):
    """What still runs of an update that didn't work, each looked at when it's its turn to be ended."""
    yield _noted(state_dir / "hub.pid", unsure=False)
    yield _runs(data.get("confirmed"), "at", unsure=False)
    yield _noted(state_dir / NEW_COPY, unsure=False)  # (one that hangs before it notes itself in hub.pid)
    yield _runs(data, "started", unsure=False)


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    from .daemon import pid_alive
    return pid_alive(pid)


def _stop(pid: int | None, wait: float = 10.0, sleep=time.sleep) -> None:
    """End the new copy that never came up (it may be hung rather than gone)."""
    if not pid or pid == os.getpid() or not _alive(pid):
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, **NO_WINDOW)
        return
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(int(wait * 4)):
            if not _alive(pid):
                return
            sleep(0.25)
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def guard(state_dir: Path, now=time.time, sleep=time.sleep, popen=subprocess.Popen, poll: float = 2.0,
          guard_seconds: float = GUARD_SECONDS, stable_seconds: float = STABLE_SECONDS) -> str:
    """Watch the update through its restart; returns "confirmed", "reverted" or "abandoned".

    Waits for the running copy to restart (it records the moment); then the new copy has
    ``guard_seconds`` to confirm it's up and ``stable_seconds`` to stay up. Otherwise it's replaced by the
    previous version, which is started again with the same command line."""
    from .daemon import drop_pid
    state_dir = Path(state_dir)
    try:
        return _guard(state_dir, backup_dir(state_dir), now, sleep, popen, poll, guard_seconds, stable_seconds)
    finally:
        drop_pid(state_dir / NEW_COPY)


def _guard(state_dir: Path, backup: Path, now, sleep, popen, poll: float, guard_seconds: float,
           stable_seconds: float) -> str:
    while True:
        data = pending(state_dir)
        if data is None:
            return "abandoned"  # (cleared by someone else: nothing to guard)
        restart_at, confirmed = data.get("restart_at"), data.get("confirmed")
        if confirmed:
            if not _runs(confirmed, "at"):
                if pending(state_dir) is None:
                    return "abandoned"  # (it was closed at this very moment: see closed)
                if _switching_off():  # (Windows ended it, and ends this one too)
                    (state_dir / PENDING).unlink(missing_ok=True)
                    return "abandoned"
                return _revert(state_dir, backup, data, "the new version stopped right after starting", now, sleep, popen)
            if now() - confirmed["at"] >= stable_seconds:
                (state_dir / PENDING).unlink(missing_ok=True)
                forget(backup)
                return "confirmed"
        elif restart_at is None:
            if not _runs(data, "started"):
                return "abandoned"  # (Craft Conductor was closed before restarting: the new files wait for the next start)
        elif _new_copy_ended(state_dir) and not (pending(state_dir) or {}).get("confirmed"):
            return _revert(state_dir, backup, data, "the new version stopped right after starting", now, sleep, popen)
        elif now() - restart_at > guard_seconds:
            return _revert(state_dir, backup, data, "the new version didn't start in time", now, sleep, popen)
        sleep(poll)


def _switching_off() -> bool:
    """Windows is signing out or shutting down: it ends every program, so one that's gone didn't crash. (Linux and macOS
    ask a program to stop first: see closed.)"""
    if os.name != "nt":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))  # SM_SHUTTINGDOWN


def _revert(state_dir: Path, backup: Path, data: dict, why: str, now, sleep, popen) -> str:
    from . import selfupdate
    old, new = data.get("from", ""), data.get("to", "")
    log.error("update to %s didn't work (%s); putting %s back", new, why, old)
    said = os.environ.get(SERVICE_ENV, "")
    if said:  # (first: systemd would start the new version again meanwhile)
        _service(said, "stop")
    for ours in _to_end(state_dir, data):
        _stop(ours, sleep=sleep)
    (state_dir / PENDING).unlink(missing_ok=True)
    try:
        restore(backup)
    except RollbackError as e:
        record_result(state_dir, False, old, new, f"The update to {new} didn't work ({why}), and Craft Conductor {old} "
                      f"couldn't be put back: {e}", reverted=False)
        if said:  # (as systemd would: what's there may still come up)
            _service(said, "start")
        return "abandoned"
    record_result(state_dir, False, old, new, f"The update to {new} didn't work ({why}); Craft Conductor {old} is back",
                  reverted=True)
    if said:
        _service(said, "start")
        return "reverted"
    env = selfupdate.restart_env()
    env[selfupdate.RESTARTED_ENV] = "1"
    kwargs: dict = {"env": env, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP  # (as the guard)
    else:
        kwargs["start_new_session"] = True
    popen(list(data.get("argv") or []), **kwargs)
    return "reverted"


def _service(said: str, verb: str) -> None:
    from . import service
    try:
        done = service.control(said, verb, timeout=STOP_SECONDS)
        if done.returncode:
            log.error("systemd couldn't %s %s: %s", verb, said, (done.stderr or done.stdout or "").strip())
    except (OSError, subprocess.SubprocessError) as e:
        log.error("systemd couldn't %s %s: %s", verb, said, e)


def run_guard_from_env() -> int | None:
    """``cli.main`` calls this first: when the guard variable is set, this process is the guard."""
    state = os.environ.pop(GUARD_ENV, "")
    if not state:
        return None
    guard(Path(state))
    return 0
