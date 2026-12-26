"""Backups you can trust, and undoing damage in one place.

* :func:`verify`: reads a whole backup (every file, so a damaged or cut-short archive shows),
  and checks it holds a world Minecraft can open (level.dat and region files). Results are
  kept next to the backups (``.checks.json``) so each backup is only read once.
* :func:`restore_area`: puts back the chunks in a rectangle from a backup, leaving the rest
  of the world as it is now: griefing or a bad explosion undone without losing everyone
  else's building since. Chunks are copied as they are in Minecraft's region files (the
  blocks, the entities and points of interest there); a chunk that didn't exist in the
  backup is removed, so Minecraft makes it again. The backup may keep its world in another folder
  than the server does now (Minecraft 26.x's, Paper's, another level-name): it's looked for there.
"""

from __future__ import annotations

import gzip
import json
import logging
import struct
import tarfile
import tempfile
import time
import zlib
from pathlib import Path, PurePosixPath

from . import backup, private
from .properties import read_properties

log = logging.getLogger(__name__)

CHECKS = ".checks.json"
DIMENSIONS = {"overworld": "", "nether": "DIM-1", "end": "DIM1"}
PAPER_DIMENSION_FOLDERS = {"nether": "_nether", "end": "_the_end"}  # Paper keeps them in world_nether/DIM-1, ...
NEW_DIMENSION_FOLDER = "dimensions/minecraft"  # Minecraft 26.x: world/dimensions/minecraft/overworld/region, ...
NEW_DIMENSIONS = {"overworld": "overworld", "nether": "the_nether", "end": "the_end"}
KINDS = ("region", "entities", "poi")
MAX_BLOCKS = 4096  # the widest area that can be put back at once (in blocks, each way)


class AreaError(ValueError):
    pass


# ------------------------------------------------------------------ checking
def verify(archive: Path, level: str = "world") -> dict:
    """{ok, files, regions, detail} for one backup. Reads all of it (a fast check can't tell
    that the end of a file was cut off)."""
    files = regions = 0
    level_dat = None
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                files += 1
                parts = PurePosixPath(member.name).parts
                is_level = parts[1:] == (level, "level.dat")
                f = tar.extractfile(member)
                data = b""
                while chunk := f.read(1 << 20):  # (reading it all is what checks it)
                    if is_level:
                        data += chunk
                if is_level:
                    level_dat = data
                if len(parts) >= 3 and parts[-2] == "region" and parts[-1].endswith(".mca"):
                    regions += 1
    except (tarfile.TarError, OSError, EOFError, zlib.error) as e:
        return {"ok": False, "files": files, "regions": regions, "detail": f"the backup is damaged: {e}"}
    if level_dat is None:
        return {"ok": True, "files": files, "regions": regions, "detail": "no world in it (the server hadn't made one yet)"}
    try:
        from . import nbt
        nbt.loads(gzip.decompress(level_dat))
    except Exception:
        return {"ok": False, "files": files, "regions": regions, "detail": "the world's level.dat can't be read"}
    return {"ok": True, "files": files, "regions": regions, "detail": f"{files} files, a world with {regions} region file(s)"}


def load_checks(backups_dir: Path) -> dict:
    try:
        data = json.loads(private.read_text(backups_dir / CHECKS))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def check(backups_dir: Path, name: str, level: str = "world") -> dict:
    """Verify one backup and remember the result (forgetting backups that are gone)."""
    result = {**verify(backups_dir / name, level), "checked": time.time()}
    checks = load_checks(backups_dir)
    checks[name] = result
    checks = {k: v for k, v in checks.items() if (backups_dir / k).is_file()}
    tmp = backups_dir / (CHECKS + ".tmp")
    tmp.write_text(json.dumps(checks, indent=1))
    private.replace(tmp, backups_dir / CHECKS)
    return result


# ------------------------------------------------------------ region files
def read_region(data: bytes) -> dict[int, tuple[bytes, int]]:
    """chunk index (0-1023) -> (its stored bytes: length, compression and data; its timestamp)."""
    out: dict[int, tuple[bytes, int]] = {}
    if len(data) < 8192:
        return out
    for i in range(1024):
        entry = struct.unpack(">I", data[i * 4:i * 4 + 4])[0]
        offset, sectors = entry >> 8, entry & 0xFF
        if not offset or not sectors or offset < 2:
            continue
        start = offset * 4096
        if start + 5 > len(data):
            continue
        length = struct.unpack(">I", data[start:start + 4])[0]
        if length < 1 or start + 4 + length > len(data):
            continue
        stamp = struct.unpack(">I", data[4096 + i * 4:4096 + i * 4 + 4])[0]
        out[i] = (data[start:start + 4 + length], stamp)
    return out


def write_region(chunks: dict[int, tuple[bytes, int]]) -> bytes:
    locations, stamps, body = bytearray(4096), bytearray(4096), bytearray()
    for i in sorted(chunks):
        blob, stamp = chunks[i]
        blob += b"\x00" * (-len(blob) % 4096)
        sectors = len(blob) // 4096
        if sectors > 255:  # (Minecraft keeps such chunks in a separate file; leave them out)
            continue
        offset = 2 + len(body) // 4096
        locations[i * 4:i * 4 + 4] = struct.pack(">I", (offset << 8) | sectors)
        stamps[i * 4:i * 4 + 4] = struct.pack(">I", stamp)
        body += blob
    return bytes(locations) + bytes(stamps) + bytes(body)


def dimension_folder(world: Path, dimension: str = "overworld") -> Path:
    """The folder with a dimension's region, entities and poi folders. Minecraft 26.x keeps
    each dimension in ``dimensions/minecraft/<name>``; older worlds keep the Overworld in the
    world folder itself and the others in DIM-1 and DIM1 (Paper: in world_nether, world_the_end)."""
    new = world / NEW_DIMENSION_FOLDER / NEW_DIMENSIONS[dimension]
    if new.is_dir() or (world / NEW_DIMENSION_FOLDER).is_dir():
        return new
    sub = DIMENSIONS[dimension]
    if not sub:
        return world
    paper = world.parent / (world.name + PAPER_DIMENSION_FOLDERS[dimension]) / sub
    return paper if paper.is_dir() else world / sub


def dimension_dir(level: str, dimension: str, server_dir: Path | None = None) -> str:
    """The dimension's folder, relative to the server folder."""
    if dimension not in DIMENSIONS:
        raise AreaError("pick the Overworld, the Nether or the End")
    if not level or level in (".", "..") or any(c in level for c in '/\\:') or level.startswith("."):
        raise AreaError("the world's folder name (level-name) isn't a plain folder name")
    if server_dir is not None and (server_dir / level / NEW_DIMENSION_FOLDER).is_dir():
        return f"{level}/{NEW_DIMENSION_FOLDER}/{NEW_DIMENSIONS[dimension]}"
    sub = DIMENSIONS[dimension]
    if sub and server_dir is not None and (server_dir / (level + PAPER_DIMENSION_FOLDERS[dimension])).is_dir():
        return f"{level}{PAPER_DIMENSION_FOLDERS[dimension]}/{sub}"
    return f"{level}/{sub}" if sub else level


def _its_level(archive: Path) -> str:
    """The name of the world's folder in a backup."""
    about = backup.about(archive)
    if about is not None:
        return str(about.get("level") or "world")
    with tarfile.open(archive, "r:gz") as tar:  # (made before backups said it)
        for member in tar:
            if member.name == "server/server.properties" and member.isfile():
                with tempfile.TemporaryDirectory() as folder:
                    props = Path(folder) / "server.properties"
                    props.write_bytes(tar.extractfile(member).read())
                    return read_properties(props).get("level-name") or "world"
    return "world"


def restore_area(archive: Path, server_dir: Path, level: str, dimension: str,
                 x1: int, z1: int, x2: int, z2: int) -> dict:
    """Put back the chunks covering blocks (x1, z1)-(x2, z2) from the backup. The server must
    be stopped. Returns {chunks, regions}. A backup that doesn't hold that dimension is refused:
    nothing there says that the land wasn't there then."""
    if max(abs(x2 - x1), abs(z2 - z1)) >= MAX_BLOCKS:
        raise AreaError(f"that's a big area: put back at most {MAX_BLOCKS} × {MAX_BLOCKS} blocks at a time")
    cx1, cx2 = sorted((x1 >> 4, x2 >> 4))
    cz1, cz2 = sorted((z1 >> 4, z2 >> 4))
    folder = dimension_dir(level, dimension, server_dir)
    wanted: dict[str, set[int]] = {}  # region file name -> chunk indexes in it
    for cx in range(cx1, cx2 + 1):
        for cz in range(cz1, cz2 + 1):
            wanted.setdefault(f"r.{cx >> 5}.{cz >> 5}.mca", set()).add((cx & 31) + (cz & 31) * 32)
    # Where the backup can have it: by the world's name now, then by its own name then.
    levels = list(dict.fromkeys([level, _its_level(archive)]))
    new = {x: f"{x}/{NEW_DIMENSION_FOLDER}/{NEW_DIMENSIONS[dimension]}" for x in levels}
    sub = DIMENSIONS[dimension]
    older = {x: [f"{x}{PAPER_DIMENSION_FOLDERS[dimension]}/{sub}", f"{x}/{sub}"] if sub else [x] for x in levels}
    kinds = {f"{f}/{k}" for x in levels for f in (new[x], *older[x]) for k in KINDS}
    members: dict[str, bytes] = {}
    upgraded: set[str] = set()  # the worlds that Minecraft 26.x keeps there: what's in the older folders isn't used
    holds: set[str] = set()     # the folders with land in them
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            parts = PurePosixPath(member.name).parts
            if member.isfile() and len(parts) >= 3 and parts[0] == "server":
                rel = "/".join(parts[1:])
                kind_dir, name = "/".join(parts[1:-1]), parts[-1]
                upgraded.update(x for x in levels if rel.startswith(f"{x}/{NEW_DIMENSION_FOLDER}/"))
                if kind_dir in kinds:
                    if parts[-2] == "region" and name.endswith(".mca") and member.size:
                        holds.add(kind_dir.rpartition("/")[0])
                    if name in wanted:
                        members[rel] = tar.extractfile(member).read()
    source = next((f for x in levels for f in ([new[x]] if x in upgraded else older[x]) if f in holds), None)
    if source is None:
        raise AreaError("the backup doesn't hold that dimension, so the world was left as it is")
    chunks = 0
    touched = 0
    for kind in KINDS:
        for name, indexes in wanted.items():
            live_path = server_dir / folder / kind / name
            old = members.get(f"{source}/{kind}/{name}", b"")
            if not old and not live_path.exists():
                continue
            live = read_region(live_path.read_bytes()) if live_path.exists() else {}
            then = read_region(old)
            for i in indexes:
                if i in then:
                    live[i] = then[i]
                else:
                    live.pop(i, None)
                if kind == "region":
                    chunks += 1
            live_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = live_path.with_name(live_path.name + ".tmp")
            tmp.write_bytes(write_region(live))
            private.replace(tmp, live_path)
            touched += 1
    if not touched:
        raise AreaError("there's nothing of that area in the backup or the world")
    log.info("put back %d chunk(s) of %s from %s", chunks, folder, archive.name)
    return {"chunks": chunks, "regions": touched}

