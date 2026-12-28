"""Snapshots: backups that say what changed, and roll the whole server back."""

import json
import shutil
import tomllib

import pytest

from craft_conductor import backup, clientpack, config as configmod, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon

from test_manager import manager, update


def test_backups_before_updates_are_named_for_what_they_are(make_config, http, modrinth):
    """No empty "before install" backup offered for Roll back to this, and a mods-only update
    isn't named "before-1.21.1-to-1.21.1"."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    assert update(manager(cfg, http, ["1.21.1"])).ok
    assert backup.list_backups(cfg.backups.dir) == []
    assert not list(cfg.backups.dir.glob("*")) if cfg.backups.dir.exists() else True  # (its note too)
    modrinth.version("AAA", "1.1", ["1.21.1"])
    assert update(manager(configmod.load(cfg.root), http, ["1.21.1"])).ok
    assert [p.name.split("-", 2)[2] for p in backup.list_backups(cfg.backups.dir)] == ["before-mod-updates-1.21.1.tar.gz"]


def test_what_changed_and_rolling_back(make_config, http, modrinth):
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    modrinth.version("AAA", "2.0", ["1.21.4"])
    modrinth.project("BBB", "newmod", "New Mod")
    modrinth.version("BBB", "1.0", ["1.21.4"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    sd = cfg.server.dir
    (sd / "config").mkdir()
    (sd / "config" / "goodmod.toml").write_text("speed = 1\n")
    d = Daemon(m, autostart=False)
    first = d.backup_now("first")
    assert "created" in first
    archive1 = backup.list_backups(cfg.backups.dir)[-1]
    note = snapshots.load(archive1)
    assert note["minecraft"] == "1.21.1" and [x["version"] for x in note["mods"].values()] == ["1.0"]
    assert "goodmod" in note["toml"] and note["configs"]["config/goodmod.toml"]

    # Changes: a new mod, a new Minecraft (the update makes its own snapshot first), a setting, a config file.
    configmod.append_mod(cfg.path, ModSpec("modrinth", "newmod"))
    m2 = manager(configmod.load(cfg.root), http, ["1.21.1", "1.21.4"])
    assert update(m2).ok
    (sd / "server.properties").write_text("difficulty=hard\nrcon.password=secret\nmanagement-server-secret=abc\n")
    (sd / "config" / "goodmod.toml").write_text("speed = 2\n")
    Daemon(m2, autostart=False).backup_now("after")
    names = [p.name for p in backup.list_backups(cfg.backups.dir)]
    # (the first install's own backup, of a server with no world yet, went once it worked)
    assert len(names) == 3 and "first" in names[0] and "before-1.21.1-to-1.21.4" in names[1]
    listing = snapshots.listing(cfg.backups.dir)
    assert listing[names[0]]["snapshot"]
    assert listing[names[1]]["changes"] == ["craft-conductor's settings for the server changed"]  # newmod added to craft-conductor.toml
    last = listing[names[2]]["changes"]
    assert last[:4] == ["Minecraft 1.21.1 → 1.21.4", "+ New Mod 1.0", "~ Good Mod 1.0 → 2.0", "Setting difficulty: (none) → hard"]
    assert "Mod config files changed: config/goodmod.toml" in last
    assert not any("rcon" in line or "management" in line for line in last)

    # Rolling back to the first puts everything back: files, mod list, settings.
    message = snapshots.roll_back(archive1, m2)
    assert "rolled back" in message
    assert m2.lock.minecraft == "1.21.1" and [x.version_number for x in m2.lock.mods] == ["1.0"]
    assert [s.id for s in m2.config.mods] == ["goodmod"]
    assert (sd / "config" / "goodmod.toml").read_text() == "speed = 1\n"
    assert sorted(p.name for p in (sd / "mods").iterdir()) == ["AAA-1.0.jar"]
    assert snapshots.changes(snapshots.load(archive1), snapshots.describe(m2)) == []  # nothing left to undo
    # Pruning takes the notes away with the backups.
    backup.prune(cfg.backups.dir, 1)
    assert sorted(p.name for p in cfg.backups.dir.iterdir() if not p.name.startswith(".")) == [names[2], names[2] + ".json"]


def test_rolling_back_keeps_where_the_backups_are_kept(make_config, http, modrinth, tmp_path):
    """A backup made before Folders → Backups moved them carries the server's settings from then
    ([backups] dir its own folder): restoring it keeps the backups where they are now, so they're
    still listed and move with the others (#136)."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    assert "created" in Daemon(m, autostart=False).backup_now("before the move")
    old = backup.list_backups(cfg.backups.dir)[-1]
    elsewhere = tmp_path / "backups-elsewhere" / "alpha"  # (what the move does: the files, then the setting)
    elsewhere.parent.mkdir()
    cfg.backups.dir.rename(elsewhere)
    configmod.set_value(cfg.path, "backups", "dir", configmod.toml_string(str(elsewhere)))
    m.reload_config()
    assert "rolled back" in snapshots.roll_back(elsewhere / old.name, m)
    assert m.config.backups.dir == elsewhere and configmod.load(cfg.root).backups.dir == elsewhere
    assert [p.name for p in backup.list_backups(m.config.backups.dir)] == [old.name]
    # One made while they were there, restored after they went back to the server's own folder.
    assert "created" in Daemon(m, autostart=False).backup_now("while elsewhere")
    newer = backup.list_backups(elsewhere)[-1]
    assert str(elsewhere).replace("\\", "\\\\") in snapshots.load(newer)["toml"]
    elsewhere.rename(cfg.root / "backups")
    configmod.unset_value(cfg.path, "backups", "dir")
    m.reload_config()
    assert "rolled back" in snapshots.roll_back(cfg.root / "backups" / newer.name, m)
    assert m.config.backups.dir == cfg.root / "backups"
    assert "dir" not in tomllib.loads(configmod.read_text(cfg.path)).get("backups", {})


def test_rolling_back_an_imported_server_keeps_its_own_folders(make_config, http, modrinth, tmp_path):
    """The backups that came along are of the first server, whose folder is somewhere else: rolled back to one, the
    imported server used that folder too, and the next roll back wrote over the first server's world (#706)."""
    from craft_conductor import transfer
    cfg = make_config()
    first = tmp_path / "my minecraft"
    cfg.server.dir.rename(first)
    configmod.set_value(cfg.path, "server", "dir", configmod.toml_string(str(first)))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (first / "world").mkdir()
    (first / "world" / "level.dat").write_bytes(b"then")
    assert "created" in Daemon(m, autostart=False).backup_now("then")
    archive = backup.list_backups(m.config.backups.dir)[-1]
    out = transfer.export(m, tmp_path / "x.craft-conductor.zip", include_backups=True)
    transfer.import_into(out, tmp_path / "new")
    (first / "world" / "level.dat").write_bytes(b"months later")
    new = manager(configmod.load(tmp_path / "new"), http, ["1.21.1"])
    for _ in range(2):
        assert snapshots.roll_back(new.config.backups.dir / archive.name, new).startswith("rolled back")
        assert new.server_dir == (tmp_path / "new" / "server").resolve()
    assert (first / "world" / "level.dat").read_bytes() == b"months later"


@pytest.mark.parametrize("now", ["set", "not set", "damaged", "gone"])
def test_rolling_back_keeps_this_computers_folders(make_config, http, modrinth, tmp_path, now):
    """A backup made on another system can have a folder to copy to that isn't one here: the settings couldn't be read
    any more, and the server was missing from the list (#706)."""
    cfg = make_config()
    if now != "not set":
        configmod.set_value(cfg.path, "backups", "copy_to", configmod.toml_string(str(tmp_path / "usb")))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    assert "created" in Daemon(m, autostart=False).backup_now("then")
    archive = backup.list_backups(cfg.backups.dir)[-1]
    note = snapshots.load(archive)
    for table, key, value in (("server", "dir", "../other/server"), ("backups", "dir", "../other/backups"),
                              ("backups", "copy_to", "not/a/full/path")):
        note["toml"] = configmod.with_value(note["toml"], table, key, json.dumps(value))
    snapshots.note_path(archive).write_text(json.dumps(note), encoding="utf-8")
    if now == "damaged":
        cfg.path.write_text("[server\n", encoding="utf-8")
    elif now == "gone":
        cfg.path.unlink()
    assert snapshots.roll_back(archive, m).startswith("rolled back")
    after = configmod.load(cfg.root)
    assert (after.server.dir, after.backups.dir) == (cfg.server.dir, cfg.backups.dir)
    assert after.backups.copy_to == (None if now == "not set" else tmp_path / "usb")
    assert "../other" not in configmod.read_text(cfg.path)


def links_now(m) -> tuple:
    m.reload_config()
    c = m.config.client
    return c.enabled, c.token, c.expires


@pytest.mark.parametrize("kind", ["with its secrets", "without them", "with them in its settings' text", "files only"])
def test_rolling_back_leaves_the_invite_links_as_they_are(make_config, http, modrinth, kind):
    cfg = make_config()
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok

    def set_enabled(on: bool) -> None:
        configmod.set_value(cfg.path, "client", "enabled", "true" if on else "false")

    def back_up(name: str):
        m.reload_config()
        assert "created" in Daemon(m, autostart=False).backup_now(name)
        archive = backup.list_backups(cfg.backups.dir)[-1]
        assert name in archive.name
        path = snapshots.note_path(archive)
        note = json.loads(path.read_text(encoding="utf-8"))
        if kind != "with its secrets":
            note.pop("secrets", None)
        if kind == "with them in its settings' text":
            note["toml"] = configmod.read_text(cfg.path)
        path.write_text(json.dumps(note), encoding="utf-8") if kind != "files only" else path.unlink()
        return archive

    none = back_up("none-yet")
    set_enabled(True)
    clientpack.make_link(cfg.path)
    first = back_up("first")
    clientpack.make_link(cfg.path)
    now = links_now(m)
    for archive in (none, first):  # the newest stays the newest
        snapshots.roll_back(archive, m)
        assert links_now(m) == now
    clientpack.stop_link(cfg.path)
    now = links_now(m)
    snapshots.roll_back(first, m)  # stopped stays stopped
    assert links_now(m) == now and not m.config.client.link_works(now[2] + 1)
    set_enabled(False)
    now = links_now(m)
    snapshots.roll_back(first, m)
    assert links_now(m) == now and not now[0]


@pytest.fixture
def own_files(make_config, http, modrinth):
    """A server, with ways to see and set which side a mod file of your own is on, and to back up and roll back."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    (cfg.root / "client-mods").mkdir()
    sides = {"players": cfg.root / "client-mods", "server": cfg.server.dir / "mods"}

    class Own:
        root = cfg.root
        manager = m
        backups = cfg.backups.dir

        @staticmethod
        def files() -> dict:
            return {side: {p.name: p.read_text() for p in folder.glob("*.jar*") if p.name != "AAA-1.0.jar"}
                    for side, folder in sides.items()}

        @staticmethod
        def put(**files) -> None:
            for side, folder in sides.items():
                for name in Own.files()[side]:
                    (folder / name).unlink()
                for name, text in files.get(side, {}).items():
                    (folder / name).write_text(text)

        @staticmethod
        def back_up(old: bool = False):
            assert "created" in Daemon(m, autostart=False).backup_now("then")
            archive = backup.list_backups(cfg.backups.dir)[-1]
            if old:  # (made before the fix: it doesn't say what was with players' mods)
                path = snapshots.note_path(archive)
                note = json.loads(path.read_text(encoding="utf-8"))
                del note["client_mods"]
                path.write_text(json.dumps(note), encoding="utf-8")
            return archive
    return Own


KEPT = "\nNot in this backup, so kept but switched off: "


def test_rolling_back_puts_your_own_mod_file_on_the_side_it_was_on(own_files):
    """Set from Players to Server after the backup, a mod file of your own was gone for good after a roll back; the
    other way round it was on both sides (#595)."""
    tweaks = {"My Tweaks-1.0.jar": "homemade"}
    for then, now in (("players", "server"), ("server", "players"), ("players", "players"), ("server", "server")):
        own_files.put(**{then: tweaks})
        archive = own_files.back_up()
        own_files.put(**{now: tweaks})
        assert KEPT not in snapshots.roll_back(archive, own_files.manager), (then, now)
        assert own_files.files() == {"players": {}, "server": {}, then: tweaks}, (then, now)
    own_files.put(players=tweaks, server=tweaks)  # (on both sides then: on both again)
    archive = own_files.back_up()
    own_files.put(server=tweaks)
    own_files.put(players=tweaks)
    snapshots.roll_back(archive, own_files.manager)
    assert own_files.files() == {"players": tweaks, "server": tweaks}
    # On both sides now, on players' only then.
    own_files.put(players=tweaks)
    archive = own_files.back_up()
    own_files.put(players=tweaks, server=tweaks)
    assert KEPT not in snapshots.roll_back(archive, own_files.manager)
    assert own_files.files() == {"players": tweaks, "server": {}}
    # Players' mods that came after the backup stay, as ever: also when the server got the file too.
    own_files.put()
    archive = own_files.back_up()
    own_files.put(players=tweaks, server=tweaks)
    assert snapshots.roll_back(archive, own_files.manager).endswith(KEPT + "My Tweaks-1.0.jar")
    assert own_files.files() == {"players": tweaks, "server": {"My Tweaks-1.0.jar.disabled": "homemade"}}
    own_files.put()
    snapshots.roll_back(archive, own_files.manager)
    own_files.put(players={"New.jar": "new"})
    snapshots.roll_back(archive, own_files.manager)
    assert own_files.files()["players"] == {"New.jar": "new"}
    # Nor does one go because Craft Conductor put a mod with that file name on the server.
    folder = own_files.root / "client-mods"
    shutil.copy2(own_files.manager.mods_dir / "AAA-1.0.jar", folder)
    snapshots.roll_back(archive, own_files.manager)
    assert (folder / "AAA-1.0.jar").is_file()


def test_your_own_mod_file_the_backup_hasnt_got_is_kept_switched_off(own_files):
    own_files.put(server={"Mine.jar": "one", "Off.jar.disabled": "off"})
    archive = own_files.back_up()
    # One that came after it, one with other content, one switched off since, one switched on since.
    own_files.put(server={"Late.jar": "late", "Mine.jar": "two", "Off.jar": "off", "Later.jar.disabled": "later"})
    message = snapshots.roll_back(archive, own_files.manager)
    assert message.endswith(KEPT + "Late.jar, Later.jar, Mine (2).jar"), message
    after = {"Mine.jar": "one", "Off.jar.disabled": "off", "Late.jar.disabled": "late", "Later.jar.disabled": "later",
             "Mine (2).jar.disabled": "two"}
    assert own_files.files() == {"players": {}, "server": after}
    assert KEPT not in snapshots.roll_back(own_files.back_up(), own_files.manager)  # (nothing new to say, nothing doubled)
    assert own_files.files()["server"] == after
    # Another file of the same name with players' mods now: it doesn't replace the backup's either.
    own_files.put(server={"Mine.jar": "one"})
    archive = own_files.back_up()
    own_files.put(players={"Mine.jar": "two"})
    assert snapshots.roll_back(archive, own_files.manager).endswith(KEPT + "Mine (2).jar")
    assert own_files.files() == {"players": {}, "server": {"Mine.jar": "one", "Mine (2).jar.disabled": "two"}}


def test_the_question_names_your_own_files_and_player_lists_that_go_back(own_files):
    """With only a mod file of your own moved, added or removed since, or a player let in, it said that nothing but the world
    had changed (#805)."""
    m, mine, more = own_files.manager, {"Mine.jar": "one"}, {"Mine.jar": "one", "Late.jar": "late"}
    said = lambda *names: [f"Your own mod files changed: {', '.join(names)}"] if names else []
    for then, now, names in (({"players": mine}, {"server": mine}, ["Mine.jar"]), ({"server": mine}, {"players": mine}, ["Mine.jar"]),
                             ({"server": mine}, {"server": more}, ["Late.jar"]), ({"server": mine}, {}, ["Mine.jar"]), ({"players": mine}, {}, ["Mine.jar"]),
                             ({"server": mine}, {"server": {"Mine.jar.disabled": "one"}}, ["Mine.jar"]), ({"server": mine}, {"server": {"Mine.jar": "two"}}, ["Mine.jar"]),
                             ({"players": mine}, {"players": more}, []), ({"server": mine}, {"server": mine}, [])):  # (players' newer files stay)
        own_files.put(**then)
        archive = own_files.back_up()
        own_files.put(**now)
        assert snapshots.undone_by(archive, m) == said(*names), (then, now)
    own_files.put()
    who = m.server_dir / "whitelist.json"
    who.write_text('[{"uuid": "1", "name": "Ann"}, {"uuid": "2", "name": "Bob"}]')
    archive = own_files.back_up()
    who.write_text('[\n  {"name": "Bob", "uuid": "2"},\n  {"name": "Ann", "uuid": "1"}\n]')  # (Minecraft wrote it again)
    assert snapshots.undone_by(archive, m) == []
    who.write_text('[{"uuid": "2", "name": "Bob"}]')
    assert snapshots.undone_by(archive, m) == ["Player lists changed: whitelist.json"]
    old = own_files.back_up(old=True)  # (made before 0.31.5: it can't say)
    note = json.loads(snapshots.note_path(old).read_text(encoding="utf-8"))
    snapshots.note_path(old).write_text(json.dumps({k: v for k, v in note.items() if k not in ("own_mods", "players")}), encoding="utf-8")
    own_files.put(server=mine)
    who.unlink()
    assert snapshots.undone_by(old, m) == []


def test_to_an_older_backup_and_back_to_the_newer_one(own_files):
    """A file the backup has under any name isn't kept once more, and a second one kept gets no longer name."""
    m = own_files.manager
    own_files.put(server={"Mine.jar": "one"}, players={"Theirs.jar": "1"})
    first = own_files.back_up()
    own_files.put(server={"Mine.jar": "two", "Late.jar": "late"}, players={"Theirs.jar": "2", "New.jar": "new"})
    second = own_files.back_up()
    then = own_files.files()
    assert snapshots.roll_back(first, m).endswith(KEPT + "Late.jar, Mine (2).jar")
    assert own_files.files() == {"players": then["players"], "server": {"Mine.jar": "one", "Late.jar.disabled": "late",
                                                                        "Mine (2).jar.disabled": "two"}}
    for _ in range(2):  # (it hasn't got "one"; "two" is its Mine.jar)
        assert snapshots.roll_back(second, m).endswith(KEPT + "Mine (2).jar")
        assert own_files.files() == {**then, "server": {**then["server"], "Mine (2).jar.disabled": "one"}}
    # One it hasn't got, beside two of that name: "(3)", not "(2) (2)".
    own_files.put(server={"Mine.jar": "one", "Mine (2).jar.disabled": "two"})
    first = own_files.back_up()
    own_files.put(server={"Mine (2).jar": "three"})
    assert snapshots.roll_back(first, m).endswith(KEPT + "Mine (3).jar")
    assert own_files.files()["server"] == {"Mine.jar": "one", "Mine (2).jar.disabled": "two", "Mine (3).jar.disabled": "three"}
    # The same with players' mods: the file they had comes back also from under another name, and from the server's.
    own_files.put(players={"Mine.jar": "two"}, server={"Both.jar": "both"})
    second = own_files.back_up()
    for now in ({"Mine (2).jar.disabled": "two"}, {"Mine (2).jar": "two", "Mine.jar": "two"}):
        own_files.put(server=now)
        assert KEPT not in snapshots.roll_back(second, m)
        assert own_files.files() == {"players": {"Mine.jar": "two"}, "server": {"Both.jar": "both"}}
    own_files.put(players={"Both.jar": "both"}, server={"Both.jar": "both"})
    second = own_files.back_up()
    own_files.put(server={"Both.jar": "both"})
    assert KEPT not in snapshots.roll_back(second, m)
    assert own_files.files() == {"players": {"Both.jar": "both"}, "server": {"Both.jar": "both"}}
    own_files.put(server={"Mine.jar": "one"})
    first = own_files.back_up()
    own_files.put(players={"Mine (2).jar": "one", "Mine.jar": "two"})
    assert snapshots.roll_back(first, m).endswith(KEPT + "Mine (2).jar")
    assert own_files.files() == {"players": {}, "server": {"Mine.jar": "one", "Mine (2).jar.disabled": "two"}}


def test_an_older_backup_never_loses_your_own_mod_file(own_files):
    """A backup from before the fix doesn't say which files were with players' mods."""
    own_files.put(players={"Mine.jar": "one"})
    archive = own_files.back_up(old=True)
    own_files.put(server={"Mine.jar": "one"})
    assert snapshots.roll_back(archive, own_files.manager).endswith(KEPT + "Mine.jar")
    assert own_files.files() == {"players": {}, "server": {"Mine.jar.disabled": "one"}}
    # One without a note at all (only the files).
    own_files.put(server={"Mine.jar": "one"})
    snapshots.note_path(archive).unlink()
    message = snapshots.roll_back(archive, own_files.manager)
    assert "only the files" in message and message.endswith(KEPT + "Mine.jar")


def test_the_command_lines_restore_keeps_your_own_mod_files_too(own_files, monkeypatch, capsys):
    from types import SimpleNamespace

    from craft_conductor import cli
    m = own_files.manager
    monkeypatch.setattr(cli, "_manager", lambda args: m)
    monkeypatch.setattr(cli, "running_pid", lambda m: None)
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)

    def restore(archive) -> str:
        assert cli.cmd_restore(SimpleNamespace(archive=archive.name, yes=True)) == 0
        return capsys.readouterr().out
    own_files.put(players={"Theirs.jar": "theirs"}, server={"Mine.jar": "one"})
    archive = own_files.back_up()
    settings = m.config.path.read_bytes()
    own_files.put(players={"Mine.jar": "one"}, server={"Theirs.jar": "theirs", "Late.jar": "late"})
    assert "Not in this backup, so kept but switched off: Late.jar\n" in restore(archive)
    assert own_files.files() == {"players": {"Theirs.jar": "theirs"}, "server": {"Mine.jar": "one", "Late.jar.disabled": "late"}}
    assert m.config.path.read_bytes() == settings  # (only the files, as before)
    # A file with players' mods stays there when the server has a mod Craft Conductor put in with that name.
    m.lock.mods[0].filename = "AAA-2.0.jar"  # (updated since that backup)
    shutil.copy2(m.mods_dir / "AAA-1.0.jar", own_files.root / "client-mods")
    assert "so kept but switched off: Late.jar\n" in restore(archive)
    assert (own_files.root / "client-mods" / "AAA-1.0.jar").is_file()
    # A backup without a note: only what would be gone.
    own_files.put(server={"Mine.jar": "two"})
    snapshots.note_path(archive).unlink()
    assert "switched off: Mine (2).jar\n" in restore(archive)


def test_what_a_roll_back_doesnt_keep(own_files):
    """Only the owner's own files: not the modpack's (it has them); and a backup without the mods leaves the ones
    there now as they are."""
    from craft_conductor import packupdate
    from craft_conductor.http import sha1_file
    m = own_files.manager
    own_files.put()
    archive = own_files.back_up()
    own_files.put(server={"Pack.jar": "the pack's", "Changed.jar": "changed by you"})
    state = packupdate.state_path(own_files.root)
    state.parent.mkdir(exist_ok=True)
    state.write_text(json.dumps({"files": {"mods/Pack.jar": sha1_file(m.mods_dir / "Pack.jar"), "mods/Changed.jar": "0" * 40}}))
    assert snapshots.roll_back(archive, m).endswith(KEPT + "Changed.jar")
    assert own_files.files()["server"] == {"Changed.jar.disabled": "changed by you"}
    own_files.put(players={"Mine.jar": "one"})
    configmod.set_value(m.config.path, "backups", "include", '["world"]')
    m.reload_config()
    archive = own_files.back_up()
    own_files.put(server={"Mine.jar": "one"})
    assert KEPT not in snapshots.roll_back(archive, m)
    assert own_files.files() == {"players": {}, "server": {"Mine.jar": "one"}}


def test_an_older_backup_restores_its_files(make_config, http, modrinth):
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    archive = backup.create(cfg.server.dir, cfg.backups.dir, "old", [])  # (no note: made by craft-conductor 0.14)
    assert "only the files" in snapshots.roll_back(archive, m)
    assert snapshots.listing(cfg.backups.dir)[archive.name]["snapshot"] is False


def test_rolling_back_from_the_page(hub_env):
    from test_hub import login
    from test_web import wait_for
    hub, c = hub_env
    login(c)
    assert c.post("/api/servers/alpha/backups/create", {"label": "one"})[0] == 200
    wait_for(lambda: any("one" in x["name"] for x in c.get("/api/servers/alpha/backups")[1]["backups"]), timeout=30)
    b = next(x for x in c.get("/api/servers/alpha/backups")[1]["backups"] if "one" in x["name"])
    assert b["snapshot"] and b["minecraft"] == "1.21.1"
    assert c.get(f"/api/servers/alpha/backups/changes?name={b['name']}")[1] == {"snapshot": True, "undo": [], "stays": []}
    assert c.get("/api/servers/alpha/backups/changes?name=../x")[0] == 404


WORLD_STAYS = ("The world isn't in this backup: it stays as Minecraft 1.21.4 saved it, and the server gets Minecraft 1.21.1. "
               "Opening it in an older version can lose what 1.21.4 added (blocks, items, whole chunks).")
MODS_STAY = ("The mods aren't in this backup: they stay the ones for Minecraft 1.21.4, and the server gets Minecraft 1.21.1, "
             "so it may not start.")


@pytest.fixture
def without_a_part(make_config, http, modrinth):
    """(manager, its backup without ``part``, made on 1.21.1; ``upgrade``: brings the server to 1.21.4, and its world)"""
    def make(part):
        modrinth.project("AAA", "goodmod", "Good Mod")
        modrinth.version("AAA", "1.0", ["1.21.1"])
        modrinth.version("AAA", "2.0", ["1.21.4"])
        cfg = make_config([ModSpec("modrinth", "goodmod")])
        m = manager(cfg, http, ["1.21.1"])
        assert update(m).ok
        world = cfg.server.dir / "world"
        world.mkdir()
        (world / "level.dat").write_bytes(b"then")
        cfg.backups.include = [x for x in cfg.backups.include if x != part]
        assert "created" in Daemon(m, autostart=False).backup_now("then")

        def upgrade():
            m.mojang.set_releases(["1.21.1", "1.21.4"])
            assert update(m).ok and m.lock.minecraft == "1.21.4"
            (world / "region").mkdir()
            (world / "region" / "r.0.0.mca").write_bytes(bytes(6_000_000))
        return m, backup.list_backups(cfg.backups.dir)[-1], upgrade
    return make


@pytest.mark.parametrize("without,said", [("nothing", []), ("world", [WORLD_STAYS]), ("mods", [MODS_STAY])])
def test_what_a_backup_doesnt_hold_is_said(without_a_part, monkeypatch, capsys, without, said):
    """A backup without the world put an older Minecraft under the world that a newer one saved, and neither the question
    nor the result said so (#704)."""
    from types import SimpleNamespace

    from craft_conductor import cli
    m, archive, upgrade = without_a_part(without)
    upgrade()
    monkeypatch.setattr(cli, "_manager", lambda args: m)
    monkeypatch.setattr(cli, "running_pid", lambda m: None)
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)
    monkeypatch.setattr(cli, "interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda text: print(text) or "n")
    assert cli.cmd_restore(SimpleNamespace(archive=archive.name, yes=False)) == 1
    asked = capsys.readouterr().out.splitlines()
    assert asked[:-1] == said and asked[-1].startswith("replace")  # (before the question)
    assert snapshots.roll_back(archive, m).splitlines()[1:] == said and m.lock.minecraft == "1.21.1"


@pytest.mark.parametrize("without", ["nothing", "world", "mods"])
def test_what_a_roll_back_undoes_isnt_what_the_backup_doesnt_hold(without_a_part, without):
    m, archive, upgrade = without_a_part(without)
    assert snapshots.left_as_is(archive, m) == {  # (the same Minecraft: nothing to warn of)
        "nothing": [], "world": ["The world isn't in this backup: it stays as it is."],
        "mods": ["The mods aren't in this backup: they stay as they are."]}[without]
    upgrade()
    undone = snapshots.undone_by(archive, m)
    assert "Minecraft 1.21.1 \u2192 1.21.4" in undone
    assert any("The world grew" in x for x in undone) == (without != "world")
    assert any("Good Mod" in x for x in undone) == (without != "mods")


def test_the_world_is_said_to_be_as_the_minecraft_that_saved_it_left_it(without_a_part):
    """Updated and not started since: the world is still the older one's, and nothing can be lost."""
    from test_world import level_dat
    m, archive, upgrade = without_a_part("world")
    level = m.server_dir / "world" / "level.dat"
    level.write_bytes(level_dat(version="1.21.1"))
    upgrade()
    assert snapshots.left_as_is(archive, m) == ["The world isn't in this backup: it stays as it is."]
    level.write_bytes(level_dat(version="1.21.4"))
    assert snapshots.left_as_is(archive, m) == [WORLD_STAYS]
    level.write_bytes(level_dat(version="1.21.4\n\nPress this"))  # (a world can come from anyone: only a version is shown)
    assert snapshots.left_as_is(archive, m) == [WORLD_STAYS]
    level.unlink()
    level.with_name("region").rename(m.server_dir / "elsewhere")
    level.parent.rmdir()
    assert snapshots.left_as_is(archive, m) == ["The world isn't in this backup: it stays as it is."]
