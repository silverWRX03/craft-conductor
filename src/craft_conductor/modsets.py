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

from . import config as configmod, lock as lockmod, packupdate, private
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
            data = json.loads(private.read_text(_path(cfg)))
        return [x for x in data if isinstance(x, dict) and isinstance(x.get("name"), str) and isinstance(x.get("mods"), list)]
    except (OSError, ValueError):
        return []


def _write(cfg, sets: list[dict]) -> None:
    path = _path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sets[:KEEP], indent=2))
    private.replace(tmp, path)


def current(cfg, name: str, minecraft: str | None = None) -> dict:
    return {"name": name, "saved": time.time(), "minecraft": minecraft,
            "mods": [{"source": m.source, "id": m.id, "required": m.required, "channel": m.channel, "datapack": m.datapack,
                      "pack": m.pack} for m in cfg.mods],
            "client_mods": list(cfg.client.mods), "client_channels": dict(cfg.client.channels),
            "client_only": list(cfg.client.only), "client_skip": list(cfg.client.skip)}


def check(entry: dict) -> dict:
    """A mod list from a file or a request, checked field by field. None for what a list saved by an older
    version doesn't say: which mods are the modpack's, the mods' sides (#593), their early builds (#585)."""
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
                     "datapack": m.get("datapack") is True and source == "modrinth",  # (its datapack build: Modrinth only)
                     "pack": m["pack"] if isinstance(m.get("pack"), bool) else None})
    client = [str(x) for x in entry.get("client_mods", []) if configmod.CLIENT_MOD.fullmatch(str(x))]
    sides = {}
    for key in ("client_only", "client_skip"):  # (the mods set to Players, and to Server)
        sides[key] = entry.get(key)
        if sides[key] is not None:
            if not isinstance(sides[key], list):
                raise ModSetError("the list's mods aren't written right")
            sides[key] = [x for x in sides[key] if isinstance(x, str) and configmod.PIN_KEY.fullmatch(x)]
    # The early builds agreed to for players' mods.
    channels = entry.get("client_channels")
    if channels is not None:
        if not isinstance(channels, dict):
            raise ModSetError("the list's mods aren't written right")
        channels = {k: v for k, v in channels.items() if k in client and v in ("beta", "alpha")}
    return {"name": name, "saved": float(entry.get("saved") or time.time()), "minecraft": entry.get("minecraft"),
            "mods": mods, "client_mods": client, "client_channels": channels, **sides}


def save(cfg, name: str, minecraft: str | None = None) -> dict:
    entry = check(current(cfg, name, minecraft))
    with _lock:
        _write(cfg, [entry, *[x for x in load(cfg) if x["name"] != entry["name"]]])
    return entry


def add(cfg, entry: dict) -> dict:
    """A list loaded from a file (power users)."""
    entry = check(entry)
    ours = _packs_mods(cfg)
    for m in entry["mods"]:  # (another server's modpack isn't this one's: here they're mods like any other)
        m["pack"] = m["pack"] and f"{m['source']}:{m['id']}" in ours
    with _lock:
        _write(cfg, [entry, *[x for x in load(cfg) if x["name"] != entry["name"]]])
    return entry


def _packs_mods(cfg) -> set[str]:
    """The mods of the server's modpack: the ones its version has, and the ones marked as the pack's now."""
    return set(packupdate.load_state(cfg.root)["mods"]) | {m.label for m in cfg.mods if m.pack}


def _slugs(cfg) -> dict[str, str]:
    """What the mods that were seen are listed as, the ones listed by their slug (key -> label)."""
    lk = lockmod.load(cfg.root)
    return {**{x.key: x.listed_as for x in lk.mods + lk.players if x.listed_as}, **lk.left_out_as}


def _players_before(cfg, entry: dict, only: list[str]) -> list[str]:
    """The players' mods the server doesn't have now, that ``entry`` puts on it (``only``: client.only with it). A mod
    set to Players is still among the server's mods, with its key in client.only."""
    names: dict[str, set[str]] = {}
    for key, label in _slugs(cfg).items():
        names[key] = names[label] = names.get(key, set()) | names.get(label, set()) | {key, label}

    def on_server(labels: list[str], off: list[str]) -> set[str]:
        return {n for x in labels if not names.get(x, {x}) & set(off) for n in names.get(x, {x})}
    new = on_server([f"{m['source']}:{m['id']}" for m in entry["mods"]], only) - on_server([m.label for m in cfg.mods], cfg.client.only)
    return [x for x in cfg.client.mods if names.get(k := x if ":" in x else f"modrinth:{x}", {k}) & new]


def _still_players(cfg, entry: dict) -> list[str]:
    """The mods that stay off the server (client.only) with a list that doesn't say: not the ones it has on the
    server. A mod set to Players is still among the server's mods, but among the players' too."""
    label = _slugs(cfg)
    on_server, players = {f"{m['source']}:{m['id']}" for m in entry["mods"]}, set(entry["client_mods"])

    def moved_back(key: str) -> bool:
        names = {key, label.get(key, key)}
        return bool(names & on_server) and not {n.removeprefix("modrinth:") for n in names} & players
    return [k for k in cfg.client.only if not moved_back(k)]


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
    ours, known = _packs_mods(cfg), bool(packupdate.load_state(cfg.root)["mods"])
    added = {m.label for m in cfg.mods if not m.pack}  # (by you, though the pack may have it too)

    def from_pack(m: dict) -> bool:
        label = f"{m['source']}:{m['id']}"
        if m["pack"] is None:
            return label in ours - added
        return m["pack"] and (label in ours or not known)  # (one the pack's version now hasn't got isn't the pack's)
    only = _still_players(cfg, entry) if entry["client_only"] is None else entry["client_only"]
    skip = cfg.client.skip if entry["client_skip"] is None else entry["client_skip"]
    save(cfg, f"Before {name}"[:60], minecraft)
    theirs = _players_before(cfg, entry, only)  # (it goes on the server too now: friends keep it, #627)
    path = cfg.path
    original = configmod.read_text(path)  # (put back as it was if anything goes wrong)
    try:
        configmod.set_mods(path, [ModSpec(m["source"], m["id"], required=m["required"], channel=m["channel"],
                                          datapack=m["datapack"], pack=from_pack(m)) for m in entry["mods"]])
        early = entry["client_channels"]  # (not said: a mod that has the choice now keeps it)
        configmod.set_client_mods(path, entry["client_mods"], cfg.client.channels if early is None else early, kept=theirs)
        for key, now, then in (("only", cfg.client.only, only), ("skip", cfg.client.skip, skip)):
            if now != then:
                configmod.set_value(path, "client", key, json.dumps(then))
        configmod.parse(cfg.root, tomllib.loads(configmod.read_text(path)))  # still a valid config
    except Exception:
        configmod.write_text(path, original)
        raise
    return f"switched to {name!r}: {len(entry['mods'])} mod(s), installed with the next update"
