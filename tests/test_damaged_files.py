"""Files damaged on the disk or on the way (#672). Python has an error of its own for each way of packing (zlib.error,
LZMAError, an OSError without a number, NotImplementedError ...). A mod's file is passed over; a pack, a world or an
export is said to be damaged; and what's the computer's own fault, or a whole zip that Python can't read, is still said
as that."""
import errno
import hashlib
import io
import json
import random
import zipfile

import pytest

from craft_conductor import config as configmod, curseforgepack, doctor, join, lagfinder, launchers, modcheck, modpack, packupdate, \
    safearchive, setup as setupmod, transfer, world
from craft_conductor.config import ModSpec

from test_browse import make_pack
from test_curseforgepack import SERVER_URL, serve_pack
from test_friends import pack
from test_manager import manager, update
from test_modcheck import fabric
from test_pack_files import cf_pack, info_for, joiner
from test_pack_update import build, daemon_of, publish
from test_world import level_dat, zip_bytes

PACKED = {"deflated": zipfile.ZIP_DEFLATED, "bzip2": zipfile.ZIP_BZIP2, "lzma": zipfile.ZIP_LZMA}
HOWS = [*PACKED, "wrong checksum", "unknown packing", "points outside", "needs a newer unzipper"]
DEFLATE64 = "packed as Windows does with very big files"   # (that one isn't damaged: Python can't read it)
each_how = pytest.mark.parametrize("how", HOWS)
each_unread = pytest.mark.parametrize("how", [*HOWS, DEFLATE64])
UNREAD = "That compression method is not supported"   # (Python's own words)


def damaged(data: bytes, name: str, how: str) -> bytes:
    """The same zip, with ``name`` in it damaged. (Python opens all of these but the last.)"""
    packed = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(packed, "w") as new:
        for info in old.infolist():
            new.writestr(info.filename, old.read(info), PACKED.get(how, zipfile.ZIP_STORED))
    data = bytearray(packed.getvalue())
    info = zipfile.ZipFile(packed).getinfo(name)
    first = info.header_offset + 30 + len(name.encode()) + (9 if how == "lzma" else 0)  # (after what says how it's packed)
    listed = data.index(name.encode(), data.index(b"PK\1\2")) - 46  # (what the list at its end says of the file)
    if how in PACKED:
        end = info.header_offset + 30 + len(name.encode()) + info.compress_size
        data[first:end] = b"\xff" * (end - first)
    elif how == "wrong checksum":
        data[first] ^= 1
    elif how == "unknown packing":
        data[listed + 10] = 200
    elif how == DEFLATE64:
        data[listed + 10] = data[info.header_offset + 8] = 9  # (in the file's own header too: Python 3.15 compares the two)
    elif how == "points outside":
        end = data.rindex(b"PK\5\6") + 16
        data[end:end + 4] = (int.from_bytes(data[end:end + 4], "little") + 100000).to_bytes(4, "little")
    elif how == "needs a newer unzipper":
        data[listed + 6] = 200
    return bytes(data)


def tree(folder) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


# ------------------------------------------------------------------ a mod's file: passed over
@each_unread
def test_a_damaged_mod_is_passed_over(make_config, http, modrinth, how):
    """Check my setup answers, and another mod can be added; and nobody says that the damaged one isn't there."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "library.jar").write_bytes(damaged(fabric("library", "1.0"), "fabric.mod.json", how))
    (m.mods_dir / "needy.jar").write_bytes(fabric("needy", "1.0", {"library": "*"}))
    assert next(c for c in doctor.run(m, "stopped", total_gb=32) if c.id == "mods").status == doctor.OK
    modrinth.project("BBB", "newmod", "New Mod")
    modrinth.version("BBB", "1.0", ["1.21.1"])
    configmod.append_mod(m.config.path, ModSpec("modrinth", "newmod"))
    m.reload_config()
    assert update(m).ok and {x.name for x in m.lock.mods} == {"Good Mod", "New Mod"}


@each_unread
def test_a_mod_with_a_damaged_library_inside_is_still_known(how):
    inside = "META-INF/jars/library.jar"
    data = io.BytesIO(fabric("needy", "1.0", jars=[{"file": inside}]))
    with zipfile.ZipFile(data, "a") as z:
        z.writestr(inside, fabric("library", "1.0"))
    if how not in ("points outside", "needs a newer unzipper"):  # (then all of it is damaged)
        assert [x.id for x in modcheck.read_bytes(damaged(data.getvalue(), inside, how), "fabric", "needy.jar")] == ["needy"]


# ------------------------------------------------------------------ a modpack
@each_how
@pytest.mark.parametrize("read, data, name", [
    (modpack.read_index, make_pack([]), "modrinth.index.json"), (curseforgepack.read_manifest, cf_pack(), "manifest.json")],
    ids=["modrinth", "curseforge"])
def test_a_damaged_pack_is_said_to_be_damaged(tmp_path, read, data, name, how):
    file = tmp_path / "pack.zip"
    file.write_bytes(damaged(data, name, how))
    with pytest.raises(modpack.ModpackError, match="damaged"):
        read(file)
    file.unlink()  # (it isn't left open, or Windows wouldn't let go of it)


@pytest.mark.parametrize("read, data", [
    (modpack.read_index, make_pack([], {"overrides/a.txt": "a" * 500})), (curseforgepack.read_manifest, cf_pack()),
    (transfer.read_manifest, None), (world.inspect_zip, None)], ids=["modrinth", "curseforge", "export", "world"])
def test_whatever_is_damaged_it_is_said_in_words(tmp_path, read, data):
    """Written over at random places (the same ones every time): read, or refused in Craft Conductor's own words."""
    if data is None:
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("craft-conductor-export.json", '{"format": 1}')
            z.writestr("craft-conductor.toml", "")
            z.writestr("level.dat", level_dat())
        data = b.getvalue()
    file, at_random, refused = tmp_path / "x.zip", random.Random(672), 0
    for way in (zipfile.ZIP_STORED, *PACKED.values()):
        packed = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(packed, "w") as new:
            for info in old.infolist():
                new.writestr(info.filename, old.read(info), way)
        for _ in range(60):
            bad = bytearray(packed.getvalue())
            for _ in range(at_random.choice((1, 2, 8))):
                bad[at_random.randrange(len(bad))] = at_random.randrange(256)
            file.write_bytes(bad)
            try:
                found = read(file)
                if isinstance(found, tuple):
                    found[1].close()
            except (modpack.ModpackError, transfer.TransferError, world.WorldError):
                refused += 1
            except RuntimeError as e:  # (one of them marks it as locked with a password)
                assert "encrypted" in str(e)
    assert refused > 50


@each_how
def test_setup_with_a_pack_damaged_further_in(tmp_path, http, how):
    """Said to be damaged. What was set up before it stays as it was left on 0.31.4, and the same pack undamaged goes in
    after it."""
    root = tmp_path / "srv"
    setupmod.configure(root, setupmod.SetupSpec.from_dict({"loader": "vanilla", "accept_eula": True}))
    good = make_pack([], {"overrides/config/a.txt": "one", "overrides/config/b.txt": "two " * 50, "overrides/config/c.txt": "three"})
    file = tmp_path / "p.mrpack"
    file.write_bytes(damaged(good, "overrides/config/b.txt", how))
    with pytest.raises(modpack.ModpackError, match="damaged"):
        modpack.apply_file(root, file, http)
    server = configmod.load(root).server.dir
    if how not in ("points outside", "needs a newer unzipper"):  # (nothing of these can be read)
        assert (server / "config" / "a.txt").read_text() == "one" and not (server / "config" / "c.txt").exists()
    assert configmod.load(root).modpack is None and packupdate.load_state(root)["files"] == {}
    file.write_bytes(good)
    modpack.apply_file(root, file, http)
    assert [(server / "config" / f"{x}.txt").read_text() for x in "abc"] == ["one", "two " * 50, "three"]


@each_how
def test_a_pack_update_that_is_damaged_changes_nothing(make_config, http, modrinth, how):
    """The server is as it was: files, settings, mods, and the pack's version."""
    old, new = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [old], {"overrides/config/a.txt": "one", "overrides/config/b.txt": "b"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [new],
            {"overrides/config/a.txt": "two", "overrides/config/b.txt": "b " * 200, "overrides/config/new.txt": "new"})
    url = http.json["https://api.modrinth.com/v2/version/PACKV002"]["files"][0]["url"]
    http.files[url] = damaged(http.files[url], "overrides/config/b.txt", how)
    http.json["https://api.modrinth.com/v2/version/PACKV002"]["files"][0]["hashes"]["sha1"] = hashlib.sha1(http.files[url]).hexdigest()
    before, settings = tree(m.server_dir), configmod.read_text(m.config.path)
    d = daemon_of(m)
    with pytest.raises(modpack.ModpackError, match="damaged"):
        packupdate.run(d, "PACKV002")
    assert tree(m.server_dir) == before and configmod.read_text(m.config.path) == settings
    assert m.config.modpack.version == "PACKV001" and {x.version_id for x in m.lock.mods} == {"GOODV001"}
    assert packupdate.load_state(m.config.root)["mods"] == {"modrinth:GOODMODA": "GOODV001"}


@each_how
def test_a_friends_pack_files_that_are_damaged(tmp_path, http, how):
    p = join.validate_pack(pack(pack_files=info_for(http, damaged(cf_pack(), "Over/config/pack.toml", how))))
    with pytest.raises(join.JoinError, match="damaged"):
        joiner(http, tmp_path).sync_mods(p, tmp_path / "game")
    with pytest.raises(join.JoinError, match="damaged"):
        launchers.build_mrpack(joiner(http, tmp_path), p, tmp_path)


def test_a_server_pack_whose_list_cant_be_read_from_the_server_is_downloaded(http, monkeypatch):
    serve_pack(http)
    odd = damaged(http.files[SERVER_URL], "Big Pack Server/start.sh", "needs a newer unzipper")
    monkeypatch.setattr(curseforgepack.remotezip, "names", lambda *a: zipfile.ZipFile(io.BytesIO(odd)).namelist())
    curseforgepack._previews.clear()
    assert curseforgepack.preview(http, "key", "curseforge:9001")["server_pack"]


# ------------------------------------------------------------------ a world, an export, a profile
@each_how
@pytest.mark.parametrize("name", ["w/level.dat", "w/region/r.0.0.mca"])
def test_a_damaged_world_is_said_to_be_damaged(tmp_path, name, how):
    file, dest = tmp_path / "w.zip", tmp_path / "server" / "world"
    whole = zip_bytes({"w/level.dat": level_dat(), "w/data/a.dat": b"a", "w/region/r.0.0.mca": b"r" * 500})
    file.write_bytes(damaged(whole, name, how))
    with pytest.raises(world.WorldError, match="^that file isn't a .zip, or it's damaged$"):
        world.install(file, dest)
    assert not any(p.is_file() for p in (tmp_path / "server").rglob("*"))
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "level.dat").write_bytes(b"old")
    with pytest.raises(world.WorldError, match="damaged"):
        world.replace(file, dest)
    assert tree(tmp_path / "server") == {"world/level.dat": b"old"}


def test_a_damaged_level_dat_is_a_world_without_details():
    data = bytearray(level_dat())
    data[10:20] = b"\xff" * 10
    assert world.level_info(bytes(data)) == {}


EXPORT = {"craft-conductor-export.json": json.dumps({"format": 1, "name": "X"}), "craft-conductor.toml": '[server]\nloader = "vanilla"\n',
          "server/a.txt": "a", "server/world/level.dat": "level " * 100}


@each_how
@pytest.mark.parametrize("name", ["craft-conductor-export.json", "server/world/level.dat"])
def test_a_damaged_export_is_said_to_be_damaged_and_leaves_nothing(tmp_path, name, how):
    file = tmp_path / "x.zip"
    file.write_bytes(damaged(zip_bytes(EXPORT), name, how))
    with pytest.raises(transfer.TransferError, match="that file isn't a .zip, or it's damaged$"):
        transfer.import_into(file, tmp_path / "srv")
    assert not (tmp_path / "srv").exists()


@each_how
def test_an_exports_damaged_locked_part(tmp_path, how):
    file = tmp_path / "x.zip"
    details = json.dumps({"format": 1, "name": "X", "locked": [next(iter(transfer.parts.SENSITIVE))]})
    file.write_bytes(damaged(zip_bytes({**EXPORT, "craft-conductor-export.json": details, transfer.LOCKED_ZIP: b"locked " * 50}),
                             transfer.LOCKED_ZIP, how))
    with pytest.raises(transfer.TransferError, match="damaged"):
        transfer.import_into(file, tmp_path / "srv", password="test-password")
    assert not (tmp_path / "srv").exists()


@each_unread
def test_a_damaged_profile_is_passed_over(tmp_path, how):
    (tmp_path / "debug").mkdir()
    line = "[00] tick(20/1) - 100.00%/100.00%\n"
    (tmp_path / "debug" / "new.zip").write_bytes(damaged(zip_bytes({"server/profiling.txt": line * 20}), "server/profiling.txt", how))
    (tmp_path / "debug" / "older.txt").write_text(line)
    assert lagfinder.read_profile(tmp_path, 0) == line


# ------------------------------------------------------------------ what isn't the file's fault
@pytest.mark.parametrize("read, data, name", [
    (modpack.read_index, make_pack([]), "modrinth.index.json"), (curseforgepack.read_manifest, cf_pack(), "manifest.json"),
    (transfer.read_manifest, zip_bytes(EXPORT), "craft-conductor-export.json"), (world.inspect_zip, zip_bytes({"level.dat": level_dat()}), "level.dat")],
    ids=["modrinth", "curseforge", "export", "world"])
def test_a_zip_python_cant_read_is_not_called_damaged(tmp_path, read, data, name):
    """Someone could throw a good world away because of that."""
    file = tmp_path / "x.zip"
    file.write_bytes(damaged(data, name, DEFLATE64))
    with pytest.raises(NotImplementedError, match=UNREAD):
        read(file)
    file.unlink()


def test_nor_when_its_a_file_further_in(tmp_path, http):
    """A big one, such as a map mod's file in a world."""
    root, big = tmp_path / "srv", "w/data/map.sqlite"
    (tmp_path / "w.zip").write_bytes(damaged(zip_bytes({"w/level.dat": level_dat(), big: b"m" * 500}), big, DEFLATE64))
    (tmp_path / "x.zip").write_bytes(damaged(zip_bytes(EXPORT), "server/world/level.dat", DEFLATE64))
    (tmp_path / "p.mrpack").write_bytes(damaged(make_pack([], {"overrides/config/a.txt": "one"}), "overrides/config/a.txt", DEFLATE64))
    assert world.inspect_zip(tmp_path / "w.zip")["size"]
    with pytest.raises(NotImplementedError, match=UNREAD):
        world.install(tmp_path / "w.zip", tmp_path / "server" / "world")
    assert not any(p.is_file() for p in (tmp_path / "server").rglob("*"))
    with pytest.raises(transfer.TransferError, match=f"couldn't import it: {UNREAD}"):
        transfer.import_into(tmp_path / "x.zip", tmp_path / "imported")
    assert not (tmp_path / "imported").exists()
    setupmod.configure(root, setupmod.SetupSpec.from_dict({"loader": "vanilla", "accept_eula": True}))
    with pytest.raises(NotImplementedError, match=UNREAD):
        modpack.apply_file(root, tmp_path / "p.mrpack", http)


def test_an_exports_locked_part_that_python_cant_read(tmp_path):
    details = json.dumps({"format": 1, "name": "X", "locked": [next(iter(transfer.parts.SENSITIVE))]})
    (tmp_path / "x.zip").write_bytes(damaged(zip_bytes({**EXPORT, "craft-conductor-export.json": details, transfer.LOCKED_ZIP: b"locked " * 50}),
                                             transfer.LOCKED_ZIP, DEFLATE64))
    with pytest.raises(NotImplementedError, match=UNREAD):
        transfer.import_into(tmp_path / "x.zip", tmp_path / "srv", password="test-password")


@pytest.mark.parametrize("missing", ["bz2", "lzma"])
def test_a_python_without_a_way_of_packing_says_so(tmp_path, monkeypatch, missing):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", PACKED["bzip2" if missing == "bz2" else "lzma"]) as z:
        z.writestr("modrinth.index.json", "{}")
    (tmp_path / "x.zip").write_bytes(data.getvalue())
    monkeypatch.setattr(zipfile, missing, None)
    with pytest.raises(RuntimeError, match=f"missing.* {missing} module"):
        modpack.read_index(tmp_path / "x.zip")


def test_a_strongly_encrypted_zip_is_not_called_damaged(tmp_path):
    data = bytearray(zip_bytes(EXPORT))
    data[data.index(b"PK\1\2") + 8] |= 0x41
    (tmp_path / "x.zip").write_bytes(data)
    with pytest.raises(NotImplementedError, match="strong encryption"):
        transfer.read_manifest(tmp_path / "x.zip")


@pytest.mark.parametrize("number, whole", [(9, True), (93, True), (95, True), (98, True),
                                           (7, False), (8, False), (11, False), (99, False), (200, False)])
def test_which_ways_of_packing_exist(number, whole):
    """8 is one that Python can read: the error is about something else in the zip, then. 99 is for a zip with a password,
    and one that's whole says so before this."""
    member, e = zipfile.ZipInfo("a"), NotImplementedError(UNREAD)
    member.compress_type = number
    if whole:
        with pytest.raises(NotImplementedError):
            safearchive.damage(e, member)
    else:
        assert safearchive.damage(e, member) is e


@pytest.mark.parametrize("read", [modpack.read_index, curseforgepack.read_manifest, transfer.read_manifest, world.inspect_zip],
                         ids=lambda f: f.__module__.rsplit(".", 1)[1])
def test_a_file_that_may_not_be_read_is_not_called_damaged(tmp_path, monkeypatch, read):
    file = tmp_path / "x.zip"
    file.write_bytes(zip_bytes(EXPORT))
    def refused(*a, **kw):
        raise PermissionError(errno.EACCES, "Permission denied")
    monkeypatch.setattr(zipfile, "ZipFile", refused)
    with pytest.raises(PermissionError):
        read(file)


class Full(io.BytesIO):
    def write(self, data):
        raise OSError(errno.ENOSPC, "No space left on device")


def test_a_full_disk_is_not_a_damaged_file(tmp_path, http, monkeypatch):
    """Files are copied out of the zip onto a disk that's full."""
    root = tmp_path / "srv"
    setupmod.configure(root, setupmod.SetupSpec.from_dict({"loader": "vanilla", "accept_eula": True}))
    (tmp_path / "p.mrpack").write_bytes(make_pack([], {"overrides/config/a.txt": "one"}))
    (tmp_path / "w.zip").write_bytes(zip_bytes({"level.dat": level_dat()}))
    (tmp_path / "x.zip").write_bytes(zip_bytes(EXPORT))
    monkeypatch.setattr(safearchive, "open_new", lambda *a: Full())
    with pytest.raises(OSError, match="No space left"):
        modpack.apply_file(root, tmp_path / "p.mrpack", http)
    with pytest.raises(OSError, match="No space left"):
        world.install(tmp_path / "w.zip", tmp_path / "world")
    with pytest.raises(transfer.TransferError, match="No space left"):
        transfer.import_into(tmp_path / "x.zip", tmp_path / "imported")
    assert not (tmp_path / "imported").exists()


def test_a_zip_with_a_password_says_so(tmp_path):
    """Its owner can take the password off: it isn't damaged. (An import leaves nothing half-made for it either.)"""
    data = bytearray(zip_bytes(EXPORT))
    listed = data.index(b"server/world/level.dat", data.index(b"PK\1\2")) - 46
    data[listed + 8] |= 1
    (tmp_path / "x.zip").write_bytes(data)
    with pytest.raises(transfer.TransferError, match="couldn't import it: .*encrypted"):
        transfer.import_into(tmp_path / "x.zip", tmp_path / "srv")
    assert not (tmp_path / "srv").exists()
    with pytest.raises(RuntimeError, match="encrypted"):
        world.inspect_zip(tmp_path / "x.zip")
