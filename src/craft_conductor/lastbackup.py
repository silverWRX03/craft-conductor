"""Whether a server that's off still is as its last backup has it (#797).

A backup by the clock is skipped then: it would be the same one again, and push an older one out. After a backup that's
whole (checked, everything read) the server's files are noted here: names, sizes and times,
as they were before it was made. Anything else since, by the server, by Craft Conductor or by hand, asks for a new one.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

from . import areas, backup, lock as lockmod, parts, private
from .properties import read_properties

log = logging.getLogger(__name__)

NAME = "last-backup.json"


def looks(m) -> str | None:
    """The server as a backup would find it now, in one short text; None when it can't be told."""
    cfg, server_dir = m.config, m.server_dir
    level = read_properties(server_dir / "server.properties").get("level-name") or "world"
    holds, seen = set(cfg.backups.include), hashlib.sha256()

    def add(*what: object) -> None:
        seen.update(("\0".join(map(str, what)) + "\n").encode("utf-8", "surrogatepass"))
    try:
        links = backup.Links(server_dir, [cfg.backups.dir])
        for path, rel in links.walk(cfg.backups.exclude, gone=lambda rel, e: add(rel, "gone")):
            part = parts.part_of(rel, level)
            if (part is None or part in holds) and not rel.endswith("session.lock"):
                st = path.stat()
                add(rel, st.st_size, st.st_mtime_ns)
        add(private.read_text(cfg.path) if cfg.path.is_file() else "")  # (its settings go along: snapshots.py)
        lock = lockmod.load(cfg.root).to_dict()
        add(json.dumps({k: v for k, v in lock.items() if k != "updated_at"}, sort_keys=True))
    except (OSError, ValueError):
        return None
    return seen.hexdigest()


def note(m, archive: Path, looked: str | None, copied: bool = True) -> None:
    """``archive`` was made of the server as it ``looked``. None: that one doesn't count. ``copied``: in its second folder."""
    path = m.config.state_dir / NAME
    try:
        private.unlink(path)  # (first: an older one never stands for this one)
        if looked is not None:
            with open(archive, "r+b") as f:
                os.fsync(f.fileno())  # (it's for when the power goes: the note never outlives its backup)
            path.parent.mkdir(parents=True, exist_ok=True)
            private.write_text(path, json.dumps({"backup": archive.name, "file": _file(archive), "looked": looked, "copied": copied}))
    except OSError as e:  # (the backup is made: at worst the next one is made too)
        log.warning("couldn't note what the backup %s has: %s", archive.name, e)


def _file(archive: Path) -> list[int]:
    st = archive.stat()
    return [st.st_size, st.st_mtime_ns]


def same(m) -> str | None:
    """The name of the backup that has the server as it is now, if it's still there, as it was made and not found
    damaged since (**Check**)."""
    try:
        last = private.read_json(m.config.state_dir / NAME)
        name, looked = last["backup"], last["looked"]
        archive = next(p for p in backup.list_backups(m.config.backups.dir) if p.name == name)
        whole = _file(archive) == last["file"] and areas.load_checks(archive.parent).get(name, {}).get("ok", True)
    except (OSError, TypeError, KeyError, AttributeError, StopIteration, RecursionError):  # (none yet, gone, or a damaged note)
        return None
    return name if whole and looked and looked == looks(m) else None


def copy_again(m, name: str, cloud=None) -> bool:
    """Make the copies that ``name`` (see same) should have and hasn't: its drive wasn't plugged in, or the cloud's
    sign-in had stopped working. False when the one to its second folder still can't be made."""
    cfg, not_copied = m.config.backups, []
    root, archive = m.config.root, cfg.dir / name
    last = private.read_json(m.config.state_dir / NAME)
    if not last.get("copied", True):
        backup.copy_out(archive, cfg.copy_to, root, cfg.copy_keep, not_copied)
        if not not_copied:
            note(m, archive, last["looked"])
    if cfg.cloud and cloud is not None:
        state, made = cloud.statuses(root).get(name, {}).get("state"), backup.copies_made(root, "cloud")
        if state == "failed" or state is None and made is not None and name not in made:
            cloud.queue(root, archive, cfg.cloud_keep)
    return not not_copied
