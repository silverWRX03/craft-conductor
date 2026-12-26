"""A folder in the server's folder that's a link to another disk: its backups, its exports and the copy an update is
tried on hold what it leads to (#700, #701)."""
import os
import shutil
import tarfile
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import backup, config as configmod, rehearsal, transfer

from folder_links import folder_link
from test_backup_parts import a_server
from test_rehearsal import installed


def linked_world(tmp_path, monkeypatch, sd):
    """The server's world on another disk, with a link to it in the server's folder."""
    far = tmp_path / "bigdisk" / "world"
    far.parent.mkdir()
    shutil.move(str(sd / "world"), str(far))
    (far / "region").mkdir(exist_ok=True)
    (far / "region" / "r.0.0.mca").write_bytes(b"my castle")
    folder_link(monkeypatch, sd / "world", far)
    assert os.path.islink(sd / "world")
    return far


def held(archive):
    with tarfile.open(archive) as tar:
        return {m.name.removeprefix("server/"): m for m in tar if m.name.startswith("server/")}


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_a_linked_world_is_in_the_backup_and_is_put_back(tmp_path, monkeypatch):
    sd = a_server(tmp_path)
    far = linked_world(tmp_path, monkeypatch, sd)
    archive = backup.create(sd, tmp_path / "backups", "manual", [])
    assert held(archive)["world/region/r.0.0.mca"].isfile() and held(archive)["world"].isdir()
    (far / "region" / "r.0.0.mca").write_bytes(b"blown up")
    backup.restore(archive, sd)
    assert (sd / "world" / "region" / "r.0.0.mca").read_bytes() == b"my castle"
    assert not os.path.islink(sd / "world")
    assert (far / "region" / "r.0.0.mca").read_bytes() == b"blown up"  # (what's on the other disk stays as it is)


def test_a_linked_world_is_in_an_export(tmp_path, monkeypatch, make_config, http, modrinth):
    cfg, m = installed(make_config, http, modrinth)
    linked_world(tmp_path, monkeypatch, cfg.server.dir)
    out = transfer.export(m, tmp_path / "out" / "x.craft-conductor.zip")
    transfer.import_into(out, tmp_path / "new")
    assert (tmp_path / "new" / "server" / "world" / "region" / "r.0.0.mca").read_bytes() == b"my castle"


def test_an_update_is_tried_on_a_copy_of_a_linked_world(tmp_path, monkeypatch, make_config, http, modrinth):
    cfg, m = installed(make_config, http, modrinth)
    far = linked_world(tmp_path, monkeypatch, cfg.server.dir)
    (far / "region" / "r.0.1.mca").write_bytes(b"x" * 1_000_000)
    assert rehearsal.folder_size(cfg.server.dir) > 1_000_000  # (what has to fit on the disk)
    r = rehearsal.Rehearsal(SimpleNamespace(m=m, proc=None), None)
    r._copy()
    copy = r.root / "server" / "world"
    assert not os.path.islink(copy) and (copy / "region" / "r.0.0.mca").read_bytes() == b"my castle"
    (copy / "level.dat").write_bytes(b"opened by the new Minecraft")
    assert (far / "level.dat").read_bytes() == b"x"


def circles(tmp_path, monkeypatch, sd):
    """Links that go round: to the folder it's in, to one above the server's, and two folders that lead to each other."""
    one, two = tmp_path / "bigdisk" / "one", tmp_path / "bigdisk" / "two"
    for folder in (one, two):
        folder.mkdir(parents=True)
        (folder / "file.txt").write_text(folder.name)
    folder_link(monkeypatch, sd / "config" / "again", sd / "config")
    folder_link(monkeypatch, sd / "mods" / "up", tmp_path)
    folder_link(monkeypatch, sd / "one", one)
    folder_link(monkeypatch, one / "to-two", two)
    folder_link(monkeypatch, two / "to-one", one)


def test_links_that_go_round_are_followed_once(tmp_path, monkeypatch):
    sd = a_server(tmp_path)
    circles(tmp_path, monkeypatch, sd)
    want = {"config/a.toml", "mods/a.jar", "one/file.txt", "one/to-two/file.txt"}
    archive = backup.create(sd, tmp_path / "backups", "manual", [])
    got = {n for n, m in held(archive).items() if m.isfile() and n.startswith(("config", "mods", "one"))}
    assert got == want
    assert {rel for _, rel in transfer._walk(sd) if rel.startswith(("config", "mods", "one"))} == want
    rehearsal._copy_server(sd, tmp_path / "copy")
    assert {rel for rel in files(tmp_path / "copy") if rel.startswith(("config", "mods", "one"))} == want
    backup.restore(archive, sd)
    assert (sd / "one" / "to-two" / "file.txt").read_text() == "two"


def test_a_link_to_where_the_backups_are_isnt_followed(tmp_path, monkeypatch):
    sd = a_server(tmp_path)
    archive = backup.create(sd, tmp_path / "disk" / "backups", "manual", [])
    folder_link(monkeypatch, sd / "old", tmp_path / "disk" / "backups")
    folder_link(monkeypatch, sd / "disk", tmp_path / "disk")
    (tmp_path / "disk" / "notes.txt").write_text("mine")
    second = backup.create(sd, archive.parent, "manual", [])
    assert "disk/notes.txt" in held(second) and not [n for n in held(second) if n.endswith(".tar.gz")]


def test_a_link_inside_the_servers_folder_stays_a_link(tmp_path, monkeypatch):
    sd = a_server(tmp_path)
    real = folder_link(monkeypatch, sd / "lobby", "world")
    archive = backup.create(sd, tmp_path / "backups", "manual", [])
    assert held(archive)["lobby"].issym() and not any(n.startswith("lobby/") for n in held(archive))
    rehearsal._copy_server(sd, tmp_path / "copy")
    (tmp_path / "copy" / "lobby" / "level.dat").write_bytes(b"the copy's")
    if real:  # (copytree doesn't take the stand-in for a link: it's a copy of the folder then)
        assert (tmp_path / "copy" / "world" / "level.dat").read_bytes() == b"the copy's"
    assert (sd / "world" / "level.dat").read_bytes() == b"level v1"
    assert "lobby/level.dat" in [rel for _, rel in transfer._walk(sd)]  # (a .zip has no links)


def test_a_link_that_leads_nowhere(tmp_path, monkeypatch, make_config, http, modrinth):
    """The other disk isn't there: a backup without the world is none, and an export without it says so too."""
    cfg, m = installed(make_config, http, modrinth)
    sd = cfg.server.dir
    folder_link(monkeypatch, sd / "pictures", tmp_path / "gone")
    left_out = []
    assert "pictures" not in held(backup.create(sd, tmp_path / "b", "manual", [], left_out=left_out))
    assert left_out == ["pictures"]
    transfer.export(m, tmp_path / "out" / "x.craft-conductor.zip")
    far = linked_world(tmp_path, monkeypatch, sd)
    far.parent.rename(tmp_path / "unplugged")
    with pytest.raises(FileNotFoundError, match="world"):
        backup.create(sd, tmp_path / "b", "manual", [])
    with pytest.raises(FileNotFoundError, match="world"):
        transfer.export(m, tmp_path / "out" / "y.craft-conductor.zip")
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["x.craft-conductor.zip"]


def test_restoring_a_backup_without_the_plugins_keeps_those_in_a_linked_folder(tmp_path, monkeypatch):
    sd, far = a_server(tmp_path), tmp_path / "bigdisk" / "plugins"
    (far / "Essentials").mkdir(parents=True)
    (far / "Essentials.jar").write_bytes(b"the plugin")
    (far / "Essentials" / "config.yml").write_text("then")
    folder_link(monkeypatch, sd / "plugins", far)
    archive = backup.create(sd, tmp_path / "backups", "manual", [], ["world", "configs"])
    assert "plugins/Essentials.jar" not in held(archive)
    (far / "Essentials" / "config.yml").write_text("now")
    backup.restore(archive, sd)
    assert (sd / "plugins" / "Essentials.jar").read_bytes() == b"the plugin"
    assert (sd / "plugins" / "Essentials" / "config.yml").read_text() == "then"
    assert files(far) == ["Essentials.jar", "Essentials/config.yml"] and (far / "Essentials" / "config.yml").read_text() == "now"


def test_a_plugins_folder_that_leads_to_the_folder_above(tmp_path, monkeypatch):
    sd = a_server(tmp_path)
    folder_link(monkeypatch, sd / "plugins", sd)
    archive = backup.create(sd, tmp_path / "backups", "manual", [], ["world"])
    backup.restore(archive, sd)
    assert (sd / "mods" / "a.jar").read_bytes() == b"mod v1" and not (sd / "plugins").exists()


@pytest.mark.skipif(os.name == "nt", reason="a link to a file: only an administrator can make one on Windows")
def test_a_linked_file_is_taken_along(tmp_path):
    sd = a_server(tmp_path)
    (tmp_path / "shared.jar").write_bytes(b"a mod several servers use")
    (sd / "mods" / "shared.jar").symlink_to(tmp_path / "shared.jar")
    (sd / "mods" / "a-too.jar").symlink_to("a.jar")
    (sd / "null").symlink_to("/dev/null")
    archive = backup.create(sd, tmp_path / "backups", "manual", [])
    got = held(archive)
    assert got["mods/shared.jar"].isfile() and got["mods/a-too.jar"].issym() and "null" not in got
    assert {"mods/shared.jar", "mods/a-too.jar"} <= {rel for _, rel in transfer._walk(sd)}
    rehearsal._copy_server(sd, tmp_path / "copy")
    assert not (tmp_path / "copy" / "mods" / "shared.jar").is_symlink()
    backup.restore(archive, sd)
    assert (sd / "mods" / "shared.jar").read_bytes() == b"a mod several servers use"
    assert (sd / "mods" / "a-too.jar").read_bytes() == b"mod v1"
