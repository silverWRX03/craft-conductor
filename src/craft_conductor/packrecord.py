"""Making a modpack server's record again (what the pack put where: packupdate.py), when it's missing (#589).

Exports made before 0.31.5 left the record out, so a server imported from one doesn't know which of its mods and
files came from the pack: an update of the pack would take them all for the owner's. The pack's version the server
is on still says it. It's downloaded again only when the owner updates the pack or asks what that would change,
with the checks every pack's download gets. When it can't be had, the pack isn't updated: nothing is guessed.
"""

from __future__ import annotations

import logging
import tempfile
import threading
import zipfile
from pathlib import Path

from . import modpack, packupdate
from .http import HashMismatch, HttpError
from .mods.base import ModError
from .modpack import ModpackError

log = logging.getLogger(__name__)

_making = threading.Lock()  # (two pages asking at once: one download)


def ensure(m) -> None:
    """Make the record of the modpack ``m``'s server was made from again, if it's missing (or unreadable).
    Raises ModpackError, with nothing changed, when the pack's version can't be had."""
    rec, root = m.config.modpack, m.config.root
    if rec is None:
        return
    with _making:
        state = packupdate.load_state(root)
        if any(state[key] for key in ("mods", "friends", "files", "removed", "players")):
            return
        try:
            mods, removed, friends, files, players = _made_again(m, rec.version)
        except (ModError, HttpError, OSError, ValueError, zipfile.BadZipFile) as e:
            why = e.friendly if isinstance(e, HttpError) else str(e)
            raise ModpackError("nothing was changed: Craft Conductor can't tell which mods and files came from the modpack, "
                               f"because it couldn't get {rec.name or rec.version} again: {why}") from e
        packupdate.record(root, rec.source, rec.project, rec.version, rec.name, mods, removed, friends, files, players)
    log.info("made the record of what %s put on this server again: %d mod(s), %d file(s)", rec.name, len(mods), len(files))


def _made_again(m, version: str) -> tuple[dict, list, dict, dict, dict]:
    """The record's parts (packupdate.record), from the pack's version as it's published and the server as it is."""
    try:
        pack = packupdate.open_version(m, version)
        with tempfile.TemporaryDirectory() as tmp:
            archive = packupdate._download_pack(m, pack, Path(tmp))
            gone = {k.removeprefix("modrinth:") for k in pack.gone}
            files = {rel: sha1.lower() for rel, sha1, _, _ in packupdate._files(m, pack, archive, gone)}
            mods, removed, friends, theirs = _as_now(m.config, pack)
            # A mod gone from Modrinth is a file of the pack's own, unless the server still has it from there, or
            # hasn't got it (left out, or removed since).
            for x in pack.gone.values():
                if x.key not in mods and x.path in files and not (m.server_dir / x.path).is_file():
                    removed.append(x.key)
                if x.key in mods or x.key in removed:
                    files.pop(x.path, None)
                    gone.discard(x.key.removeprefix("modrinth:"))
            players = {}
            if theirs and pack.source == "modrinth":
                index, z = modpack.read_index(archive)
                z.close()
                players = modpack.players_files(index, gone, m.http)
            return mods, removed, friends, files, players
    except HashMismatch as e:
        raise ModpackError("the modpack's file doesn't match its checksum") from e


def _as_now(cfg, pack) -> tuple[dict[str, str], list[str], dict[str, str], bool]:
    """Which of the pack's mods are the pack's on this server, which were left out (or removed since), which
    players' mods are the pack's, and whether friends were given those. One the owner added that the pack has too
    stays the owner's: an update of the pack leaves it alone."""
    listed = {f"{s.source}:{s.id}": s for s in cfg.mods}
    mine = set(cfg.client.mods)

    def as_the_pack_has_it(mod) -> bool:
        return cfg.pins.get(mod.key) is not None and cfg.pins[mod.key].version == mod.version
    mods = {k: x.version for k, x in {**pack.server, **pack.gone}.items()
            if k in listed and (listed[k].pack or as_the_pack_has_it(x))}
    removed = [k for k in pack.server if k not in listed]
    friends = {k: x.version for k, x in pack.friends.items() if k in listed or x.listed & mine and as_the_pack_has_it(x)}
    # A server made from a Modrinth pack before 0.31.5 has none of its players' mods (#590): the pack's next update
    # gives friends all of them. Otherwise one that's not on their list was taken out: it stays out.
    theirs = pack.source == "curseforge" or not pack.friends or any(k not in listed for k in friends)
    if theirs:
        friends |= {k: x.version for k, x in pack.friends.items() if not x.listed & mine}
    return mods, removed, friends, theirs
