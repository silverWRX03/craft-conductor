"""After a restore Craft Conductor knows what's installed, or the next update check puts it right (#702)."""

import io
import json
import shutil
import tomllib
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import backup, cli, config as configmod, lock as lockmod, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon

from test_manager import manager, update
from test_world import level_dat

BOTH = ["1.21.1", "1.21.4"]


def mod(version: str, mod_id: str = "goodmod") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": mod_id, "version": version}))
    return out.getvalue()


@pytest.fixture
def server(make_config, http, modrinth, monkeypatch):
    """A server on 1.21.1 with a mod that has a build for 1.21.4 too, both with their own description."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"], content=mod("1.0"))
    modrinth.version("AAA", "2.0", ["1.21.4"], content=mod("2.0"))
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    (m.server_dir / "world").mkdir()
    (m.server_dir / "world" / "level.dat").write_bytes(level_dat(version="1.21.1"))
    monkeypatch.setattr(cli, "running_pid", lambda m: None)
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)
    monkeypatch.setattr(cli, "_manager", lambda args: m)
    return m


def newer(m, world=True) -> None:
    """The server is updated to 1.21.4, which saves the world."""
    m.mojang.set_releases(BOTH)
    assert update(m).ok and m.lock.minecraft == "1.21.4"
    if world:
        (m.server_dir / "world" / "level.dat").write_bytes(level_dat(version="1.21.4"))


def there(m) -> tuple:
    return (sorted(p.name for p in m.mods_dir.glob("*.jar")), sorted(p.name for p in m.server_dir.glob("runtime-*")))


THEN = (["AAA-1.0.jar"], ["runtime-1.21.1.txt"])
NOW = (["AAA-2.0.jar"], ["runtime-1.21.4.txt"])


def listed(m) -> tuple:
    assert lockmod.load(m.config.root).to_dict() == m.lock.to_dict()
    return m.lock.minecraft, [x.filename for x in m.lock.mods]


def restore(m, archive, how, capsys=None) -> str:
    if how == "page":
        return snapshots.roll_back(archive, m)
    assert cli.cmd_restore(SimpleNamespace(archive=archive.name, yes=True)) == 0
    return capsys.readouterr().out


def test_a_backup_from_the_command_line_has_its_details(server, capsys):
    m = server
    assert cli.cmd_backup(SimpleNamespace(list=False, label="mine")) == 0
    archive = backup.list_backups(m.config.backups.dir)[-1]
    newer(m)
    assert "rolled back to" in restore(m, archive, "page")
    assert there(m) == THEN and listed(m) == ("1.21.1", ["AAA-1.0.jar"]) and m.lock.loader_version == "loader-1.21.1"


@pytest.mark.parametrize("others", ["with other backups", "alone"])
@pytest.mark.parametrize("how", ["page", "command"])
def test_a_backup_without_details(server, how, others, capsys):
    """The list still said 1.21.4 and the newer mod, and the update check "up to date"."""
    m = server
    (m.mods_dir / "Mine.jar").write_bytes(mod("1", "mine"))
    archive = backup.create(m.server_dir, m.config.backups.dir, "old", [])
    (m.mods_dir / "Mine.jar").unlink()
    newer(m)
    if others == "alone":
        for path in m.config.backups.dir.glob("*"):
            if path != archive:
                path.unlink()
    restore(m, archive, how, capsys)
    assert there(m) == (["AAA-1.0.jar", "Mine.jar"], THEN[1])
    # What isn't known isn't on the list: with the update's own backup there, the older mod is.
    assert listed(m) == ("1.21.1", ["AAA-1.0.jar"] if others == "with other backups" else [])
    assert m.lock.loader_version is None
    (m.mods_dir / "Mine.jar").unlink()  # (an own file waits for no newer Minecraft: said on the Mods page)
    d = Daemon(m, autostart=False)
    assert "up to date" not in d.check_for_updates(force=True) and m.lock.loader_version == f"loader-{m.lock.minecraft}"
    if others == "alone":  # (the older build isn't on the list, so it waits for that to go: this Minecraft first)
        assert listed(m) == ("1.21.1", ["AAA-1.0.jar"]) and there(m) == THEN
        assert "up to date" not in d.check_for_updates(force=True)
    assert listed(m) == ("1.21.4", ["AAA-2.0.jar"]) and there(m) == NOW


def test_a_backup_without_details_from_a_newer_minecraft(server):
    """The older Minecraft that the list says must not be put under the world that the newer one saved."""
    m = server
    newer(m)
    archive = backup.create(m.server_dir, m.config.backups.dir, "old", [])
    first = next(x for x in backup.list_backups(m.config.backups.dir) if "to-1.21.4" in x.name)
    assert "rolled back" in snapshots.roll_back(first, m) and listed(m)[0] == "1.21.1"
    snapshots.roll_back(archive, m)
    assert there(m) == NOW and listed(m) == ("1.21.4", [])
    configmod.set_value(m.config.path, "updates", "strategy", '"mods-only"')
    m.reload_config()
    assert update(m).ok and listed(m) == ("1.21.4", ["AAA-2.0.jar"]) and there(m) == NOW


def test_a_backup_without_details_of_the_same_server(server):
    """Nothing is unknown then: the list stays as it is, and nothing is put in again."""
    m = server
    archive = backup.create(m.server_dir, m.config.backups.dir, "old", [])
    before = m.lock.to_dict()
    snapshots.roll_back(archive, m)
    assert m.lock.to_dict() == before == lockmod.load(m.config.root).to_dict() and m.check()[1].empty


def test_the_command_puts_the_list_back_too(server, capsys):
    m = server
    assert cli.cmd_backup(SimpleNamespace(list=False, label="mine")) == 0
    archive = backup.list_backups(m.config.backups.dir)[-1]
    newer(m)
    configmod.set_value(m.config.path, "server", "memory", '"3G"')
    settings = configmod.read_text(m.config.path)
    said = restore(m, archive, "command", capsys)
    assert there(m) == THEN and listed(m) == ("1.21.1", ["AAA-1.0.jar"])
    assert "craft-conductor.toml was not changed" in said and "modpack" not in said
    assert configmod.read_text(m.config.path) == settings  # (its settings stay as they are now)
    assert update(m).ok and there(m) == NOW and listed(m) == ("1.21.4", ["AAA-2.0.jar"])


def test_the_command_with_a_backup_without_the_mods(server, capsys):
    m = server
    m.config.backups.include = ["world"]
    assert cli.cmd_backup(SimpleNamespace(list=False, label="world")) == 0
    archive = backup.list_backups(m.config.backups.dir)[-1]
    newer(m)
    restore(m, archive, "command", capsys)
    assert there(m) == (NOW[0], THEN[1]) and listed(m) == ("1.21.1", ["AAA-2.0.jar"])


@pytest.mark.parametrize("version", ["VERSION1", "VERSION2"])
def test_the_command_says_that_the_pack_stays_as_it_is(server, capsys, version):
    m = server

    def pack(version: str) -> None:
        for key, value in (("source", "modrinth"), ("project", "PACKO001"), ("version", version)):
            configmod.set_value(m.config.path, "modpack", key, json.dumps(value))
        m.reload_config()
    pack("VERSION1")
    assert cli.cmd_backup(SimpleNamespace(list=False, label="mine")) == 0
    pack(version)
    said = restore(m, backup.list_backups(m.config.backups.dir)[-1], "command", capsys)
    last = "the control panel's Roll back the whole server also puts the modpack's version and settings back"
    assert (said.splitlines()[-1] == last) == (version == "VERSION2")
    assert tomllib.loads(configmod.read_text(m.config.path))["modpack"]["version"] == version


def test_a_backup_without_details_of_a_server_with_no_world_yet(server):
    """(reading the world's version failed then, and the list stayed as it was)"""
    m = server
    shutil.rmtree(m.server_dir / "world")
    archive = backup.create(m.server_dir, m.config.backups.dir, "old", [])
    newer(m, world=False)
    snapshots.roll_back(archive, m)
    assert there(m) == THEN and [x.filename for x in m.lock.mods] == ["AAA-1.0.jar"] and m.lock.loader_version is None
