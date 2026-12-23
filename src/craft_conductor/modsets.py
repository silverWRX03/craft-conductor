"""Saved mod lists: keep the server's mods (and the friends' extra mods) under a name, switch to
another list, and go back. Restoring always saves the current list first ("Before …"), so a
switch can be undone. Lists are kept in the server's .craft-conductor folder; power users can download one
as JSON and load it on another server.
"""

from __future__ import annotations

import json
import re
import threading
import time
import tomllib
from pathlib import Path

from . import config as configmod
from .config import ModSpec

FILE = "mod-sets.json"
KEEP = 30
NAME = re.compile(r"[^\x00-\x1f]{1,60}")
MOD_ID = re.compile(r"[A-Za-z0-9_.-]{1,100}")
#: one change to the file at a time: two saves at once both wrote mod-sets.tmp (on Windows the second
#: failed with "being used by another process"), and one could undo the other; readers wait too, as
#: Windows can't replace a file someone is reading
_lock = threading.RLock()


class ModSetError(ValueError):
    pass


def _path(cfg) -> Path:
    return cfg.state_dir / FILE


def load(cfg) -> list[dict]:
    try:
        with _lock:
            data = json.loads(_path(cfg).read_text())
        return [x for x in data if isinstance(x, dict) and isinstance(x.get("name"), str) and isinstance(x.get("mods"), list)]
    except (OSError, ValueError):
        return []


def _write(cfg, sets: list[dict]) -> None:
    path = _path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sets[:KEEP], indent=2))
    tmp.replace(path)


def current(cfg, name: str, minecraft: str | None = None) -> dict:
    return {"name": name, "saved": time.time(), "minecraft": minecraft,
            "mods": [{"source": m.source, "id": m.id, "required": m.required, "channel": m.channel, "datapack": m.datapack}
                     for m in cfg.mods],
            "client_mods": list(cfg.client.mods), "client_channels": dict(cfg.client.channels)}


def check(entry: dict) -> dict:
    """A mod list from a file or a request, checked field by field."""
    name = str(entry.get("name", "")).strip()
    if not NAME.fullmatch(name):
        raise ModSetError("give the list a name (up to 60 characters)")
    if not isinstance(entry.get("mods", []), list) or not isinstance(entry.get("client_mods", []), list):
        raise ModSetError("the list's mods aren't written right")
    mods = []
    for m in entry.get("mods", []):
        if not isinstance(m, dict) or m.get("source", "modrinth") not in configmod.MOD_SOURCES or not MOD_ID.fullmatch(str(m.get("id", ""))):
            raise ModSetError("the list has a mod that isn't written right")
        channel = m.get("channel") if m.get("channel") in configmod.CHANNELS else None
        source = m.get("source", "modrinth")
        mods.append({"source": source, "id": str(m["id"]), "required": bool(m.get("required", True)), "channel": channel,
                     "datapack": m.get("datapack") is True and source == "modrinth"})  # (its datapack build: Modrinth only)
    client = [str(x) for x in entry.get("client_mods", []) if configmod.CLIENT_MOD.fullmatch(str(x))]
    # The early builds agreed to for players' mods. None: a list saved before they were kept (#585) doesn't say.
    channels = entry.get("client_channels")
    if channels is not None:
        if not isinstance(channels, dict):
            raise ModSetError("the list's mods aren't written right")
        channels = {k: v for k, v in channels.items() if k in client and v in ("beta", "alpha")}
    return {"name": name, "saved": float(entry.get("saved") or time.time()), "minecraft": entry.get("minecraft"),
            "mods": mods, "client_mods": client, "client_channels": channels}


def save(cfg, name: str, minecraft: str | None = None) -> dict:
    entry = check(current(cfg, name, minecraft))
    with _lock:
        _write(cfg, [entry, *[x for x in load(cfg) if x["name"] != entry["name"]]])
    return entry


def add(cfg, entry: dict) -> dict:
    """A list loaded from a file (power users)."""
    entry = check(entry)
    with _lock:
        _write(cfg, [entry, *[x for x in load(cfg) if x["name"] != entry["name"]]])
    return entry


def delete(cfg, name: str) -> bool:
    with _lock:
        sets = load(cfg)
        kept = [x for x in sets if x["name"] != name]
        _write(cfg, kept)
    return len(kept) != len(sets)


def restore(cfg, name: str, minecraft: str | None = None) -> str:
    """Make ``name`` the server's mod list (installed with the next update). The list it had is
    saved first as "Before <name>"."""
    entry = next((x for x in load(cfg) if x["name"] == name), None)
    if entry is None:
        raise ModSetError(f"there's no saved list called {name!r}")
    entry = check(entry)
    save(cfg, f"Before {name}"[:60], minecraft)
    path = cfg.path
    original = path.read_bytes()  # (put back exactly as it was if anything goes wrong)
    try:
        configmod.set_mods(path, [ModSpec(m["source"], m["id"], required=m["required"], channel=m["channel"],
                                          datapack=m["datapack"]) for m in entry["mods"]])
        early = entry["client_channels"]  # (not said: a mod that has the choice now keeps it)
        configmod.set_client_mods(path, entry["client_mods"], cfg.client.channels if early is None else early)
        configmod.parse(cfg.root, tomllib.loads(configmod.read_text(path)))  # still a valid config
    except Exception:
        path.write_bytes(original)
        raise
    return f"switched to {name!r}: {len(entry['mods'])} mod(s), installed with the next update"
