"""Running craft-conductor as a systemd service on Linux, so the server starts at boot.

As a normal user this installs a *user* service (``~/.config/systemd/user``) and
enables "lingering" so it runs without anyone logged in. As root it installs a
system service. Either way it runs ``craft-conductor run --web`` in the server's folder.
"""

from __future__ import annotations

import getpass
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import notice, selfupdate


class ServiceError(Exception):
    pass


def supported() -> bool:
    return sys.platform.startswith("linux") and shutil.which("systemctl") is not None


def unit_name(root: Path) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", root.name).strip("-").lower() or "server"
    return f"craft-conductor-{slug}.service"


def _quote(arg: str) -> str:
    return f'"{arg}"' if re.search(r'[\s"\\]', arg) else arg


def craft_conductor_command() -> list[str]:
    """How to launch this same craft-conductor from a service."""
    if selfupdate.frozen():
        return [sys.executable]
    script = shutil.which("craft-conductor")
    return [script] if script else [sys.executable, "-m", "craft_conductor"]


@dataclass
class Plan:
    name: str
    path: Path
    system: bool
    text: str

    @property
    def systemctl(self) -> list[str]:
        return ["systemctl"] if self.system else ["systemctl", "--user"]


PANEL_UNIT = "craft_conductor.service"


def plan(root: Path, system: bool | None = None, home: Path | None = None, panel: bool = False) -> Plan:
    """The unit for one server (``craft-conductor run --web`` in ``root``), or with ``panel`` for the whole
    control panel (``craft-conductor start``: every server in the craft-conductor folder ``root``)."""
    if system is None:
        system = getattr(os, "geteuid", lambda: -1)() == 0
    name = PANEL_UNIT if panel else unit_name(root)
    if system:
        path = Path("/etc/systemd/system") / name
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (home or Path.home()) / ".config")
        path = base / "systemd" / "user" / name
    # (The panel listens where its settings say: this machine only, unless network access is on.
    # Never a --web-host here, which would override that at every boot.)
    args = ["start", "--no-browser"] if panel else ["run", "--web"]
    exec_start = " ".join(_quote(a) for a in [*craft_conductor_command(), *args])
    what = f"Craft Conductor control panel and servers ({root})" if panel else f"Minecraft server managed by Craft Conductor ({root})"
    env = f"Environment=CRAFT_CONDUCTOR_HOME={_quote(str(root))}\n" if panel else ""
    remove = "craft-conductor service uninstall --panel" if panel else "craft-conductor service uninstall"
    text = f"""\
# Installed by `craft-conductor service install`. Remove with `{remove}`.
[Unit]
Description={what}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={root}
{env}ExecStart={exec_start}
# Craft Conductor stops the Minecraft server cleanly (saving the world) on SIGTERM.
KillSignal=SIGTERM
TimeoutStopSec=180
Restart=on-failure
RestartSec=30

[Install]
WantedBy={"multi-user.target" if system else "default.target"}
"""
    return Plan(name, path, system, text)


Runner = Callable[..., subprocess.CompletedProcess]


def _unit_from(cgroup: str) -> tuple[bool, str] | None:
    """The unit /proc/self/cgroup says a process is in: (is it the person's own manager's, its name)."""
    lines = cgroup.splitlines()
    # (systemd's own line: "0::/..." with cgroup v2, ":name=systemd:/..." with v1)
    for line in [x for x in lines if x.startswith("0::")] or [x for x in lines if ":name=systemd:" in x]:
        path = line.rpartition(":")[2].rstrip("/")
        name = path.rpartition("/")[2]
        if name.endswith(".service"):
            return "/user@" in path, name
    return None


def _ours_up(proc: Path) -> list[int]:
    """This process and the ones it came from, as long as those are this same program. The one-file program is two
    processes (one unpacks and starts the other), and one more after each restart into a new version."""
    pids = [os.getpid()]
    if selfupdate.frozen():
        name = Path(sys.executable).name
        for _ in range(50):
            try:
                parent = int((proc / str(pids[-1]) / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1])
                exe = os.readlink(proc / str(parent) / "exe").removesuffix(" (deleted)")  # (replaced by an update)
            except (OSError, ValueError, IndexError):
                break
            if os.path.basename(exe) != name or parent in pids:
                break
            pids.append(parent)
    return pids


def running_as(runner: Runner = subprocess.run, proc: Path = Path("/proc")) -> str | None:
    """The systemd service this Craft Conductor is, as "user:NAME" or "system:NAME". None when it isn't one: started by
    hand, or from another service (a service's main process is what counts), or by a desktop, whose menu entries can be
    units made for that one start: systemd couldn't start such a one again."""
    try:
        found = _unit_from((proc / "self" / "cgroup").read_text(encoding="utf-8")) if supported() else None
        if found is None:
            return None
        said = ("user:" if found[0] else "system:") + found[1]
        unit = dict(line.partition("=")[::2] for line in control(
            said, "show", "--property=MainPID", "--property=Transient", "--property=FragmentPath",
            runner=runner, timeout=20).stdout.splitlines())
    except (OSError, subprocess.SubprocessError):
        return None
    main, file = unit.get("MainPID", ""), unit.get("FragmentPath", "")
    if unit.get("Transient") == "yes" or not file or file.startswith("/run/"):
        return None
    return said if main.isdigit() and int(main) in _ours_up(proc) else None


def control(said: str, *verb: str, runner: Runner = subprocess.run, timeout: float = 60) -> subprocess.CompletedProcess:
    """``systemctl VERB`` for a service as ``running_as`` says it."""
    whose, _, name = said.partition(":")
    return runner(["systemctl", *(["--user"] if whose == "user" else []), "--no-ask-password", *verb, name],
                  capture_output=True, text=True, errors="replace", timeout=timeout)


def run_apart(said: str, argv: list[str], env: dict[str, str], runner: Runner = subprocess.run) -> bool:
    """Start ``argv`` in a unit of its own beside the service ``said``, so that it isn't ended with it: systemd ends
    everything a service started when its main process ends (#712)."""
    try:
        return runner(["systemd-run", *(["--user"] if said.startswith("user:") else []), "--no-ask-password", "--quiet", "--collect",
                       "--description=Craft Conductor: watches its update", *(f"--setenv={k}={v}" for k, v in env.items()),
                       "--", *(a.replace("$", "$$") for a in argv)],
                      capture_output=True, text=True, errors="replace", timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _run(runner: Runner, args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    proc = runner(args, capture_output=True, text=True, errors="replace")
    if check and proc.returncode != 0:
        raise ServiceError(f"`{' '.join(args)}` failed: {(proc.stderr or proc.stdout).strip()}")
    return proc


def install(root: Path, runner: Runner = subprocess.run, system: bool | None = None, panel: bool = False) -> list[str]:
    """Write and start the service. Returns messages for the user."""
    if not supported():
        raise ServiceError("services are set up with systemd, which this system doesn't have; "
                           "run `craft-conductor start --no-browser` yourself (e.g. in tmux or screen) instead")
    p = plan(root, system, panel=panel)
    if not panel:
        # The service can't answer a prompt, so record the acceptance for this server. (The
        # control panel shows the notice at the first sign-in instead.)
        notice.accept(root, by="service")
    root.mkdir(parents=True, exist_ok=True)
    p.path.parent.mkdir(parents=True, exist_ok=True)
    p.path.write_text(p.text)
    _run(runner, [*p.systemctl, "daemon-reload"])
    _run(runner, [*p.systemctl, "enable", "--now", p.name])
    messages = [f"installed and started {p.name} ({p.path})"]
    if not p.system:
        user = getpass.getuser()
        linger = _run(runner, ["loginctl", "enable-linger", user], check=False)
        if linger.returncode != 0:
            messages.append(f"to keep it running after you log out, run: sudo loginctl enable-linger {user}")
    logs = "journalctl" + ("" if p.system else " --user") + f" -u {p.name} -f"
    messages.append(f"logs: {logs}")
    return messages


def uninstall(root: Path, runner: Runner = subprocess.run, system: bool | None = None, panel: bool = False) -> str:
    p = plan(root, system, panel=panel)
    if not p.path.exists():
        raise ServiceError(f"no service installed for this server ({p.path})")
    _run(runner, [*p.systemctl, "disable", "--now", p.name], check=False)
    p.path.unlink()
    _run(runner, [*p.systemctl, "daemon-reload"], check=False)
    return f"removed {p.name}"


def status(root: Path, runner: Runner = subprocess.run, system: bool | None = None, panel: bool = False) -> str:
    p = plan(root, system, panel=panel)
    if not p.path.exists():
        return f"no service installed for this server (would be {p.name})"
    return _run(runner, [*p.systemctl, "status", "--no-pager", p.name], check=False).stdout
