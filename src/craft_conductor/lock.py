"""``craft-conductor.lock.json``: exactly what is installed right now.

Only files recorded here are ever deleted or replaced by an upgrade, so jars and
files you add by hand are left alone.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import private
from .mods.base import ModFile

LOCK_NAME = "craft-conductor.lock.json"


@dataclass
class Lock:
    minecraft: str | None = None
    loader: str | None = None
    loader_version: str | None = None
    java_major: int | None = None
    launch: list[str] = field(default_factory=list)
    runtime_files: list[str] = field(default_factory=list)
    mods: list[ModFile] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)  # mod key -> reason it isn't installed
    client_only: dict[str, str] = field(default_factory=dict)  # of those, the ones only players run: key -> name
    #: of those, the ones craft-conductor.toml lists by another name (a slug): key -> "source:id" as listed
    left_out_as: dict[str, str] = field(default_factory=dict)
    #: mods only players need, that the server's mods ask for (sides.py): in the friends' download
    players: list[ModFile] = field(default_factory=list)
    failed_plans: dict[str, str] = field(default_factory=dict)  # plan fingerprint -> error
    #: the mods that were new in an update that was undone (#594): "source:id" as craft-conductor.toml lists the mod ->
    #: its key, then the keys of the mods that only came along for it. Friends don't get them (clientpack.py) until
    #: an update installs the mod, or it's taken off the list.
    undone: dict[str, list[str]] = field(default_factory=dict)
    #: what the last start was tried with, if it surely failed over a mod there (Manager.didnt_start)
    didnt_start: list[str] = field(default_factory=list)
    #: the mods (keys) that start failed over, or that Remove was pressed again for (Manager._for_good): only with didnt_start
    blamed: list[str] = field(default_factory=list)
    #: the mods (keys) that were taken off and are back, as the server didn't start then: until Remove is pressed again
    needed: list[str] = field(default_factory=list)
    #: the mods (keys) that Remove or Move to Players was pressed for, until they're on the list again (Manager._surely_off)
    taken_off: list[str] = field(default_factory=list)
    updated_at: str | None = None

    @property
    def installed(self) -> bool:
        return bool(self.minecraft and self.launch)

    def to_dict(self) -> dict:
        return {
            "minecraft": self.minecraft,
            "loader": self.loader,
            "loader_version": self.loader_version,
            "java_major": self.java_major,
            "launch": self.launch,
            "runtime_files": self.runtime_files,
            "mods": [m.to_dict() for m in self.mods],
            "skipped": self.skipped,
            "client_only": self.client_only,
            "left_out_as": self.left_out_as,
            "players": [m.to_dict() for m in self.players],
            "failed_plans": self.failed_plans,
            "undone": self.undone,
            "didnt_start": self.didnt_start,
            "blamed": self.blamed,
            "needed": self.needed,
            "taken_off": self.taken_off,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Lock:
        return cls(
            minecraft=d.get("minecraft"),
            loader=d.get("loader"),
            loader_version=d.get("loader_version"),
            java_major=d.get("java_major"),
            launch=d.get("launch", []),
            runtime_files=d.get("runtime_files", []),
            mods=[ModFile.from_dict(m) for m in d.get("mods", [])],
            skipped=d.get("skipped", {}),
            client_only=d.get("client_only", {}),
            left_out_as=d.get("left_out_as", {}),
            players=[ModFile.from_dict(m) for m in d.get("players", [])],
            failed_plans=d.get("failed_plans", {}),
            undone=undone_mods(d.get("undone")),
            didnt_start=d.get("didnt_start", []),
            blamed=blamed_mods(d.get("blamed")),
            needed=d.get("needed", []),
            taken_off=d.get("taken_off", []),
            updated_at=d.get("updated_at"),
        )


def undone_mods(data: object) -> dict[str, list[str]]:
    """``Lock.undone`` as read from a file: what isn't written right is left out."""
    return {k: v for k, v in data.items() if isinstance(v, list) and v and all(isinstance(x, str) for x in v)} \
        if isinstance(data, dict) else {}


def blamed_mods(data: object) -> list[str]:
    """``Lock.blamed`` as read from a file: nobody when it isn't written right."""
    return data if isinstance(data, list) and all(isinstance(x, str) for x in data) else []


def load(root: Path) -> Lock:
    path = root / LOCK_NAME
    if not path.exists():
        return Lock()
    try:
        data = json.loads(private.read_text(path))
        if not isinstance(data, dict):
            raise TypeError("not an object")
        return Lock.from_dict(data)
    except (ValueError, TypeError, AttributeError, KeyError) as e:  # (damaged: said, not a crash where it's read)
        raise ValueError(f"its {LOCK_NAME} (the list of what's installed) is damaged ({e})") from e


def save(root: Path, lock: Lock, touch: bool = True) -> None:
    if touch:
        lock.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    fd, tmp = tempfile.mkstemp(dir=root, prefix=".lock-")
    with os.fdopen(fd, "w") as f:
        json.dump(lock.to_dict(), f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())  # (an update counts as finished once this is on disk: manager.py)
    private.replace(Path(tmp), root / LOCK_NAME)
