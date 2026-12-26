"""Backups, exports and rehearsal copies of a server that's running: files another program has locked, files that
come and go, and files that can't be read (#572)."""

import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import zipfile

import pytest

from craft_conductor import backup, livefiles, rehearsal, transfer

from test_backup_parts import a_server
from test_hub import login
from test_web import wait_for

windows_only = pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to read a file another program locked")
LOCK = ("import msvcrt, sys\nf = open(sys.argv[1], 'r+b')\nmsvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1 << 30)\n"
        "print('locked', flush=True)\nsys.stdin.read()\n")


class locked:
    """A file locked by another program, as LuckPerms locks its database while the server runs."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.p = subprocess.Popen([sys.executable, "-c", LOCK, str(self.path)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert self.p.stdout.readline().strip() == b"locked"
        with pytest.raises(PermissionError), open(self.path, "rb") as f:
            f.read()

    def __exit__(self, *exc):
        self.p.communicate()


def luckperms(sd, size=3 * (1 << 20) + 777):
    db = sd / "mods" / "luckperms" / "luckperms-h2-v2.mv.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    db.write_bytes(b"H:2," + os.urandom(size - 4))
    return db, db.read_bytes()


def held(archive, name):
    with tarfile.open(archive) as tar:
        return tar.extractfile(f"server/{name}").read()


def names(archive):
    with tarfile.open(archive) as tar:
        return tar.getnames()


@windows_only
def test_a_file_another_program_locked_is_in_the_backup(tmp_path):
    sd = a_server(tmp_path)
    db, data = luckperms(sd)
    left_out = []
    with locked(db):
        path = backup.create(sd, tmp_path / "b", "manual", [], left_out=left_out)
    assert held(path, "mods/luckperms/luckperms-h2-v2.mv.db") == data
    assert left_out == [] and backup.LEFT_OUT not in names(path)


@windows_only
def test_the_update_rehearsals_copy_has_a_locked_file(tmp_path):
    db, data = luckperms(tmp_path)
    with locked(db):
        rehearsal._copy_live(str(db), str(tmp_path / "copy.db"))
    assert (tmp_path / "copy.db").read_bytes() == data


def test_an_export_of_a_running_server(hub_env, tmp_path, monkeypatch):
    """A locked file goes in the export, and one that's gone since the folder was listed is passed over."""
    d = hub_env[0].get("alpha")
    db, data = luckperms(d.m.server_dir)
    walk = transfer._walk
    monkeypatch.setattr(transfer, "_walk", lambda folder, *a: [*walk(folder, *a), (folder / "mods" / "gone.tmp", "mods/gone.tmp")])
    dest = tmp_path / "out" / "x.craft-conductor.zip"
    if os.name == "nt":
        with locked(db):
            transfer.export(d.m, dest)
    else:
        transfer.export(d.m, dest)
    with zipfile.ZipFile(dest) as z:
        assert z.testzip() is None
        assert z.read("server/mods/luckperms/luckperms-h2-v2.mv.db") == data
        assert z.getinfo("server/mods/luckperms/luckperms-h2-v2.mv.db").compress_type == zipfile.ZIP_DEFLATED
        assert "server/mods/gone.tmp" not in z.namelist()


def test_files_that_come_and_go_dont_stop_a_backup(tmp_path):
    sd = a_server(tmp_path)
    tiles, stop = sd / "dynmap" / "tiles", threading.Event()
    tiles.mkdir(parents=True)

    def draw():
        n = 0
        while not stop.is_set():
            n += 1
            try:
                (tiles / f"{n % 200}.tmp").write_bytes(b"z" * (n % 5000))
                os.replace(tiles / f"{n % 200}.tmp", tiles / f"{n % 200}.png")
                (tiles / f"{n * 7 % 200}.png").unlink(missing_ok=True)
            except OSError:
                pass
    t = threading.Thread(target=draw, daemon=True)
    t.start()
    try:
        for i in range(8):
            path = backup.create(sd, tmp_path / "b", f"m{i}", [])
            assert held(path, "world/level.dat") == b"level v1"
            with tarfile.open(path) as tar:  # (whole: every file can be read to its end)
                for m in tar:
                    if m.isfile():
                        assert len(tar.extractfile(m).read()) == m.size
    finally:
        stop.set()
        t.join()


def cant_read(monkeypatch, *which):
    real = livefiles.LiveFile

    def opened(path):
        if str(path).replace("\\", "/").endswith(which):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path)
    monkeypatch.setattr(backup, "LiveFile", opened)


def test_a_file_that_cant_be_read_is_left_out_and_restoring_keeps_the_servers_own(tmp_path, monkeypatch):
    sd = a_server(tmp_path)
    db, _ = luckperms(sd, 100)
    cant_read(monkeypatch, ".mv.db")
    left_out = []
    path = backup.create(sd, tmp_path / "b", "manual", [], left_out=left_out)
    assert left_out == ["mods/luckperms/luckperms-h2-v2.mv.db"]
    assert "server/mods/luckperms/luckperms-h2-v2.mv.db" not in names(path) and "server/mods/a.jar" in names(path)

    db.write_bytes(b"the groups as they are now")
    (sd / "mods" / "a.jar").write_bytes(b"mod v2")
    backup.restore(path, sd)
    assert db.read_bytes() == b"the groups as they are now"  # (not lost with the folder the backup replaced)
    assert (sd / "mods" / "a.jar").read_bytes() == b"mod v1"


@pytest.mark.parametrize("name", ["world/region/r.0.0.mca", "creative/region/r.0.0.mca"])
def test_a_world_file_that_cant_be_read_fails_the_backup_and_is_named(tmp_path, monkeypatch, name):
    sd = a_server(tmp_path)
    (sd / name).parent.mkdir(parents=True, exist_ok=True)
    (sd / name).write_bytes(b"region")
    (sd / name.split("/")[0] / "level.dat").write_bytes(b"level v1")  # (another world, as Multiverse makes them)
    cant_read(monkeypatch, name)
    with pytest.raises(PermissionError, match="r.0.0.mca"):
        backup.create(sd, tmp_path / "b", "manual", [])
    assert not list((tmp_path / "b").iterdir())  # (nothing half-made is kept)


def test_what_a_backup_says_it_left_out_stays_inside_the_server(tmp_path):
    (tmp_path / "craft-conductor").mkdir()
    (tmp_path / backup.LEFT_OUT).write_text(json.dumps(
        ["mods/x.db", "../secret", "a/../../b", "/etc/passwd", "C:/Windows/x", "a\\b", "", 5, "a//b", "./a"]))
    assert backup._left_out(tmp_path) == ["mods/x.db"]
    (tmp_path / backup.LEFT_OUT).write_text('{"a": 1}')
    assert backup._left_out(tmp_path) == []


def test_hard_links_never_point_at_a_file_left_out(tmp_path):
    sd = a_server(tmp_path)
    (sd / "logs" / "a.txt").write_text("one file, two names")
    try:
        os.link(sd / "logs" / "a.txt", sd / "z.txt")
    except OSError:
        pytest.skip("this drive has no hard links")
    path = backup.create(sd, tmp_path / "b", "manual", [], holds={"world"})  # (without the logs)
    assert held(path, "z.txt") == b"one file, two names"


def test_the_backup_being_made_is_never_in_itself(tmp_path):
    sd = a_server(tmp_path)
    path = backup.create(sd, sd / "backups", "manual", [])
    assert not [n for n in names(path) if n.endswith(".part")]


def test_a_file_that_changes_size_while_its_read_keeps_the_size_it_had(tmp_path, monkeypatch):
    monkeypatch.setattr(livefiles, "CHUNK", 10)
    p = tmp_path / "f"
    p.write_bytes(b"0123456789" * 3)
    with livefiles.LiveFile(p) as f:
        with open(p, "ab") as more:
            more.write(b"more")
        assert f.read() == b"0123456789" * 3 and f.read() == b""
    p.write_bytes(b"0123456789" * 3)
    with livefiles.LiveFile(p) as f:
        os.truncate(p, 15)
        out = io.BytesIO()
        while piece := f.read(7):
            out.write(piece)
        assert out.getvalue() == b"012345678901234" + b"\0" * 15


def test_the_page_says_what_a_backup_left_out(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    luckperms(d.m.server_dir, 100)
    cant_read(monkeypatch, ".mv.db")
    assert c.post("/api/servers/alpha/backups/create", {"label": "x"})[0] == 200
    wait_for(lambda: d.last_job and d.last_job["name"] == "backup", timeout=30)
    assert d.last_job["ok"], d.last_job
    assert d.last_job["message"].splitlines()[1:] == ["left out (couldn't be read): mods/luckperms/luckperms-h2-v2.mv.db"]
