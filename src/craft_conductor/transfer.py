"""Moving a server to another computer: export it to one .zip, import it there.

The export holds everything the server is: ``craft-conductor.toml``, ``craft-conductor.lock.json`` and the
server folder (worlds, mods, configs, server.properties, ops and whitelist, the
installed Minecraft and loader), your own mod files for players, plus backups if asked; the
parts chosen when it's made (parts.py). Left out: logs, crash reports, craft-conductor's own
``.craft-conductor`` folder (the Java it downloaded suits only this computer; the new one downloads
its own on first start) except its record of what a modpack put where (packupdate.py), and the
passwords, keys and IP bans (parts.SENSITIVE), except those chosen to go along: they're locked with
a password made for the export (secretzip.py), which the import asks for.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import time
import tomllib
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import (__version__, backup, clientpack, config as configmod, lock as lockmod, modpack, packupdate, parts, private,
               safearchive, secretzip)
from .properties import SECRET_KEYS
from .config import ConfigError
from .livefiles import LiveFile
from .mods.base import safe_file_name
from .removal import rmtree

log = logging.getLogger(__name__)

FORMAT = 1
MANIFEST = "craft-conductor-export.json"
SKIP_IN_SERVER = {"logs", "crash-reports", "debug", ".craft-conductor"}
LOCKED_ZIP = "craft-conductor-locked.zip"  # the secrets chosen to go along, locked with a password (secretzip.py)
CLIENT_MODS = "client-mods"                 # (clientpack.CLIENT_DIR: your own mod files for players)
PACK_RECORD = packupdate.STATE              # what the modpack put where: without it, updating the pack can't tell (#589)
MAX_PACK_RECORD = 50 << 20                  # (a big pack's is a few megabytes)
SKIP_NAMES = {"session.lock"}  # the running world's lock; Minecraft makes a new one
MAX_IMPORT = 1 << 40          # unpacked (worlds and backups included); the disk's free space decides first
MAX_IMPORT_FILES = 500_000


class TransferError(ValueError):
    pass


DAMAGED = "that file isn't a .zip, or it's damaged"


class NeedsPassword(TransferError):
    """The export holds a locked part: its password, or importing without it."""

    def __init__(self, locked: list[str]):
        super().__init__("this export's passwords and keys are locked: type the password it was made with")
        self.locked = locked


def _walk(base: Path, never=(), gone=lambda rel, e: None):
    """The files of a folder that go in an export, by their name in it. A link's are those it leads to (a .zip holds
    no links); ``gone`` is told of one that leads nowhere."""
    for path, rel in backup.Links(base, never).walk(SKIP_IN_SERVER, gone):
        if rel.rsplit("/", 1)[-1] not in SKIP_NAMES:
            yield path, rel


def _zip_info(path: Path, name: str) -> zipfile.ZipInfo:
    """``ZipInfo.from_file``, for a file of any date: a .zip holds 1980 to 2107, so another gets the nearest (#709)."""
    st = path.stat()
    try:
        date = time.localtime(st.st_mtime)[:6]
    except (OSError, OverflowError, ValueError):  # (Windows has no local time for one before 1970)
        date = (1980, 1, 1, 0, 0, 0) if st.st_mtime < 0 else (2107, 12, 31, 23, 59, 59)
    info = zipfile.ZipInfo(name, min(max(date, (1980, 1, 1, 0, 0, 0)), (2107, 12, 31, 23, 59, 59)))
    info.external_attr = (st.st_mode & 0xFFFF) << 16
    return info


def _zip_name(name: str) -> str:
    """A file's name as a .zip can hold it: on Linux one can be in an old encoding, which Python shows as half
    letters. Those are read as Western European, the likeliest (#709)."""
    def readable(part: str) -> str:
        try:
            part.encode("utf-8")
            return part
        except UnicodeEncodeError:
            pass
        try:
            return part.encode("utf-8", "surrogateescape").decode("cp1252", "replace")
        except UnicodeEncodeError:
            return re.sub("[\ud800-\udfff]", "\ufffd", part)
    return "/".join(map(readable, name.split("/")))


def export_name(name: str) -> str:
    """The export's file name: the server's name with its letters in any language ("Rückkehr Café", #300),
    without what a file name can't hold (slashes, colons, control and direction characters)."""
    import unicodedata
    name = unicodedata.normalize("NFC", name)  # (é as one letter, not e and an accent that would be dropped)
    safe, letter = "", False
    for c in name:
        # (the signs that join a letter count too, as Hindi's and Thai's vowels: \w doesn't know them, #738. Only on a
        # letter that stays: an emoji has some of its own, which can't be seen)
        kind = unicodedata.category(c)[0]
        stays = letter if kind == "M" else bool(re.match(r"[\w '.()-]", c))
        letter = stays and kind in "LM"
        safe += c if stays else ""
    safe = safe.strip(" .")[:50].strip(" .") or "server"
    return f"{safe} {datetime.now().strftime('%Y-%m-%d %H%M')}.craft-conductor.zip"


def sensitive_present(manager) -> set[str]:
    """Which secrets (parts.SENSITIVE) this server has, so the page only offers those."""
    found = set()
    try:
        data = tomllib.loads(configmod.read_text(manager.config.path))
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    for item, (table, key) in parts.TOML_SECRETS.items():
        if isinstance(data.get(table), dict) and str(data[table].get(key) or "").strip():
            found.add(item)
    props = manager.server_dir / "server.properties"
    if props.is_file() and parts.properties_without_secrets(props.read_bytes().decode("latin-1"))[1]:
        found.add("rcon")
    bans = manager.server_dir / "banned-ips.json"
    try:
        if json.loads(bans.read_text(encoding="utf-8-sig")):
            found.add("ip_bans")
    except (OSError, ValueError):
        pass
    return found


def parts_present(manager) -> list[str]:
    """Which of parts.CHOICES this server has anything of (a map only once one is added)."""
    from .properties import read_properties
    level = read_properties(manager.server_dir / "server.properties").get("level-name") or "world"
    have = {part for _, part in parts.split(manager.server_dir, level)}
    if "mods" not in have and clientpack_dir(manager.config).is_dir():
        have.add("mods")
    return [p for p in parts.CHOICES if p in have]


def clientpack_dir(config) -> Path:
    from .clientpack import client_dir
    return client_dir(config)


def export(manager, dest: Path, include_backups: bool = False, say: Callable[[str], None] = log.info,
           keep_secrets: bool = False, holds=None, secrets=(), password: str | None = None) -> Path:
    """Write the server to ``dest`` (a .zip). The server should be stopped (or saving paused).

    ``holds``: the parts (parts.CHOICES) it carries; all of them when None. Passwords, keys and
    IP bans are left out, except the ``secrets`` chosen (parts.SENSITIVE), which go in locked with
    ``password`` (secretzip.py); logs never go. ``keep_secrets``: everything as it is (a copy made
    on this computer, to try a beta)."""
    cfg, lk = manager.config, manager.lock
    from .properties import read_properties, server_name
    server_dir = manager.server_dir
    props_path = server_dir / "server.properties"
    props = read_properties(props_path)
    level = props.get("level-name") or "world"
    holds = set(parts.CHOICES) if holds is None or keep_secrets else set(holds) & set(parts.CHOICES)
    chosen = set() if keep_secrets else set(secrets)
    if chosen - set(parts.SENSITIVE):
        raise ValueError(f"unknown secrets: {sorted(chosen - set(parts.SENSITIVE))}")
    settings = configmod.read_text(cfg.path)
    props_text = props_path.read_bytes().decode("latin-1") if props_path.is_file() else None
    present = sensitive_present(manager)
    locked_files: dict[str, bytes] = {}
    if not keep_secrets:
        toml_secrets = {}
        data = tomllib.loads(settings)
        for item, (table, key) in parts.TOML_SECRETS.items():
            value = data.get(table, {}).get(key) if isinstance(data.get(table), dict) else None
            if isinstance(value, str) and value.strip():
                settings = configmod.with_value(settings, table, key, '""')
                if item in chosen:
                    toml_secrets[f"{table}.{key}"] = value
        prop_secrets = {}
        if props_text is not None:
            props_text, prop_secrets = parts.properties_without_secrets(props_text)
        if toml_secrets or ("rcon" in chosen and prop_secrets):
            locked_files["secrets.json"] = json.dumps(
                {"toml": toml_secrets, "properties": prop_secrets if "rcon" in chosen else {}}, indent=1).encode()
        if "ip_bans" in chosen and "ip_bans" in present:
            locked_files["server/banned-ips.json"] = (server_dir / "banned-ips.json").read_bytes()
    locked = sorted(present & chosen) if locked_files else []
    if locked and not password:
        raise ValueError("locking secrets in an export takes a password")
    left_out = [] if keep_secrets else sorted(present - set(locked))
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.part")
    files = 0
    try:
        # This account's only, as long as it's here (a copy elsewhere gets that place's permissions).
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
        private.protect(tmp)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=5, allowZip64=True) as z:
            z.writestr(MANIFEST, json.dumps({
                "format": FORMAT, "name": server_name(props, cfg.root.name), "folder": cfg.root.name,
                "minecraft": lk.minecraft, "loader": lk.loader, "craft-conductor": __version__,
                "exported": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "backups": include_backups, "holds": sorted(holds), "left_out": left_out, "locked": locked,
                # (the same server, moved: its friends keep their setup of it, #254)
                **({"friends_id": fid} if (fid := clientpack.read_friends_id(cfg)) else {})}, indent=2))
            z.writestr(configmod.CONFIG_NAME, settings)
            if (cfg.root / lockmod.LOCK_NAME).exists():
                z.writestr(lockmod.LOCK_NAME, (cfg.root / lockmod.LOCK_NAME).read_bytes())
            if cfg.modpack is not None and (record := packupdate.state_path(cfg.root)).is_file():
                z.writestr(PACK_RECORD, record.read_bytes())
            if locked:
                z.writestr(LOCKED_ZIP, secretzip.encrypt(locked_files, password))
            last = time.monotonic()

            def add(path: Path, name: str) -> None:
                nonlocal files, last
                if (known := _zip_name(name)) != name:
                    say(f"exporting: a file's name isn't in an encoding a .zip knows, so it's in the export as {known}")
                    name = known
                try:  # (the server may be running: livefiles.py)
                    with LiveFile(path) as f:
                        info = _zip_info(path, name)
                        info.compress_type, info.file_size = z.compression, f.size
                        info._compresslevel = z.compresslevel  # (as ZipFile.write does)
                        with z.open(info, "w") as out:
                            shutil.copyfileobj(f, out, 1 << 20)
                except FileNotFoundError:  # (gone since the folder was listed)
                    return
                files += 1
                if time.monotonic() - last > 5:
                    say(f"exporting: {files} files so far")
                    last = time.monotonic()

            def gone(rel: str, e: OSError) -> None:
                if "world" in holds and parts.part_of(rel, level) == "world":  # (an export without it says it has one)
                    raise e
                log.warning("the export is made without %s: %s", rel, e)
            if server_dir.is_dir():
                for path, rel in _walk(server_dir, [cfg.backups.dir], gone):
                    if path.is_relative_to(cfg.backups.dir):
                        continue
                    if not keep_secrets:
                        if rel == "server.properties":
                            continue  # (below, without its secrets)
                        part = parts.part_of(rel, level)
                        if part in parts.LOCKED or (part in parts.CHOICES and part not in holds):
                            continue
                    add(path, f"server/{rel}")
                if props_text is not None and not keep_secrets:
                    z.writestr("server/server.properties", props_text.encode("latin-1"))
            client = clientpack_dir(cfg)
            if "mods" in holds and client.is_dir():  # (your own mod files for players)
                for path, rel in _walk(client):
                    add(path, f"{CLIENT_MODS}/{rel}")
            if include_backups and cfg.backups.dir.is_dir():
                for path, rel in _walk(cfg.backups.dir):
                    add(path, f"backups/{rel}")
        dest = _put_in_place(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    say(f"exported {files} files to {dest} ({dest.stat().st_size / 1e6:.0f} MB)")
    return dest


def _put_in_place(tmp: Path, dest: Path) -> Path:
    """Give the finished export its name, never replacing another file: one by that name already
    (two exports in the same minute: #137) makes this ``<name> (2).craft-conductor.zip``, and so on."""
    suffix = ".craft-conductor.zip" if dest.name.endswith(".craft-conductor.zip") else dest.suffix
    stem = dest.name[:len(dest.name) - len(suffix)]
    for n in range(1, 1000):
        candidate = dest if n == 1 else dest.with_name(f"{stem} ({n}){suffix}")
        try:
            os.link(tmp, candidate)  # (fails when there's a file by that name: nothing is replaced)
            return candidate
        except FileExistsError:
            continue
        except OSError:  # (a drive without links)
            if candidate.exists():
                continue
            os.replace(tmp, candidate)
            return candidate
    raise OSError(f"there are too many exports named {dest.name} in {dest.parent}")


def read_manifest(archive: Path) -> dict:
    safearchive.check_zip(archive, MAX_IMPORT_FILES, TransferError)
    member = None
    try:
        with zipfile.ZipFile(archive) as z:
            names = set(z.namelist())
            member = z.getinfo(MANIFEST) if MANIFEST in names and configmod.CONFIG_NAME in names else None
            raw = z.read(member) if member else None
    except Exception as e:
        raise TransferError(DAMAGED) from safearchive.damage(e, member)
    if raw is None:
        raise TransferError("that file isn't a Craft Conductor server export (made with Export on a server's Settings page)")
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise TransferError("the export's details are damaged") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise TransferError("that export was made by a newer Craft Conductor; update Craft Conductor first")
    # (an export can come from anyone: what's read from it is the kind it should be, or left out)
    for key in ("name", "folder"):
        if not isinstance(data.get(key), str):
            data.pop(key, None)
    for key in ("locked", "left_out"):
        value = data.get(key)
        data[key] = [x for x in value if isinstance(x, str)] if isinstance(value, list) else []
    if not (isinstance(data.get("friends_id"), str) and clientpack.FRIENDS_ID_FORM.fullmatch(data["friends_id"])):
        data.pop("friends_id", None)
    return data


def _member_parts(name: str) -> tuple[str, ...]:
    """Where a member of an export goes, relative to the new server's folder; raises
    safearchive.UnsafeName for anything outside the places an export holds."""
    found = safearchive.parts(name)
    if name == PACK_RECORD:
        return (configmod.STATE_DIR, PACK_RECORD)
    if found[0] not in ("server", "backups", CLIENT_MODS) and name not in (configmod.CONFIG_NAME, lockmod.LOCK_NAME):
        raise safearchive.UnsafeName("it isn't a place Craft Conductor writes to")
    return found


def import_into(archive: Path, root: Path, say: Callable[[str], None] = log.info,
                password: str | None = None, skip_locked: bool = False) -> dict:
    """Unpack an export into ``root`` (a new, empty folder). An export with a locked part (the
    passwords, keys and IP bans chosen when it was made) needs its ``password``
    (NeedsPassword, before anything is written), unless ``skip_locked``: then those are left out."""
    manifest = read_manifest(archive)
    locked = [x for x in manifest.get("locked") or [] if x in parts.SENSITIVE]
    opened = None
    if locked and not skip_locked:
        if not password or not password.strip():
            raise NeedsPassword(locked)
        member = None
        try:
            with zipfile.ZipFile(archive) as z:
                member = z.getinfo(LOCKED_ZIP)
                data = z.read(member)
        except KeyError:
            raise TransferError("the export's locked part is missing") from None
        except Exception as e:
            raise TransferError("the export's locked part is damaged") from safearchive.damage(e, member)
        try:
            opened = secretzip.decrypt(data, password.strip())
        except secretzip.BadPassword:
            raise TransferError("that password isn't the one this export was locked with") from None
        except ValueError as e:
            raise TransferError(f"the export's locked part can't be read: {e}") from None
    if root.exists() and any(root.iterdir()):
        raise TransferError(f"{root} isn't empty")
    with zipfile.ZipFile(archive) as z:
        infos = [i for i in z.infolist() if not i.is_dir() and i.filename not in (MANIFEST, LOCKED_ZIP)]
    if len(infos) > MAX_IMPORT_FILES:  # (the end record understated it)
        raise TransferError(f"that export holds too many files ({len(infos):,}; at most {MAX_IMPORT_FILES:,})")
    total = sum(i.file_size for i in infos)
    if total > MAX_IMPORT:
        raise TransferError(f"that export is too big to import (it unpacks to {safearchive.size_words(total)})")
    safearchive.ensure_space(root, total, TransferError, "that server")
    root.mkdir(parents=True, exist_ok=True)
    count = 0
    skipped = safearchive.Skipped(f"the export {safearchive.printable(archive.name)}")
    try:
        with zipfile.ZipFile(archive) as z:
            for member in infos:
                try:
                    with safearchive.open_new(root, _member_parts(member.filename)) as out, \
                            safearchive.Member(z, member, TransferError(DAMAGED)) as src:
                        shutil.copyfileobj(src, out, 1 << 20)
                except safearchive.UnsafeName as e:
                    skipped.add(member.filename, str(e))
                    continue
                count += 1
        skipped.log()
        path = root / configmod.CONFIG_NAME
        # The export's folders, wherever they were on the old computer, are now inside root.
        configmod.set_value(path, "server", "dir", '"server"')
        configmod.set_value(path, "backups", "dir", '"backups"')
        configmod.unset_value(path, "backups", "copy_to")  # (a folder of the old computer's)
        if opened is not None:
            _apply_locked(root, opened)
        _new_rcon_password(root / "server" / "server.properties")
        cfg = configmod.load(root)  # it must still make sense
        _fix_launch(root)
        _check_pack_record(cfg)
        if manifest.get("friends_id"):  # (its id for friends' computers: hub.import_archive makes a new one for a copy)
            cfg.state_dir.mkdir(parents=True, exist_ok=True)
            (cfg.state_dir / clientpack.FRIENDS_ID).write_text(manifest["friends_id"] + "\n", encoding="ascii")
    except (ConfigError, OSError, zipfile.BadZipFile, ValueError, RuntimeError) as e:  # (RuntimeError: a password, or a packing Python can't read)
        rmtree(root, ignore_errors=True)
        raise TransferError(f"couldn't import it: {e}") from e
    say(f"imported {manifest.get('name') or manifest.get('folder') or 'a server'} ({count} files)")  # (no name: damaged, #287)
    left_out = [x for x in manifest.get("left_out") or [] if x in parts.SENSITIVE]
    return {**manifest, "opened": locked if opened is not None else [],
            "left_out": sorted(set(left_out) | (set(locked) if opened is None else set()))}


def _apply_locked(root: Path, files: dict[str, bytes]) -> None:
    """Put an export's locked passwords, keys and IP bans into the new server. Only those: the
    settings it may set are the known secrets."""
    try:
        data = json.loads(files.get("secrets.json", b"{}"))
    except ValueError:
        raise TransferError("the export's locked part is damaged") from None
    allowed = {f"{table}.{key}" for table, key in parts.TOML_SECRETS.values()}
    for dotted, value in (data.get("toml") or {}).items():
        if dotted in allowed and isinstance(value, str):
            table, key = dotted.split(".", 1)
            configmod.set_value(root / configmod.CONFIG_NAME, table, key, json.dumps(value))
    secrets_found = {k: v for k, v in (data.get("properties") or {}).items() if k in SECRET_KEYS and isinstance(v, str)}
    props = root / "server" / "server.properties"
    if secrets_found and props.is_file():
        text = props.read_bytes().decode("latin-1")
        private.write_bytes(props, parts.properties_with_secrets(text, secrets_found).encode("latin-1"))
    if "server/banned-ips.json" in files:
        private.write_bytes(root / "server" / "banned-ips.json", files["server/banned-ips.json"])


def _check_pack_record(cfg) -> None:
    """An export can come from anyone: its record of the modpack is kept only when it's what one looks like. A
    damaged one read as an empty one would have the next pack update take the pack's mods for the owner's own."""
    path = packupdate.state_path(cfg.root)
    if path.exists() and not (cfg.modpack is not None and path.stat().st_size <= MAX_PACK_RECORD
                              and _is_pack_record(path.read_bytes())):
        log.warning("the export's record of its modpack can't be used: it was left out")
        path.unlink()


def _is_pack_record(raw: bytes) -> bool:
    try:
        data = json.loads(raw)
        mods, friends, files, removed = (data[k] for k in ("mods", "friends", "files", "removed"))
        players = data.get("players", {})  # (not in one from before 0.31.5)
        for name in [*files, *players]:
            safearchive.parts(name)
        return (all(configmod.PIN_KEY.fullmatch(k) and isinstance(v, str) for k, v in [*mods.items(), *friends.items()])
                and all(re.fullmatch(r"[0-9a-fA-F]{40}", v) for v in files.values())
                and isinstance(removed, list) and all(configmod.PIN_KEY.fullmatch(k) for k in removed)
                and all(_is_players_file(name, f) for name, f in players.items()))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):  # (of another kind somewhere)
        return False


def _is_players_file(name: str, f: dict) -> bool:
    """One of a pack's mods for players that aren't on its site (modpack.players_files), as friends are sent to it."""
    folder, _, jar = name.rpartition("/")
    hashes = {k: v for k, v in f.items() if k not in ("url", "server")}
    return (folder == "mods" and safe_file_name(jar) and jar.endswith(".jar") and modpack.pack_download(f["url"])
            and isinstance(f["server"], bool) and bool(hashes)
            and all(re.fullmatch({"sha1": r"[0-9a-f]{40}", "sha512": r"[0-9a-f]{128}"}[k], v) for k, v in hashes.items()))


def _new_rcon_password(props: Path) -> None:
    """RCON switched on without its password (it stayed on the other computer): a new one, so
    Craft Conductor's console commands from the command line keep working."""
    from .properties import read_properties, write_properties
    if not props.is_file():
        return
    values = read_properties(props)
    if values.get("enable-rcon", "").strip().lower() == "true" and not values.get("rcon.password", "").strip():
        write_properties(props, {"rcon.password": secrets.token_urlsafe(18)})
        log.info("the imported server's RCON password stayed on the other computer: it has a new one")


def _fix_launch(root: Path) -> None:
    """Forge/NeoForge start from win_args.txt on Windows and unix_args.txt elsewhere."""
    from .loaders.base import args_file_name
    lk = lockmod.load(root)
    want = args_file_name()
    changed = False
    for i, arg in enumerate(lk.launch):
        for other in ("win_args.txt", "unix_args.txt"):
            if arg.startswith("@") and arg.endswith(other) and other != want:
                lk.launch[i] = arg[: -len(other)] + want
                changed = True
    if changed:
        lockmod.save(root, lk, touch=False)
