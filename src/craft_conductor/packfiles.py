"""A modpack's own files (its configs, scripts, resource packs...) for friends' Minecraft (#288).

A server made from a modpack gets the pack's mods and its overrides folder: the configs and scripts
the mods read. Players need the same ones: All the Mods 11's KubeGroovy scripts register items, and a
friend's game without them was refused by the server ("registries with unknown keys"). The pack's
own Prism instance, which has them, joined fine.

The friends' download (clientpack.py) names the modpack file the server is on, with its checksum, and
the friend's Craft Conductor downloads that file straight from CurseForge or Modrinth (as for mods:
nothing is handed out from the server), checks it, and unpacks its overrides into the game folder
the way launchers import a pack: CurseForge's overrides folder; Modrinth's overrides/ then
client-overrides/. The friend's own settings files (options.txt...) are only put there when missing.
What was unpacked is remembered, so the next version of the pack replaces it and what it no longer
has is removed.

A pack also lists files to download that aren't mods: resource packs and shaders. The server names those too
(``listed``: only the server can ask CurseForge where they are), and friends get them from the same sites (#715).

While the pack's site can't be reached, the server names the file it found last (kept on disk). When
there's none, it says so (``UNKNOWN``) and friends' files stay as they are: naming nothing means the
server isn't on a pack any more, and their copies of its files go (#618).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import string
import tempfile
import threading
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import quote

from . import private, removal, safearchive
from .http import HashMismatch, HttpError, sha1_file

log = logging.getLogger(__name__)

KINDS = ("curseforge", "modrinth")
#: the friend's own settings: put there from the pack only when there's none yet, never replaced or removed
KEEP_THEIRS = frozenset({"options.txt", "optionsof.txt", "optionsshaders.txt", "servers.dat"})
CACHE_SECONDS = 3600
#: ``pack_files`` when the server is on a pack whose file can't be looked up now, and never was. An older friend's
#: app (before 0.31.5) refuses it with an error, before it changes anything.
UNKNOWN = {"kind": "unknown"}
KEPT = "pack-files.json"  # (in the server's state folder: what describe() found, by the pack's version)
KEPT_VERSIONS = 10
FOLDERS = ("resourcepacks", "shaderpacks")  # where a ``listed`` file may go in a friend's game folder
MAX_LISTED = 200
_SHA1 = re.compile(r"[0-9a-f]{40}")
_known: dict[tuple[str, str], tuple[float, dict | None]] = {}
_lock = threading.Lock()
_OTHER_CASE = str.maketrans(string.ascii_letters, string.ascii_uppercase + string.ascii_lowercase)


# ----------------------------------------------------------------- names that differ in capitals only (#776)
def plain(rel: str) -> str:
    """The same for names that a disk may take for one."""
    return unicodedata.normalize("NFC", rel).lower()


def one_file(base: Path, a: str, b: str) -> bool:
    """Whether two names in ``base`` are one file there: Windows' disks and most Macs' take Foo.jar and foo.jar for the
    same one, Linux' don't. The disk is asked."""
    if a == b or plain(a) != plain(b):
        return a == b
    one, other = base / a, base / b
    if not os.path.lexists(one) and not os.path.lexists(other):  # (none to ask by: as it takes the folder's own name)
        one = next((p for p in (base, *base.parents) if p.name.translate(_OTHER_CASE) != p.name and p.exists()), base)
        other = one.with_name(one.name.translate(_OTHER_CASE)) if one.name else one / "other"
    try:
        return os.path.samefile(one, other)
    except OSError:  # (one of them isn't there)
        return False


def other_names(base: Path, files: Iterable[str], names: Iterable[str]) -> dict[str, str]:
    """The ones of ``files`` (paths in ``base``) that ``names`` has too, spelled otherwise: name there -> name in ``names``."""
    names = set(names)
    by_plain = {plain(x): x for x in names}
    return {rel: name for rel in files if rel not in names and (name := by_plain.get(plain(rel))) and one_file(base, rel, name)}


def as_named(base: Path, files: dict[str, str], names: Iterable[str]) -> dict[str, str]:
    """``files`` (path in ``base`` -> sha1), each by the name it has in ``names``."""
    other, out = other_names(base, files, names), {}
    for rel, sha1 in files.items():
        name = other.get(rel, rel)
        if name not in out or (path := base / name).is_file() and sha1_file(path) == sha1:
            out[name] = sha1  # (noted by both names, from before #776: the one that says what's there)
    return out


def _nothing(*_a) -> None:
    pass


class Undo:
    """What an update of a friend's game changes in ``game_dir``, to put back when it can't go on, say because the game is
    open (#770). A cut-off one leaves its folder, which the next one deletes: that one gets everything again (#598)."""

    def __init__(self, game_dir: Path):
        self.game_dir, self.folder = game_dir, game_dir / ".craft-conductor-undo"
        self.kept: list[tuple[Path, Path | None]] = []
        self.done()

    def keep(self, path: Path, move: bool = False) -> None:
        """Before ``path`` is changed, or made. ``move``: the file goes from there."""
        if any(safearchive.is_link(p) for p in (path, *path.parents) if p != self.game_dir and self.game_dir in p.parents):
            return  # (what's behind a link isn't touched)
        saved = None
        if path.is_file():
            self.folder.mkdir(exist_ok=True)
            saved = self.folder / str(len(self.kept))
            private.replace(path, saved) if move else shutil.copy2(path, saved)
        elif os.path.lexists(path):
            return
        self.kept.append((path, saved))

    def back(self) -> None:
        for path, saved in reversed(self.kept):
            with contextlib.suppress(OSError):  # (one that's in use wasn't changed)
                if saved is None:
                    private.unlink(path)
                else:
                    private.replace(saved, path)  # (an antivirus may look at the new one just now)

    def done(self) -> None:
        self.kept = []
        removal.rmtree(self.folder, ignore_errors=True)


def rename_to(base: Path, rel: str) -> None:
    """Give a file that's there by another spelling of its name the one in ``rel``."""
    path = base / rel
    with contextlib.suppress(OSError):  # (in use: it stays the same file for this disk)
        there = os.listdir(path.parent)
        if path.name not in there:
            for name in there:
                if plain(name) == plain(path.name) and one_file(path.parent, name, path.name):
                    os.rename(path.parent / name, path)
                    return


# ----------------------------------------------------------------- the server's side
def describe(m) -> dict | None:
    """The modpack file the server ``m`` is on, for the friends' download: {kind, name, url, sha1,
    size}; None when it isn't on a pack, or the file can't be downloaded by other apps. While it can't be
    looked up: what was found last, else UNKNOWN (never None: a friend's Update would remove the files, #618)."""
    rec = m.config.modpack
    if rec is None or rec.source not in KINDS or m.loader.mods_folder != "mods":
        return None
    key, now = (rec.source, rec.version), time.monotonic()
    with _lock:
        hit = _known.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        found = hit[1]
    else:
        try:
            found, why = _curseforge(m, rec) if rec.source == "curseforge" else _modrinth(m, rec), "no answer about it"
        except Exception as e:  # (asked again next time)
            found, why = UNKNOWN, e
        if found == UNKNOWN:
            log.warning("couldn't look up the modpack's file for friends (%s): they get what was found last", why)
            kept = _kept(m, rec)
            return kept[rec.version] if rec.version in kept else next(reversed(kept.values()), None) or dict(UNKNOWN)
        if found is not None:
            listed = (_kept(m, rec).get(rec.version) or {}).get("listed")
            if listed is None:  # (a version's never change: looked up once)
                listed = _listed(m, rec)
            if listed is not None:
                # (CurseForge's addresses can have spaces and other letters in them)
                found = checked({**found, "listed": [{**f, "url": quote(f["url"], safe="%/:?&=+,;@!$'()*~#[]")} for f in listed]})
        with _lock:
            if len(_known) > 200:
                _known.clear()
            _known[key] = (now, found)
    _keep(m, rec, found)
    return found


def note_soon(m) -> None:
    """In the background: look up the file of the pack ``m`` is on now, when what it is isn't kept yet. So there's
    something to name when its site can't be reached on the day a friend updates (#618)."""
    rec = m.config.modpack
    if rec is None or rec.source not in KINDS:
        return
    kept = _kept(m, rec)
    if rec.version not in kept or "listed" not in (kept[rec.version] or {"listed": []}):
        threading.Thread(target=describe, args=(m,), daemon=True, name="pack-file").start()


def _kept(m, rec) -> dict[str, dict | None]:
    """What was found for this pack's versions, the last one friends were told about last."""
    try:
        data = json.loads(private.read_text(m.config.state_dir / KEPT))
        if (data["source"], data["project"]) != (rec.source, rec.project):  # (another pack's)
            return {}
        return {version: checked(info) for version, info in data["versions"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):  # (none yet, or damaged)
        return {}


def _keep(m, rec, found: dict | None) -> None:
    with _lock:
        before = list(_kept(m, rec).items())
        now = [*(x for x in before if x[0] != rec.version), (rec.version, found)][-KEPT_VERSIONS:]
        if now == before:
            return
        path = m.config.state_dir / KEPT
        tmp = path.with_name(f".{KEPT}.{os.getpid()}.tmp")
        try:
            path.parent.mkdir(exist_ok=True)  # (a server deleted while it was looked up: its folder stays gone)
            tmp.write_text(json.dumps({"source": rec.source, "project": rec.project, "versions": dict(now)}, indent=1),
                           encoding="utf-8")
            private.replace(tmp, path)
        except OSError as e:
            log.info("couldn't keep what the modpack's file is: %s", e)
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)


# (Each: the file; None when other apps can't download it; UNKNOWN when the answer doesn't say.)
def _curseforge(m, rec) -> dict | None:
    from .curseforgepack import _Api, _sha1
    provider = m.providers.get("curseforge")
    key = getattr(provider, "api_key", "") if provider is not None else ""
    if not key or not rec.version.isdigit():
        return UNKNOWN
    f = _Api(m.http, key).files([int(rec.version)]).get(int(rec.version))
    if not f:
        return UNKNOWN
    return _entry("curseforge", rec.name, f.get("downloadUrl"), _sha1(f), f.get("fileLength"))


def _modrinth(m, rec) -> dict | None:
    from .mods.modrinth import API
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}", rec.version):
        return UNKNOWN
    files = (m.http.get_json(f"{API}/version/{rec.version}") or {}).get("files") or []
    f = next((x for x in files if isinstance(x, dict) and x.get("primary")), files[0] if files else {})
    f = f if isinstance(f, dict) else {}
    return _entry("modrinth", rec.name, f.get("url"), (f.get("hashes") or {}).get("sha1"), f.get("size")) or UNKNOWN


def _listed(m, rec) -> list[dict] | None:
    """The resource packs and shaders this version of the pack lists; None when that can't be looked up now."""
    from . import curseforgepack, modpack
    try:
        if rec.source == "curseforge":
            key = getattr(m.providers.get("curseforge"), "api_key", "")
            return curseforgepack.preview(m.http, key, f"curseforge:{rec.version}")["listed"]
        info = modpack.version_info(m.http, rec.version)
        with tempfile.TemporaryDirectory() as tmp:
            index, z = modpack.read_index(m.http.download(info["url"], Path(tmp) / "pack.mrpack", sha1=info["sha1"],
                                                          sha512=info["sha512"], max_bytes=modpack.MAX_PACK))
            z.close()
            return modpack.players_packs(index)
    except Exception as e:  # (asked again later; friends get the rest meanwhile)
        log.info("couldn't look up the modpack's resource packs and shaders for friends: %s", e)
        return None


def _entry(kind: str, name, url, sha1, size) -> dict | None:
    from .clientpack import allowed_url
    if not isinstance(url, str) or not allowed_url(url) or not isinstance(sha1, str) or not _SHA1.fullmatch(sha1.lower()):
        return None  # (an author who keeps the pack to CurseForge's own app: friends get its mods only)
    return {"kind": kind, "name": str(name or "the modpack")[:100], "url": url, "sha1": sha1.lower(),
            "size": size if isinstance(size, int) and size >= 0 else 0}


# ----------------------------------------------------------------- the friend's side
def checked(info: object) -> dict | None:
    """``pack_files`` from a server, checked before it's acted on; raises ValueError."""
    from .clientpack import allowed_url
    if info is None:
        return None
    if isinstance(info, dict) and info.get("kind") == UNKNOWN["kind"]:
        return dict(UNKNOWN)
    if not isinstance(info, dict) or info.get("kind") not in KINDS or not allowed_url(str(info.get("url", ""))) \
            or not _SHA1.fullmatch(str(info.get("sha1", ""))):
        raise ValueError("the modpack's file isn't one Craft Conductor downloads")
    name = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(info.get("name") or "")).split())[:100] or "the modpack"
    size = info.get("size")
    out = {"kind": info["kind"], "name": name, "url": info["url"], "sha1": info["sha1"],
           "size": size if isinstance(size, int) and size >= 0 else 0}
    if isinstance(info.get("listed"), list):  # (not from an older server, or while it can't be looked up)
        out["listed"] = [x for f in info["listed"][:MAX_LISTED] if (x := _checked_file(f))]
    return out


def _checked_file(f: object) -> dict | None:
    """One of ``listed``, or None: a plain file name in one of FOLDERS. One that can't be downloaded from the mod sites
    (another site, no checksum, or its author wants it from the page) only has its page's address, for the friend to open."""
    from .clientpack import allowed_url
    from .mods.base import safe_file_name
    if not isinstance(f, dict) or not all(isinstance(f.get(k), str) for k in ("path", "url", "sha1")):
        return None
    folder, _, name = f["path"].partition("/")
    if folder not in FOLDERS or not safe_file_name(name) or not re.fullmatch(r"https://[!-~]{1,500}", f["url"]):
        return None
    return {"path": f["path"], "url": f["url"], "sha1": f["sha1"] if allowed_url(f["url"]) and _SHA1.fullmatch(f["sha1"]) else ""}


def _get_listed(http, info: dict, folder: Path, say: Callable[[str], None], ours: set[str] = frozenset(),
                theirs: set[str] = frozenset(), keep: Callable = _nothing) -> tuple[set[str], set[str], set[str]]:
    """Download the pack's ``listed`` files into ``folder``, where ``ours`` were put for the pack before. Any other file of
    that name is the friend's own and stays (``theirs``: said before). Returns the paths that are there for the pack, the
    friend's own, and the ones to ask for again next time: they're extras, so one that can't be had is only said."""
    from .modpack import MAX_PACK, _safe_target
    got: set[str] = set()
    own: set[str] = set()
    again: set[str] = set()
    for f in info.get("listed") or []:
        where, _, name = f["path"].partition("/")
        if not f["sha1"]:
            say(f"  download {name} yourself and put it in {where}: {f['url']}")
            continue
        try:
            target = _safe_target(folder, f["path"])
            if os.path.lexists(target) and f["path"] not in ours and f["path"] not in got:
                own.add(f["path"])
                if f["path"] not in theirs:
                    say(f"  {name} in {where} was there already: it's left as it is")
                continue
            if not (target.is_file() and sha1_file(target) == f["sha1"]):
                say(f"  downloading {name}")
                keep(target)
                http.download(f["url"], target, sha1=f["sha1"], max_bytes=MAX_PACK)
        except safearchive.UnsafeName as e:
            log.warning("left out the modpack's %s: %s", safearchive.printable(f["path"]), e)
            continue
        except (HttpError, HashMismatch, OSError) as e:
            if isinstance(e, HttpError) and e.status in (404, 410):
                say(f"  {name} is gone from its site: you get the rest without it")
                continue
            log.warning("couldn't get the modpack's %s: %s", safearchive.printable(f["path"]), e)
            say(f"  couldn't get {name} just now: you get the rest, and the next update tries it again")
            again.add(f["path"])
            if f["path"] not in ours or not ((at := _inside(folder, f["path"])) and at.is_file()):  # (else: the one from before stays meanwhile)
                continue
        got.add(f["path"])
    return got, own, again


def _not_now(say: Callable[[str], None]) -> None:
    say("  couldn't get the modpack's own settings and scripts just now: none of them were changed. Press Update again later")


def _download(http, info: dict, folder: Path) -> Path | None:
    """The pack's file; None when its site doesn't have it any more."""
    from .modpack import MAX_PACK
    try:
        return http.download(info["url"], folder / "pack.zip", sha1=info["sha1"], max_bytes=MAX_PACK)
    except HttpError as e:
        if e.status not in (404, 410):
            raise
        log.warning("the modpack's file is gone from its site (%s)", e)
        return None


def _members(path: Path, kind: str, base: Path) -> tuple[zipfile.ZipFile, list[tuple[zipfile.ZipInfo, tuple[str, ...]]]]:
    """The pack's own files for players (each checked: none can land outside ``base``)."""
    from .modpack import MAX_PACK_FILES, ModpackError, _override_members
    if kind == "curseforge":
        from .curseforgepack import read_manifest
        manifest, z = read_manifest(path)
        prefixes: tuple[str, ...] = (str(manifest.get("overrides") or "overrides") + "/",)
    else:
        safearchive.check_zip(path, MAX_PACK_FILES, ModpackError)
        try:
            z = zipfile.ZipFile(path)
        except Exception as e:
            raise ModpackError("the modpack's file is damaged") from safearchive.damage(e)
        prefixes = ("overrides/", "client-overrides/")  # (the second for players: it wins)
    try:
        return z, _override_members(z, base, "the modpack's files", prefixes)
    except BaseException:
        z.close()
        raise


def sync(http, info: dict | None, game_dir: Path, state: dict, say: Callable[[str], None] = print,
         others: Iterable[str] = (), keep: Callable = _nothing) -> int | None:
    """Put the pack's own files in ``game_dir`` (``info``: checked()). ``state`` is the game folder's
    record (join.MANIFEST): its ``pack_files`` says what was put there before, and is updated. Returns
    how many files were written (0: up to date), or None when they couldn't be had now. ``others``: paths of the server's
    mods and the friend's extras, there by now; one that was a file of the pack's own before stays (#783).
    ``keep``: Undo.keep, called before each change."""
    def remove(rels: set[str]) -> None:
        _remove(game_dir, rels - set(others) - other_names(game_dir, rels, others).keys(), keep)
    before = state.get("pack_files") if isinstance(state.get("pack_files"), dict) else {}
    placed_before = {p for p in before.get("files") or [] if isinstance(p, str)}
    if info is None:  # (the server isn't on a pack any more)
        remove(placed_before)
        state.pop("pack_files", None)
        return 0
    if info == UNKNOWN:  # (it is on one: what's here stays, and stays noted)
        return _not_now(say)
    asked = [f["path"] for f in info.get("listed") or []]
    theirs = {p for p in before.get("theirs") or [] if isinstance(p, str)}  # (the friend's own files of those names)

    def note(files: set[str], own: set[str], again: set[str]) -> None:
        state["pack_files"] = {"sha1": info["sha1"], "files": sorted(files), **({"theirs": sorted(own)} if own else {}),
                               **({"listed": [p for p in asked if p not in again]} if "listed" in info else {})}
    if before.get("sha1") == info["sha1"] and all(_inside(game_dir, p) and _inside(game_dir, p).is_file() for p in placed_before):
        # (not looked up when the rest was put here, or by an older version; one couldn't be had; or their own is gone)
        if "listed" in info and (before.get("listed") != asked or not all((at := _inside(game_dir, p)) and at.exists() for p in theirs)):
            got, own, again = _get_listed(http, info, game_dir, say, placed_before, theirs, keep)
            note(placed_before | got, own, again)
            return len(got - placed_before)
        return 0
    say(f"  downloading {info['name']}'s settings and scripts")
    placed: set[str] = set()
    with tempfile.TemporaryDirectory() as tmp:
        if (path := _download(http, info, Path(tmp))) is None:
            return _not_now(say)
        z, members = _members(path, info["kind"], game_dir)
        with z:
            from .packupdate import copy_member
            for old, new in other_names(game_dir, placed_before, [*("/".join(parts) for _, parts in members), *asked]).items():
                keep(game_dir / old)
                rename_to(game_dir, new)
                placed_before = placed_before - {old} | {new}
            for member, parts in members:
                rel = "/".join(parts)
                if len(parts) == 1 and parts[0].lower() in KEEP_THEIRS:
                    if not (game_dir / rel).exists():  # (their own: only when there's none yet, and not looked after)
                        _copy(z, member, game_dir, parts, copy_member)
                    continue
                keep(game_dir / rel, True)
                if _copy(z, member, game_dir, parts, copy_member):
                    placed.add(rel)
    if "listed" in info:
        got, own, again = _get_listed(http, info, game_dir, say, placed_before | placed, theirs, keep)
    else:  # (the server can't look them up now: what's here stays till it can)
        listed = {p for p in before.get("listed") or [] if isinstance(p, str)}
        got, own, again = {p for p in placed_before & listed if (at := _inside(game_dir, p)) and at.is_file()}, theirs, set()
    placed |= got
    remove(placed_before - placed)
    note(placed, own, again)
    return len(placed)


def changing(info: dict | None, state: dict) -> set[str]:
    """The files sync() may replace or take away."""
    before = state.get("pack_files") if isinstance(state.get("pack_files"), dict) else {}
    if info == UNKNOWN or info and before.get("sha1") == info["sha1"] and (
            "listed" not in info or before.get("listed") == [f["path"] for f in info["listed"]]):
        return set()
    return {p for p in before.get("files") or [] if isinstance(p, str)}


def _copy(z, member, base: Path, parts: tuple[str, ...], copy_member) -> bool:
    try:
        copy_member(z, member, base, parts)
        return True
    except safearchive.UnsafeName as e:
        log.warning("left out the modpack's %s: %s", safearchive.printable("/".join(parts)), e)
        return False


def _inside(base: Path, rel: str) -> Path | None:
    try:
        return base.joinpath(*safearchive.parts(rel))
    except safearchive.UnsafeName:
        return None


def _remove(game_dir: Path, rels: set[str], keep: Callable = _nothing) -> None:
    """The pack's files put there before that it doesn't have any more (never through a link)."""
    for rel in rels:
        path = _inside(game_dir, rel)
        if path is None or path.name.lower() in KEEP_THEIRS:
            continue
        if any(safearchive.is_link(p) for p in (path, *path.parents) if p != game_dir and game_dir in p.parents):
            continue
        try:
            if path.is_file():
                keep(path, True)
                path.unlink(missing_ok=True)
        except OSError as e:
            log.info("couldn't remove the modpack's old %s: %s", rel, e)


def add_to_zip(http, info: dict | None, out: zipfile.ZipFile, say: Callable[[str], None] = print) -> int | None:
    """Put the pack's own files in a modpack zip made for a launcher to import (its overrides/ folder).
    Names already in ``out`` stay as they are (the server's address in servers.dat, the mods). Returns as sync() does."""
    if info is None:
        return 0
    if info == UNKNOWN:
        return _not_now(say)
    say(f"  downloading {info['name']}'s settings and scripts")
    taken, added = set(out.namelist()), 0
    with tempfile.TemporaryDirectory() as tmp:
        if (path := _download(http, info, Path(tmp))) is None:
            return _not_now(say)
        z, members = _members(path, info["kind"], Path(tmp))
        with z:
            from .packupdate import open_member
            # (of one that's there twice, the players' own is the later one, and wins: as in sync, #784)
            for parts, member in {parts: member for member, parts in members}.items():
                name = "overrides/" + "/".join(parts)
                if name in taken or len(parts) == 1 and parts[0].lower() == "servers.dat":
                    continue
                with open_member(z, member) as src, out.open(name, "w") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                taken.add(name)
                added += 1
        for rel in sorted(_get_listed(http, info, Path(tmp) / "listed", say)[0]):
            if (name := f"overrides/{rel}") not in taken:
                out.write(Path(tmp) / "listed" / rel, name)
                taken.add(name)
                added += 1
    return added
