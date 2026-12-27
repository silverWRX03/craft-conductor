from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from ..http import HttpClient, HttpError
from ..minecraft import Mojang

log = logging.getLogger(__name__)


class LoaderError(Exception):
    pass


@dataclass
class Runtime:
    """What a loader installed and how to launch it.

    ``files`` are the top-level entries (relative to the server dir) owned by the
    loader. They are replaced wholesale on upgrade; everything else is left alone.
    ``launch`` is the argument list that follows ``java <jvm args>``.
    """
    files: list[str]
    launch: list[str]
    extra: dict = field(default_factory=dict)


class Loader(ABC):
    name: str = ""
    #: loader names that mod platforms use for mods that run on this loader
    mod_loaders: tuple[str, ...] = ()
    #: where the server loads mods (plugins, for Paper) from
    mods_folder: str = "mods"

    def __init__(self, http: HttpClient, mojang: Mojang):
        self.http = http
        self.mojang = mojang

    @abstractmethod
    def latest_version(self, minecraft: str) -> str | None:
        """Newest stable loader version for ``minecraft``, or None if unsupported so far."""

    @abstractmethod
    def install(self, minecraft: str, version: str, dest: Path, java: str) -> Runtime:
        """Install the server runtime into the empty directory ``dest``."""

    def missing_reason(self, minecraft: str) -> str | None:
        """Why ``latest_version`` found nothing, when it isn't simply "no build yet" (for example
        the download site listing far fewer builds than it has). Called only after
        ``latest_version`` returned None, so it can reuse that lookup's answers."""
        return None

    def _safe_latest(self, fn) -> str | None:
        try:
            return fn()
        except HttpError as e:
            if e.status is not None and 400 <= e.status < 500:
                if e.status != 404:  # (404: no build for that version; anything else, say why)
                    log.warning("%s's download site refused (%s): %s", self.name, e.url, e)
                return None
            raise


# A loader's installer downloads Minecraft and its libraries; one stuck on a stalled download used to
# keep the setup waiting forever (#383). On a slow connection it can take hours, and may, while it gets on (#789).
INSTALLER_SECONDS = 20 * 60    # this long it may take, whatever it does (some steps say and write nothing for minutes)
INSTALLER_STILL = 10 * 60      # after that, it's stopped once nothing has moved for this long
INSTALLER_MOST = 6 * 60 * 60   # and in the end anyway
INSTALLER_LOOK = 10            # seconds between two looks at it


def _sizes(folder: Path) -> dict[str, int]:
    """The files in ``folder`` and how big each is now."""
    found = {}
    for where, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(where, name)
            try:
                found[path] = os.stat(path).st_size  # (not from the folder's list: Windows brings that up to date late)
            except OSError:  # (gone meanwhile)
                pass
    return found


def _wait_installed(proc: subprocess.Popen, name: str, cwd: Path, output: list) -> None:
    """Wait for an installer, as long as its files or what it says still grow. The time is counted in looks: a computer
    that was asleep for hours meanwhile hasn't stood still."""
    went = still = 0
    before = None
    while True:
        try:
            proc.wait(timeout=INSTALLER_LOOK)
            return
        except subprocess.TimeoutExpired:
            pass
        now = _sizes(cwd), [os.fstat(f.fileno()).st_size for f in output]
        went, still, before = went + INSTALLER_LOOK, still + INSTALLER_LOOK if now == before else 0, now
        if went >= INSTALLER_MOST:
            raise LoaderError(f"the {name} installer was still going after {INSTALLER_MOST // 3600} hours, so it was "
                              "stopped: try again with a faster internet connection")
        if went >= INSTALLER_SECONDS and still >= INSTALLER_STILL:
            raise LoaderError(f"the {name} installer got no further for {still // 60} minutes "
                              "(probably a stalled download), so it was stopped: try again")


def run_installer(java: str, installer: Path, args: list[str], cwd: Path) -> None:
    from ..desktop import NO_WINDOW, child_env
    with tempfile.TemporaryFile("w+", errors="replace") as out, tempfile.TemporaryFile("w+", errors="replace") as err:
        proc = subprocess.Popen([java, "-jar", str(installer), *args], cwd=cwd, stdout=out, stderr=err,
                                env=child_env(), **NO_WINDOW)
        try:
            _wait_installed(proc, installer.name, cwd, [out, err])
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        if proc.returncode != 0:
            said = ""
            for f in (out, err):
                f.seek(0)
                said += f.read()
            tail = "\n".join(said.splitlines()[-20:])
            raise LoaderError(f"installer {installer.name} failed (exit {proc.returncode}):\n{tail}")
    installer.unlink(missing_ok=True)


def args_file_name() -> str:
    return "win_args.txt" if os.name == "nt" else "unix_args.txt"


def version_key(v: str) -> tuple:
    """Sort key for dotted versions like ``21.1.172`` or ``21.1.0-beta``."""
    base, _, pre = v.partition("-")
    nums = []
    for part in base.split("."):
        nums.append(int(part) if part.isdigit() else -1)
    # A pre-release sorts before the matching final release.
    return (tuple(nums), pre == "", pre)
