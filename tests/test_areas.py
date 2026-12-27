"""Backups that are checked, and putting back one area of the world from a backup."""

import errno
import gzip
import json
import os
import tarfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import areas, backup

from test_hub import login
from test_preview import chunk, write_world
from test_web import wait_for


def blocks(world, cx, cz):
    """The name of the ground block of a chunk (as test_preview's chunk() writes it)."""
    from craft_conductor.preview import region_chunks
    for x, z, root in region_chunks(world / "region" / f"r.{cx >> 5}.{cz >> 5}.mca"):
        if (x, z) == (cx, cz):
            return root["sections"][0]["block_states"]["palette"][1]["Name"]
    return None


def make_server(tmp_path, block="minecraft:grass_block"):
    sd = tmp_path / "server"
    world = sd / "world"
    world.mkdir(parents=True)
    write_world(world, {(cx, cz): chunk(cx, cz, block=block) for cx in range(-3, 3) for cz in range(-3, 3)})
    return sd


def test_backups_are_read_through(tmp_path):
    sd = make_server(tmp_path)
    b = backup.create(sd, tmp_path / "backups", "x", [])
    r = areas.check(b.parent, b.name)
    assert r["ok"] and r["regions"] == 4 and areas.load_checks(b.parent)[b.name]["ok"]
    cut = tmp_path / "backups" / "20000101-000000-cut.tar.gz"
    cut.write_bytes(b.read_bytes()[: b.stat().st_size // 2])  # a copy cut short
    assert not areas.verify(cut)["ok"]
    empty = tmp_path / "e"
    (empty / "x").mkdir(parents=True)
    assert areas.verify(backup.create(empty, tmp_path / "b2", "y", []))["detail"].startswith("no world")
    # a world whose level.dat is garbage
    (sd / "world" / "level.dat").write_bytes(gzip.compress(b"not nbt"))
    assert not areas.verify(backup.create(sd, tmp_path / "b3", "z", []))["ok"]


def test_one_area_is_put_back(tmp_path):
    sd = make_server(tmp_path)
    b = backup.create(sd, tmp_path / "backups", "before", [])
    # griefing: the whole world is now dirt, and a new chunk appeared inside the area
    import shutil
    shutil.rmtree(sd / "world")
    (sd / "world").mkdir()
    chunks = {(cx, cz): chunk(cx, cz, block="minecraft:dirt") for cx in range(-3, 3) for cz in range(-3, 3)}
    write_world(sd / "world", chunks)
    r = areas.restore_area(b, sd, "world", "overworld", -20, -20, 15, 15)  # chunks -2..0 each way
    assert r["chunks"] == 9
    assert blocks(sd / "world", -2, -2) == blocks(sd / "world", 0, 0) == "minecraft:grass_block"
    assert blocks(sd / "world", 1, 1) == blocks(sd / "world", -3, -3) == "minecraft:dirt"  # outside: as it is now
    # the nether folder doesn't exist in either: nothing to do
    with pytest.raises(areas.AreaError):
        areas.restore_area(b, sd, "world", "nether", 0, 0, 1, 1)
    with pytest.raises(areas.AreaError):
        areas.restore_area(b, sd, "world", "overworld", 0, 0, 10_000, 0)
    assert areas.dimension_dir("world", "end") == "world/DIM1"
    for bad in ("../x", "..", "a/b", "C:x"):
        with pytest.raises(areas.AreaError):
            areas.dimension_dir(bad, "overworld")
    (sd / "world_nether").mkdir()
    assert areas.dimension_dir("world", "nether", sd) == "world_nether/DIM-1"  # Paper


def test_region_files_round_trip():
    chunks = {5: (b"\x00\x00\x00\x03\x02ab", 7), 1023: (b"\x00\x00\x10\x01" + b"\x02" + b"x" * 4096, 9)}
    again = areas.read_region(areas.write_region(chunks))
    assert again[5] == chunks[5] and again[1023][0] == chunks[1023][0][:4 + 4097] and again[1023][1] == 9


def test_from_the_backups_page(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    world = d.m.server_dir / "world"
    world.mkdir(exist_ok=True)
    write_world(world, {(cx, cz): chunk(cx, cz) for cx in range(-2, 2) for cz in range(-2, 2)})
    status, r, _ = c.post("/api/servers/alpha/backups/create", {"label": "t"})
    assert status == 200
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["job"] is None, timeout=30)
    listed = c.get("/api/servers/alpha/backups")[1]["backups"][0]
    assert listed["check"]["ok"], listed  # checked right after it was made
    assert "checked" in c.get("/api/servers/alpha/status")[1]["last_job"]["message"]
    name = listed["name"]
    assert c.post("/api/servers/alpha/backups/check", {"name": "../../etc/passwd"})[0] == 404
    assert c.post("/api/servers/alpha/backups/check", {"name": name})[0] == 200
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["job"] is None, timeout=30)
    body = {"name": name, "dimension": "overworld", "x1": 0, "z1": 0, "x2": 5, "z2": 5}
    assert c.post("/api/servers/alpha/backups/area", {**body, "dimension": "moon"})[0] == 400
    assert c.post("/api/servers/alpha/backups/area", {**body, "x2": "a"})[0] == 400
    if d.state != "stopped":
        assert c.post("/api/servers/alpha/backups/area", body)[0] == 409
        c.post("/api/servers/alpha/server/stop", {})
        wait_for(lambda: d.state == "stopped", timeout=30)
    noted, forget = [], areas._forget
    monkeypatch.setattr(areas, "_forget", lambda note: (noted.append((note, json.loads(note.read_text()))), forget(note)))
    assert c.post("/api/servers/alpha/backups/area", body)[0] == 200
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["job"] is None, timeout=30)
    last = c.get("/api/servers/alpha/status")[1]["last_job"]
    assert last["ok"] and "put back 1 chunk" in last["message"], last
    kept = next(b for b in c.get("/api/servers/alpha/backups")[1]["backups"] if "before-putting-an-area-back" in b["name"])
    assert kept["snapshot"]  # (with its details, #702)
    (path, note), = noted  # (what the next start would finish it by: #744)
    assert path.parent == d.m.config.state_dir and not path.exists()
    assert (note["archive"], note["kept"], note["files"]) == (name, kept["name"], ["world/region/r.0.0.mca"])
    with tarfile.open(d.m.config.backups.dir / name) as tar:
        assert any(m.name.endswith("level.dat") for m in tar)


HERE = [(x, z) for x in range(-3, 3) for z in range(-3, 3)]
LAYOUTS = {"old": ("world", "world/DIM-1"), "Paper": ("world", "world_nether/DIM-1"),
           "26": ("world/dimensions/minecraft/overworld", "world/dimensions/minecraft/the_nether"),
           "renamed": ("castle", "castle/DIM-1")}


def make_layout(sd, layout, block):
    """A server with an Overworld and a Nether, where that layout has them: their folders."""
    import shutil
    for old in ("world", "world_nether", "castle"):
        shutil.rmtree(sd / old, ignore_errors=True)
    folders = [sd / x for x in LAYOUTS[layout]]
    for folder in folders:
        folder.mkdir(parents=True)
        write_world(folder, {c: chunk(*c, block=block) for c in HERE})
    (sd / "server.properties").write_text("level-name=castle\n" if layout == "renamed" else "")
    return folders


@pytest.mark.parametrize("now", LAYOUTS)
@pytest.mark.parametrize("then", LAYOUTS)
@pytest.mark.parametrize("dimension", [0, 1], ids=["overworld", "nether"])
def test_an_area_is_found_where_the_backup_keeps_it(tmp_path, monkeypatch, then, now, dimension):
    """The backup was looked in for the folder the server uses now: with nothing there, the land was removed (#699)."""
    sd = tmp_path / "server"
    make_layout(sd, then, "minecraft:grass_block")
    b = backup.create(sd, tmp_path / "backups", "x", [])
    if then == "renamed":  # (one from before backups said what they hold)
        monkeypatch.setattr(backup, "about", lambda archive: None)
    folder = make_layout(sd, now, "minecraft:dirt")[dimension]
    r = areas.restore_area(b, sd, "castle" if now == "renamed" else "world", ("overworld", "nether")[dimension], -20, -20, 15, 15)
    assert r["chunks"] == 9
    assert {blocks(folder, *c) for c in HERE if c[0] in (-2, -1, 0) and c[1] in (-2, -1, 0)} == {"minecraft:grass_block"}
    assert blocks(folder, 1, 1) == blocks(folder, -3, -3) == "minecraft:dirt"


@pytest.mark.parametrize("why", ["no world in it", "never been there", "Minecraft 26's, with an old Nether left"])
def test_a_backup_without_that_dimension_leaves_the_world_alone(tmp_path, why):
    import shutil
    sd = tmp_path / "server"
    folders = make_layout(sd, "old" if why == "no world in it" else "26", "minecraft:grass_block")
    if why != "no world in it":
        shutil.rmtree(folders[1])
    if why.startswith("Minecraft"):
        (sd / "world" / "DIM-1").mkdir()
        write_world(sd / "world" / "DIM-1", {(0, 0): chunk(0, 0)})
    b = backup.create(sd, tmp_path / "backups", "x", [], ["mods"] if why == "no world in it" else None)
    folder = make_layout(sd, "26", "minecraft:dirt")[1]
    before = {p: p.read_bytes() for p in folder.rglob("*.mca")}
    with pytest.raises(areas.AreaError, match="the world was left as it is"):
        areas.restore_area(b, sd, "world", "nether", 0, 0, 1, 1)
    assert before and {p: p.read_bytes() for p in folder.rglob("*.mca")} == before


def test_two_worlds_in_a_backup(tmp_path):
    """The one by the name of the server's world now, also when the server used another one then."""
    sd = tmp_path / "server"
    folder = make_layout(sd, "renamed", "minecraft:grass_block")[0]
    (sd / "world").mkdir()
    write_world(sd / "world", {c: chunk(*c, block="minecraft:sand") for c in HERE})
    (sd / "server.properties").write_text("level-name=world\n")
    b = backup.create(sd, tmp_path / "backups", "x", [])
    folder = make_layout(sd, "renamed", "minecraft:dirt")[0]
    areas.restore_area(b, sd, "castle", "overworld", 0, 0, 1, 1)
    assert blocks(folder, 0, 0) == "minecraft:grass_block"


# ------------------------------------------------- cut off between two files (#744)
class Off(BaseException):
    """The power goes."""


@pytest.fixture
def two_regions(tmp_path):
    """A world whose land is "now", and a backup of when it was "then": the area reaches over two region files."""
    server, state = tmp_path / "server", tmp_path / "state"
    names = [f"world/{kind}/r.{x}.0.mca" for kind in ("region", "entities") for x in (0, 1)]

    def make(text: bytes) -> None:
        for name in names:
            (server / name).parent.mkdir(parents=True, exist_ok=True)
            (server / name).write_bytes(areas.write_region({0: ((len(text) + 1).to_bytes(4, "big") + b"\x02" + text, 1)}))
    make(b"then")
    archive = backup.create(server, tmp_path / "backups", "x", [])
    make(b"now")

    def land() -> list[bytes]:
        return [areas.read_region((server / x).read_bytes())[0][0][5:] for x in names]

    def back():
        return areas.restore_area(archive, server, "world", "overworld", 0, 0, 520, 10, state_dir=state, kept="kept.tar.gz")

    def left() -> list[Path]:
        return [*server.rglob("*.tmp"), *state.glob("*")]
    return SimpleNamespace(server=server, state=state, names=names, archive=archive, land=land, back=back, left=left)


def stops(monkeypatch, at: int, error: BaseException, name: str = ".mca"):
    """Putting the ``at``th file in place doesn't happen."""
    real, seen = areas.private.replace, []

    def replace(a, b):
        if b.name.endswith(name):
            seen.append(b)
            if len(seen) == at:
                raise error
        real(a, b)
    monkeypatch.setattr(areas.private, "replace", replace)


@pytest.mark.parametrize("at", [1, 2, 3, 4])
def test_an_area_that_was_cut_off_is_finished(two_regions, monkeypatch, at):
    w = two_regions
    with monkeypatch.context() as mp:
        stops(mp, at, Off())
        with pytest.raises(Off):
            w.back()
    assert w.land() == [b"then"] * (at - 1) + [b"now"] * (5 - at)
    assert areas.recover(w.state, w.server) == f"putting back an area from {w.archive.name} was stopped halfway, and is finished now"
    assert w.land() == [b"then"] * 4 and not w.left() and areas.recover(w.state, w.server) is None


def test_an_area_isnt_finished_once_the_world_was_played_on(two_regions, monkeypatch):
    """An older version was opened in between, which doesn't know the note."""
    w = two_regions
    with monkeypatch.context() as mp:
        stops(mp, 2, Off())
        with pytest.raises(Off):
            w.back()
    played = w.server / w.names[3]
    os.utime(played, (time.time() + 60,) * 2)
    assert areas.recover(w.state, w.server) == (f"only a part of the area was put back from {w.archive.name}: put it back again, or roll "
                                                "back to the backup kept.tar.gz, made just before")
    assert w.land() == [b"then", b"now", b"now", b"now"] and not w.left()


def test_an_area_with_a_file_that_cant_be_put_in_place(two_regions, monkeypatch):
    w, held = two_regions, PermissionError(13, "in use")
    with monkeypatch.context() as mp:
        stops(mp, 1, held)
        with pytest.raises(areas.AreaError, match=r"^r\.0\.0\.mca is open in another program .*: close it and try again$"):
            w.back()
    assert w.land() == [b"now"] * 4 and not w.left()
    with monkeypatch.context() as mp:
        stops(mp, 3, held)
        with pytest.raises(areas.AreaError, match="^only a part of the area was put back from .*: put it back again, or roll back to"):
            w.back()
    assert not w.left() and w.back()["regions"] == 4 and w.land() == [b"then"] * 4


@pytest.mark.parametrize("name", ["r.1.0.mca.tmp", "area-in-progress.json.tmp"])
def test_an_area_with_a_full_disk(two_regions, monkeypatch, name):
    w, real = two_regions, areas._to_disk

    def full(path, data):
        real(path, data[:5])
        if path.name == name:
            raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(areas, "_to_disk", full)
    with pytest.raises(areas.AreaError, match="^the disk is full, so the world was left as it is$"):
        w.back()
    assert w.land() == [b"now"] * 4 and not w.left()


def test_an_area_that_was_cut_off_is_said(make_config, http, two_regions, monkeypatch):
    from test_manager import manager
    m, w = manager(make_config([]), http, ["1.21.1"]), two_regions
    monkeypatch.setattr(areas, "recover", lambda state, server: "finished" if (state, server) == (m.config.state_dir, m.server_dir) else None)
    assert m.recover() == "finished" and m.recovered["message"].endswith("in the middle of something: finished.")
