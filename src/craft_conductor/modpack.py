"""Setting a server up from a Modrinth modpack (.mrpack).

A modpack fixes the Minecraft version and mod loader and lists its mods. craft-conductor reads
the pack's ``modrinth.index.json`` and:

* sets the server's loader and Minecraft version, and keeps it on that version
  (strategy "mods-only": the pack's mods are made to work together on it), with the loader held
  at the pack's build (players on the pack have that one);
* adds every mod hosted on Modrinth as a craft-conductor mod held at the version the pack lists (a pin: only
  the pack's next version changes it, and its dependencies are the pack's own to list);
* downloads other files the server needs (checked against their hashes);
* copies the pack's ``overrides/`` and ``server-overrides/`` (configs, scripts...)
  into the server folder.

Files marked client-only (``env.server == "unsupported"``) stay off the server: its mods go in the
friends' download (``client.mods``), held at the version the pack lists. Its mods that players need and
aren't on Modrinth (``players_files``) are remembered with the address the pack gives, so friends get
them too or are told where to download them (clientpack.py, #590).
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from . import config as configmod, safearchive
from .config import ModSpec
from .http import HashMismatch, HttpClient, HttpError
from .mods.base import ModError
from .mods.modrinth import API as MODRINTH

log = logging.getLogger(__name__)

LOADER_KEYS = {"fabric-loader": "fabric", "quilt-loader": "quilt", "neoforge": "neoforge", "forge": "forge"}
MODRINTH_FILE = re.compile(r"^https://cdn\.modrinth\.com/data/([A-Za-z0-9]{8})/versions/([A-Za-z0-9]{8})/[^/]+$")
DOWNLOAD_HOSTS = ("https://cdn.modrinth.com/", "https://github.com/", "https://raw.githubusercontent.com/",
                  "https://gitlab.com/")
MAX_PACK = 512 << 20
MAX_UNPACKED_PACK = 2 << 30   # the pack's own files (configs, scripts, resource packs), unpacked
MAX_PACK_FILES = 50_000
MAX_INDEX = 16 << 20          # modrinth.index.json
OVERRIDES = ("overrides/", "server-overrides/")  # in this order: the server's own overrides win


class ModpackError(ModError):
    pass


def _safe_target(base: Path, relative: str) -> Path:
    """``base / relative`` if it stays inside ``base``; raises safearchive.UnsafeName."""
    target = base.joinpath(*safearchive.parts(relative))
    try:
        target.resolve().relative_to(base.resolve())
    except ValueError:
        raise safearchive.UnsafeName("it would be written through a link to outside the server folder") from None
    return target


def pack_name(title: str, number: str, version_title: str = "") -> str:
    """A modpack version as people recognise it: "Vanilla Perfected 1.0.3+26.2 (Chaos Cubed Hotfix 3.0)",
    the pack's name and version number first, the version's own title after it when it says more."""
    title, number, version_title = (str(x or "").strip() for x in (title, number, version_title))
    out = " ".join(x for x in (title, number) if x)
    if version_title and version_title != number and version_title != title and version_title not in out:
        out = f"{out} ({version_title})" if out else version_title
    return out or "Modpack"


def version_info(http: HttpClient, version_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9]{8}", version_id or ""):
        raise ModpackError("that isn't a Modrinth modpack version")
    v = http.get_json(f"{MODRINTH}/version/{version_id}")
    files = [f for f in v.get("files", []) if f.get("filename", "").endswith(".mrpack")]
    if not files:
        raise ModpackError(f"{v.get('name', 'that version')} has no .mrpack file")
    f = next((x for x in files if x.get("primary")), files[0])
    try:  # (the pack's own name: a version's title alone, "Chaos Cubed Hotfix 3.0", doesn't say which pack, #197)
        title = str((http.get_json(f"{MODRINTH}/project/{v['project_id']}") or {}).get("title") or "")
    except HttpError:
        title = ""
    return {"id": v["id"], "project_id": v["project_id"],
            "name": pack_name(title, v.get("version_number", ""), v.get("name", "")),
            "url": f["url"], "sha1": f.get("hashes", {}).get("sha1"), "sha512": f.get("hashes", {}).get("sha512"),
            "minecraft": v.get("game_versions", []), "loaders": v.get("loaders", [])}


def read_index(pack: Path) -> tuple[dict, zipfile.ZipFile]:
    safearchive.check_zip(pack, MAX_PACK_FILES, ModpackError)
    try:
        z = zipfile.ZipFile(pack)
    except Exception as e:
        raise ModpackError("that file isn't a Modrinth modpack (.mrpack), or it's damaged") from safearchive.damage(e)
    try:
        info = z.getinfo("modrinth.index.json")
        if info.file_size > MAX_INDEX:
            raise ModpackError("that modpack's list of files is too big")
        index = json.loads(z.read(info))
    except Exception as e:
        z.close()
        if isinstance(e, ModpackError):
            raise
        if isinstance(e, (KeyError, ValueError)):
            raise ModpackError("that file isn't a Modrinth modpack (no modrinth.index.json)") from e
        raise ModpackError("the modpack's file is damaged") from safearchive.damage(e, info)
    files, deps = index.get("files", []) if isinstance(index, dict) else None, \
        index.get("dependencies", {}) if isinstance(index, dict) else None
    if not isinstance(files, list) or not all(isinstance(f, dict) for f in files) or not isinstance(deps, dict):
        z.close()
        raise ModpackError("that modpack's modrinth.index.json is damaged")
    if index.get("game") != "minecraft":
        z.close()
        raise ModpackError("that modpack isn't for Minecraft: Java Edition")
    # A pack can come from anyone: each detail read later is the kind it should be (one that isn't
    # stopped the install halfway, after the server's loader and Minecraft had changed).
    for f in files:
        f["path"] = f["path"] if isinstance(f.get("path"), str) else ""
        for key, kind in (("env", dict), ("hashes", dict), ("downloads", list)):
            if not isinstance(f.get(key), kind):
                f[key] = kind()
    index["dependencies"] = {k: v if isinstance(v, str) else "" for k, v in deps.items()}  # ("": the newest build)
    return index, z


def pack_download(url: object) -> bool:
    """Whether a pack's file may come from this address: https, and one of the sites a .mrpack may name."""
    if not isinstance(url, str) or not url.startswith(DOWNLOAD_HOSTS) or re.search(r"[\x00-\x20\x7f\\]", url):
        return False
    try:
        u = urlparse(url)
        return u.scheme == "https" and f"https://{u.netloc}/" in DOWNLOAD_HOSTS  # (no other port or name in it)
    except ValueError:
        return False


def _for_players(f: dict) -> bool:
    """Whether the pack marks this file as a mod players need."""
    path = str(f.get("path", ""))
    return path.startswith("mods/") and path.endswith(".jar") and (f.get("env") or {}).get("client") != "unsupported"


def _on_modrinth(f: dict, gone: set[str]) -> tuple[str, str] | None:
    """The Modrinth project and version of a pack's file; None for a file from elsewhere, or when the project is gone."""
    m = next((m for u in f.get("downloads", []) if isinstance(u, str) and (m := MODRINTH_FILE.match(u))), None)
    return (m.group(1), m.group(2)) if m and m.group(1) not in gone else None


def players_only(index: dict, gone: set[str]) -> dict[str, str]:
    """The pack's Modrinth mods that only run on players' computers: project id -> version id."""
    return dict(found for f in index.get("files", []) if (f.get("env") or {}).get("server") == "unsupported"
                and _for_players(f) and (found := _on_modrinth(f, gone)))


def players_files(index: dict, gone: set[str], http: HttpClient) -> dict[str, dict]:
    """The pack's mods players need that aren't on Modrinth (or whose project is gone from it): path ->
    {url, sha1, sha512, server}. ``server``: the server has it too, so friends get it while the server does."""
    from .clientpack import allowed_url
    from .mods.base import safe_file_name
    out = {}
    for f in index.get("files", []):
        if not _for_players(f) or _on_modrinth(f, gone):
            continue
        try:
            parts = safearchive.parts(str(f["path"]))
        except safearchive.UnsafeName:
            continue
        urls = [u for u in f["downloads"] if pack_download(u)]
        hashes = {k: f["hashes"][k].lower() for k in ("sha1", "sha512") if isinstance(f["hashes"].get(k), str)}
        if len(parts) != 2 or not safe_file_name(parts[1]) or not urls or not hashes:
            continue
        url = next((u for u in urls if allowed_url(u)), urls[0])
        server = f["env"].get("server") != "unsupported"
        if not server and allowed_url(url):
            # Friends download it by themselves, and one missing file would stop their whole setup: is it there?
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    http.download(url, Path(tmp) / "mod.jar", sha1=hashes.get("sha1"), sha512=hashes.get("sha512"))
                except (HttpError, HashMismatch, OSError) as e:
                    log.warning("%s isn't on Modrinth any more and its file couldn't be downloaded (%s): friends' "
                                "download goes without it", parts[1], e)
                    continue
        out["/".join(parts)] = {"url": url, "server": server, **hashes}
    return out


def players_packs(index: dict) -> list[dict]:
    """The resource packs and shaders among a pack's downloads: {path, url, sha1} (see packfiles.py)."""
    from .clientpack import allowed_url
    out = []
    for f in index.get("files", []):
        urls = [u for u in f["downloads"] if pack_download(u)]
        path = str(f.get("path", ""))
        if path.startswith(("resourcepacks/", "shaderpacks/")) and f["env"].get("client") != "unsupported" and urls:
            out.append({"path": path, "url": next((u for u in urls if allowed_url(u)), urls[0]),
                        "sha1": str(f["hashes"].get("sha1") or "").lower()})
    return out


def _platform(index: dict) -> tuple[str, str, str]:
    """Minecraft, loader and the loader's build ("" if it doesn't say) declared by a Modrinth pack index."""
    deps = index.get("dependencies", {})
    minecraft = str(deps.get("minecraft", ""))
    keys = [k for k in deps if k in LOADER_KEYS]
    if not keys:
        return minecraft, "vanilla", ""
    return minecraft, LOADER_KEYS[keys[0]], configmod.loader_build(deps[keys[0]], minecraft)


def preview_file(pack: Path, http: HttpClient, name: str = "") -> dict:
    """Describe the server-side mods a .mrpack would add, without changing a server.

    Paths are the stable identifiers used by the setup UI when a person removes one pack
    mod. Project/version lookups only enrich the display; a failed metadata lookup does not
    make an otherwise valid pack impossible to inspect.
    """
    index, z = read_index(pack)
    with z:
        minecraft, loader, build = _platform(index)
        raw = []
        project_ids, version_ids = [], []
        client_only = 0
        for f in index.get("files", []):
            path = str(f.get("path", ""))
            if not path.startswith("mods/") or not path.endswith(".jar"):
                continue
            env = f.get("env") or {}
            included_on_server = env.get("server") != "unsupported"
            if not included_on_server:
                client_only += 1
            urls = [u for u in f.get("downloads", []) if isinstance(u, str)]
            match = next((MODRINTH_FILE.match(u) for u in urls if MODRINTH_FILE.match(u)), None)
            pid = match.group(1) if match else None
            vid = match.group(2) if match else None
            if pid:
                project_ids.append(pid)
            if vid:
                version_ids.append(vid)
            raw.append({
                "path": path,
                "name": Path(path).stem,
                "source": "modrinth" if pid else "modpack",
                "project_id": pid,
                "version_id": vid,
                "version": "",
                "channel": None,
                "minecraft": [minecraft] if minecraft else [],
                "loaders": [loader] if loader else [],
                "server_side": env.get("server", "required"),
                "client_side": env.get("client", "required"),
                "included_on_server": included_on_server,
            })

        projects = {}
        versions = {}
        asked = False
        try:
            from .mods.modrinth import ModrinthProvider
            projects = ModrinthProvider(http).projects(project_ids)
            asked = True
        except (HttpError, ModError):
            pass
        try:
            if version_ids:
                data = http.get_json(f"{MODRINTH}/versions", params={"ids": json.dumps(sorted(set(version_ids)))})
                versions = {v.get("id"): v for v in data if isinstance(v, dict) and v.get("id")}
        except HttpError:
            pass

        for m in raw:
            p = projects.get(m["project_id"]) or {}
            v = versions.get(m["version_id"]) or {}
            m["name"] = p.get("title") or m["name"]
            m["slug"] = p.get("slug") or ""
            m["gone"] = asked and bool(m["project_id"]) and m["project_id"] not in projects  # (from Modrinth, #411)
            m["version"] = v.get("version_number") or ""
            m["channel"] = v.get("version_type") or None
            m["minecraft"] = list(v.get("game_versions") or m["minecraft"])
            m["loaders"] = list(v.get("loaders") or m["loaders"])

    return {
        "name": name or str(index.get("name") or pack.name),
        "minecraft": minecraft,
        "loader": loader,
        "loader_version": build,
        "mods": raw,
        "count": sum(1 for m in raw if m["included_on_server"]),
        "client_only": client_only,
    }


def preview(http: HttpClient, version_id: str) -> dict:
    """Download a Modrinth pack version and return its mod-management preview."""
    info = version_info(http, version_id)
    with tempfile.TemporaryDirectory() as tmp:
        pack = http.download(info["url"], Path(tmp) / "pack.mrpack", sha1=info["sha1"], sha512=info["sha512"])
        if pack.stat().st_size > MAX_PACK:
            raise ModpackError("that modpack is too big")
        return preview_file(pack, http, name=info["name"])


def _override_members(z: zipfile.ZipFile, server_dir: Path, what: str,
                      prefixes: tuple[str, ...] = OVERRIDES) -> list[tuple[zipfile.ZipInfo, tuple[str, ...]]]:
    """The pack's own files to copy (``prefixes``: overrides/, then server-overrides/), checked before anything
    is written: names that could land outside the server folder are left out (and logged), and
    a pack that unpacks to too much, or more than the disk has room for, is refused."""
    infos = z.infolist()
    if len(infos) > MAX_PACK_FILES:  # (the end record understated it)
        raise ModpackError(f"that modpack holds too many files ({len(infos):,}; at most {MAX_PACK_FILES:,})")
    skipped = safearchive.Skipped(what)
    out = []
    for prefix in prefixes:
        for member in infos:
            if member.filename.startswith(prefix) and not member.is_dir():
                try:
                    out.append((member, safearchive.parts(member.filename[len(prefix):])))
                except safearchive.UnsafeName as e:
                    skipped.add(member.filename, str(e))
    skipped.log()
    total = sum(m.file_size for m, _ in out)
    if total > MAX_UNPACKED_PACK:
        log.warning("refused %s: its files unpack to %s (at most %s)", what, safearchive.size_words(total),
                    safearchive.size_words(MAX_UNPACKED_PACK))
        raise ModpackError(f"that modpack is too big: its files unpack to {safearchive.size_words(total)}")
    safearchive.ensure_space(server_dir, total, ModpackError, "that modpack")
    return out


def other_files(index: dict, server_dir: Path, gone: set[str] = frozenset()) -> list[tuple[str, str, dict]]:
    """The files a pack lists that the server needs and aren't Modrinth mods (a mod hosted on
    GitHub, one ``gone`` from Modrinth, a config): (path in the server folder, its download, its hashes).
    Names that would land outside the server folder are left out."""
    out = []
    for f in index.get("files", []):
        if (f.get("env") or {}).get("server") == "unsupported":
            continue
        path = str(f.get("path", ""))
        urls = [u for u in f.get("downloads", []) if isinstance(u, str)]
        if path.startswith("mods/") and path.endswith(".jar") and _on_modrinth(f, gone):
            continue
        url = next((u for u in urls if u.startswith(DOWNLOAD_HOSTS)), None)
        hashes = f.get("hashes") if isinstance(f.get("hashes"), dict) else {}
        if not url or not (hashes.get("sha1") or hashes.get("sha512")):
            continue
        try:
            _safe_target(server_dir, path)
        except safearchive.UnsafeName:
            continue
        out.append(("/".join(safearchive.parts(path)), url, hashes))
    return out


def apply(root: Path, version_id: str, http: HttpClient, exclude: tuple[str, ...] | list[str] = ()) -> dict:
    """Install a modpack version into the server at ``root`` (whose craft-conductor.toml exists).

    ``exclude`` contains exact ``mods/*.jar`` paths the user removed in the setup UI.
    """
    info = version_info(http, version_id)
    with tempfile.TemporaryDirectory() as tmp:
        pack = http.download(info["url"], Path(tmp) / "pack.mrpack", sha1=info["sha1"], sha512=info["sha512"])
        if pack.stat().st_size > MAX_PACK:
            raise ModpackError("that modpack is too big")
        return apply_file(root, pack, http, name=info["name"], exclude=exclude, origin=(info["project_id"], info["id"]))


def apply_file(root: Path, pack: Path, http: HttpClient, name: str = "", exclude: tuple[str, ...] | list[str] = (),
               origin: tuple[str, str] | None = None) -> dict:
    """``origin``: the pack's Modrinth project and version, remembered for updating the pack (packupdate.py)."""
    from . import packupdate
    index, z = read_index(pack)
    with z:
        minecraft, loader, build = _platform(index)
        if not re.fullmatch(r"\d+(\.\d+){1,3}(-[A-Za-z0-9.]+)?", minecraft):
            raise ModpackError("the modpack doesn't say which Minecraft version it's for")
        what = f"the modpack {safearchive.printable(name or str(index.get('name') or pack.name))}"
        # Every check that can refuse the pack happens before the server's settings change.
        overrides = _override_members(z, configmod.load(root).server.dir, what)
        cfg_path = root / configmod.CONFIG_NAME
        configmod.set_value(cfg_path, "server", "loader", json.dumps(loader))
        configmod.set_value(cfg_path, "server", "minecraft", json.dumps(minecraft))
        configmod.hold_loader(cfg_path, build)  # (the pack's build: players on the pack have it)
        configmod.set_value(cfg_path, "updates", "strategy", '"mods-only"')
        cfg = configmod.load(root)
        server_dir = cfg.server.dir
        server_dir.mkdir(parents=True, exist_ok=True)
        listed = {s.id for s in cfg.mods}

        added, local, skipped, removed, unavailable, left_files = [], [], 0, 0, [], {}
        held, left_out, files = {}, [], {}  # (what's remembered for updating the pack: packupdate.py)
        excluded = set(exclude)
        gone = _gone_projects(http, index)
        lists = packupdate.players_lists(server_dir, [*(parts for _, parts in overrides),
                                                      *(tuple(rel.split("/")) for rel, _, _ in other_files(index, server_dir, gone))])
        unsafe = safearchive.Skipped(f"the downloads listed by {what}")
        for f in index.get("files", []):
            if (f.get("env") or {}).get("server") == "unsupported":
                skipped += 1
                continue
            path = str(f.get("path", ""))
            if path in excluded and path.startswith("mods/") and path.endswith(".jar"):
                removed += 1
                left = next((MODRINTH_FILE.match(u) for u in f.get("downloads", []) if isinstance(u, str) and MODRINTH_FILE.match(u)), None)
                if left:
                    left_out.append(f"modrinth:{left.group(1)}")
                    left_files[f"modrinth:{left.group(1)}"] = left.group(2)
                continue
            try:
                target = _safe_target(server_dir, path)
            except safearchive.UnsafeName as e:
                unsafe.add(path, str(e))
                continue
            parts = safearchive.parts(path)
            if parts in lists:
                continue
            urls = [u for u in f.get("downloads", []) if isinstance(u, str)]
            m = next((MODRINTH_FILE.match(u) for u in urls if MODRINTH_FILE.match(u)), None)
            if m and path.startswith("mods/") and path.endswith(".jar") and m.group(1) not in gone:
                pid = m.group(1)
                if pid not in listed:
                    # Held at the version the pack lists (see curseforgepack.apply).
                    configmod.append_mod(cfg_path, ModSpec("modrinth", pid, required=True, pack=True))
                    configmod.set_pin(cfg_path, f"modrinth:{pid}", configmod.Pin(m.group(2), minecraft))
                    listed.add(pid)
                    added.append(pid)
                    held[f"modrinth:{pid}"] = m.group(2)
                continue
            url = next((u for u in urls if u.startswith(DOWNLOAD_HOSTS)), None)
            hashes = f.get("hashes") or {}
            if not url or not (hashes.get("sha1") or hashes.get("sha512")):
                continue

            def fetch(folder: Path) -> None:
                http.download(url, _safe_target(folder, path), sha1=hashes.get("sha1"), sha512=hashes.get("sha512"))
            if m and m.group(1) in gone:
                # A mod no longer on Modrinth (#411): the file the pack holds it at, as the pack lists it, or
                # the pack goes on without it (and says so) rather than failing as a whole.
                try:
                    packupdate.put_file(server_dir, parts, fetch, root)
                except (HttpError, OSError) as e:
                    log.warning("%s isn't on Modrinth any more and its file couldn't be downloaded (%s): the "
                                "server is set up without it", target.name, e)
                    unavailable.append(target.name)
                    continue
                log.info("%s isn't on Modrinth any more: using the file %s lists", target.name, what)
            else:
                packupdate.put_file(server_dir, parts, fetch, root)
            local.append(path)
            if hashes.get("sha1"):
                files["/".join(parts)] = str(hashes["sha1"]).lower()

        unsafe.log()
        # Its mods for players only: in the friends' download, at the version the pack lists too (as a
        # CurseForge pack's), unless you put the mod on the server yourself.
        friends = players_only(index, gone)
        cfg = configmod.load(root)
        theirs = [pid for pid in friends if pid not in listed]
        if theirs:
            configmod.set_client_mods(cfg_path, list(dict.fromkeys([*cfg.client.mods, *theirs])), cfg.client.channels)
        for pid in theirs:
            if f"modrinth:{pid}" not in cfg.pins:
                configmod.set_pin(cfg_path, f"modrinth:{pid}", configmod.Pin(friends[pid], minecraft))
        players = players_files(index, gone, http)
        copied = 0
        blocked = safearchive.Skipped(what)
        for member, parts in overrides:
            if parts in lists:
                continue
            try:
                files["/".join(parts)] = packupdate.put_file(server_dir, parts, lambda folder: packupdate.copy_member(z, member, folder, parts), root)
            except safearchive.UnsafeName as e:
                blocked.add(member.filename, str(e))
                continue
            copied += 1
        blocked.log()
    title = name or index.get("name", "modpack")
    if origin is not None:
        packupdate.record(root, "modrinth", origin[0], origin[1], str(title), held, left_out,
                          {f"modrinth:{pid}": vid for pid, vid in friends.items()}, files, players)
    log.info("applied %s: Minecraft %s, %s, %d mods from Modrinth, %d for players, %d other files, %d config files",
             title, minecraft, loader, len(added), len(theirs), len(local), copied)
    return {"name": title, "minecraft": minecraft, "loader": loader, "mods": len(added), "files": len(local),
            "overrides": copied, "client_only": skipped, "removed": removed, "unavailable": unavailable, "left_out": left_files}


def _gone_projects(http: HttpClient, index: dict) -> set[str]:
    """The pack's Modrinth mods whose project is gone from Modrinth (#411), asked for in a few requests.
    When Modrinth can't be asked, none are taken as gone (the install then says what's wrong)."""
    pids = sorted({m.group(1) for f in index.get("files", []) if isinstance(f, dict)
                   for u in f.get("downloads", []) if isinstance(u, str) and (m := MODRINTH_FILE.match(u))})
    found: set[str] = set()
    for i in range(0, len(pids), 300):
        part = pids[i:i + 300]
        try:
            data = http.get_json(f"{MODRINTH}/projects", params={"ids": json.dumps(part)})
        except (HttpError, OSError, ValueError) as e:
            log.debug("couldn't check the modpack's mods are still on Modrinth: %s", e)
            return set()
        found |= {str(p.get("id")) for p in data if isinstance(p, dict)} if isinstance(data, list) else set(part)
    return set(pids) - found
