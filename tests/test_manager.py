"""End-to-end upgrade tests against a fake `java` and a fake Minecraft server."""

from craft_conductor import backup, lock as lockmod
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.manager import Manager
from craft_conductor.mods import providers_for

from conftest import FakeLoader, FakeMojang


def manager(cfg, http, releases):
    mojang = FakeMojang(http, releases)
    loader = FakeLoader(http, mojang)
    return Manager(cfg, http=http, mojang=mojang, loader=loader, providers=providers_for(cfg, http),
                   echo=False, sleep=lambda s: None)


def update(m):
    decision, changes = m.check()
    assert decision.plan is not None
    return m.apply(decision.plan)


def test_install_upgrade_and_rollback(make_config, http, modrinth):
    modrinth.project("AAA", "goodmod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    server = cfg.server.dir

    # Fresh install on 1.21.1, including a verification boot.
    result = update(m)
    assert result.ok, result.message
    assert (server / "mods" / "AAA-1.0.jar").exists()
    assert (server / "runtime-1.21.1.txt").exists()
    assert lockmod.load(cfg.root).minecraft == "1.21.1"

    # A hand-added jar is never touched.
    (server / "mods" / "handmade.jar").write_bytes(b"mine")
    (server / "world").mkdir()
    (server / "world" / "level.dat").write_bytes(b"level")

    # 1.21.2 comes out and the mod updates for it.
    m.mojang.set_releases(["1.21.1", "1.21.2"])
    modrinth.version("AAA", "1.1", ["1.21.2"])
    decision, changes = m.check()
    assert decision.plan.minecraft == "1.21.1" and changes.empty
    assert any(b.name == "handmade.jar" for p in decision.blocked for b in p.blockers)
    # Disabling the unverified local file allows the upgrade without deleting it.
    m.set_jar("handmade.jar", "disable")
    result = update(m)
    assert result.ok, result.message
    assert not (server / "mods" / "AAA-1.0.jar").exists()
    assert (server / "mods" / "AAA-1.1.jar").exists()
    assert (server / "mods" / "handmade.jar.disabled").read_bytes() == b"mine"
    assert not (server / "runtime-1.21.1.txt").exists()  # old runtime removed
    assert (server / "runtime-1.21.2.txt").exists()
    assert (server / "world" / "level.dat").read_bytes() == b"level"
    assert result.backup and result.backup.exists()
    assert m.lock.minecraft == "1.21.2"

    # 1.21.3: the new mod build crashes on boot -> automatic rollback.
    m.mojang.set_releases(["1.21.1", "1.21.2", "1.21.3"])
    modrinth.version("AAA", "1.2", ["1.21.3"], filename="crash-AAA-1.2.jar")
    result = update(m)
    assert not result.ok
    assert "rolled back" in result.message
    assert (server / "mods" / "AAA-1.1.jar").exists()
    assert not (server / "mods" / "crash-AAA-1.2.jar").exists()
    assert (server / "runtime-1.21.2.txt").exists()
    saved = lockmod.load(cfg.root)
    assert saved.minecraft == "1.21.2"
    assert len(saved.failed_plans) == 1

    # The failed combination is not retried; nothing else is newer, so stay put.
    decision, changes = m.check()
    assert decision.plan.minecraft == "1.21.2"
    assert changes.empty
    assert m.check(retry_failed=True)[0].plan.minecraft == "1.21.3"  # but a manual update retries


def test_local_file_added_after_check_still_prevents_upgrade(make_config, http):
    m = manager(make_config([]), http, ["1.21.1"])
    assert update(m).ok
    m.mojang.set_releases(["1.21.1", "1.21.2"])
    plan = m.check()[0].plan
    assert plan.minecraft == "1.21.2"
    (m.mods_dir / "unverified.jar").write_bytes(b"local test jar")
    result = m.apply(plan)
    assert not result.ok and "unverified.jar" in result.message
    assert m.lock.minecraft == "1.21.1"


def test_download_failure_leaves_server_untouched(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "AAA")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    before = backup.list_backups(cfg.backups.dir)

    m.mojang.set_releases(["1.21.1", "1.21.2"])
    modrinth.version("AAA", "1.1", ["1.21.2"])
    url = next(u for u in http.files if "AAA-1.1" in u)
    http.files[url] = b"corrupted"  # sha1 no longer matches
    result = update(m)
    assert not result.ok
    assert "could not prepare" in result.message
    assert (cfg.server.dir / "mods" / "AAA-1.0.jar").exists()
    assert m.lock.minecraft == "1.21.1"
    assert backup.list_backups(cfg.backups.dir) == before  # never got as far as stopping


def test_unchanged_mods_are_not_redownloaded(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    modrinth.project("BBB")
    modrinth.version("BBB", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "AAA"), ModSpec("modrinth", "BBB")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    http.downloads.clear()
    modrinth.version("BBB", "1.1", ["1.21.1"])
    result = update(m)
    assert result.ok
    assert len(http.downloads) == 1 and "BBB-1.1" in http.downloads[0]
    assert m.loader.installs == ["1.21.1"]  # runtime not reinstalled for a mod-only update


def test_daemon_applies_update_to_running_server(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "AAA")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok

    d = Daemon(m)
    d.proc = m.start_server()
    try:
        assert d.proc.players_online() == 0
        m.mojang.set_releases(["1.21.1", "1.21.2"])
        modrinth.version("AAA", "1.1", ["1.21.2"])
        old = d.proc
        d.check_for_updates()
        assert m.lock.minecraft == "1.21.2"
        assert not old.running
        assert d.proc is not old and d.proc.running
    finally:
        d.proc.stop(10)


def test_import_existing_mods(make_config, http, modrinth):
    import hashlib

    from craft_conductor.mods.modrinth import API

    modrinth.project("AAA", "goodmod", "Good Mod")
    cfg = make_config([])
    mods = cfg.server.dir / "mods"
    mods.mkdir()
    (mods / "good.jar").write_bytes(b"good")
    (mods / "mystery.jar").write_bytes(b"???")
    sha = hashlib.sha1(b"good").hexdigest()
    http.posts[f"{API}/version_files"] = {sha: {"id": "v1", "project_id": "AAA", "version_number": "3.0"}}

    m = manager(cfg, http, ["1.21.1"])
    identified, unknown = m.import_existing()
    assert [x.name for x in identified] == ["Good Mod"]
    assert unknown == ["mystery.jar"]
    assert m.lock.minecraft == "1.21.1"
    assert m.unmanaged_jars() == ["mystery.jar"]


def test_aikars_flags(make_config, http, modrinth):
    from craft_conductor import config as configmod
    from craft_conductor.jvmflags import aikar
    cfg = make_config()
    configmod.set_value(cfg.path, "server", "memory", '"20G"')
    configmod.set_value(cfg.path, "server", "aikar_flags", "true")
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    argv = m.launch_argv(java="java")
    assert argv[1:3] == ["-Xms20G", "-Xmx20G"] and "-XX:G1HeapRegionSize=16M" in argv  # the big-heap variant
    assert argv.index("-XX:+UseG1GC") < argv.index("fake_server.py")
    assert "-XX:G1HeapRegionSize=8M" in aikar(8 * 1024 ** 3)


def test_a_mods_datapack_build_goes_in_the_worlds_datapacks_folder(make_config, http, modrinth):
    """A mod with no build for the server type, used as its datapack (like Terralith on Forge 26.x)."""
    from craft_conductor import config as configmod
    modrinth.project("TERRA", "terralith", "Terralith")
    modrinth.version("TERRA", "2.6d", ["1.21.1"], loaders=("datapack",), filename="Terralith_2.6.zip")
    cfg = make_config([ModSpec("modrinth", "terralith", datapack=True)])
    m = manager(cfg, http, ["1.21.1"])
    server = cfg.server.dir
    result = update(m)
    assert result.ok, result.message
    assert (server / "world" / "datapacks" / "Terralith_2.6.zip").is_file()
    assert not (server / "mods" / "Terralith_2.6.zip").exists()
    [mod] = lockmod.load(cfg.root).mods
    assert mod.datapack and mod.name == "Terralith"
    # (craft-conductor.toml keeps it)
    configmod.append_mod(cfg.path, ModSpec("modrinth", "terralith", datapack=True))
    assert configmod.load(cfg.root).mods[-1].datapack
    # Taken out: removed from the world's datapacks too
    configmod.set_mods(cfg.path, [])
    m.reload_config()
    result = update(m)
    assert result.ok, result.message
    assert not (server / "world" / "datapacks" / "Terralith_2.6.zip").exists()


def test_a_config_file_edited_by_hand_is_read_again(make_config, http, caplog):
    """A backup schedule set to "" in craft-conductor.toml kept running from the settings in memory."""
    import logging
    from craft_conductor import config as configmod
    cfg = make_config([])
    m = manager(cfg, http, ["1.21.1"])
    d = Daemon(m, autostart=False)
    configmod.set_value(cfg.path, "schedule", "backup", '"0 * * * *"')
    d._watch_config()                                   # (changed since it was read: read again)
    assert m.config.schedule.backup == "0 * * * *"
    stamp = m.config_stamp
    d._watch_config()
    assert m.config_stamp == stamp                      # (nothing changed: nothing read)
    configmod.set_value(cfg.path, "schedule", "backup", '""')
    d._watch_config()
    assert m.config.schedule.backup == ""
    with caplog.at_level(logging.WARNING):              # half-typed: kept as it was, said once
        cfg.path.write_text(cfg.path.read_text() + "\n[broken\n")
        d._watch_config()
        d._watch_config()
    assert m.config.schedule.backup == "" and sum("can't be used yet" in r.message for r in caplog.records) == 1
    # what's wrong is kept to be shown (the Servers page, #283), until the file is put right
    assert d.config_problem and "craft-conductor.toml has a problem" in d.config_problem
    cfg.path.write_text(cfg.path.read_text().replace("\n[broken\n", "\n"))
    d._watch_config()
    assert d.config_problem is None


def test_what_craft_conductor_writes_itself_isnt_called_a_change_by_hand(make_config, http, caplog):
    """After a pack's setup or update, Activity said that craft-conductor.toml was changed by hand (#837)."""
    import logging
    from craft_conductor import config as configmod, packupdate
    cfg = make_config([])
    m = manager(cfg, http, ["1.21.1"])
    d = Daemon(m, autostart=False)
    with caplog.at_level(logging.INFO):
        packupdate.record(cfg.root, "modrinth", "PACKPACK", "VERSION2", "A Pack", {}, [], {}, {})
        d._watch_config()
        assert m.config.modpack.version == "VERSION2" and "by hand" not in caplog.text  # (read again all the same)
        cfg.path.write_text(cfg.path.read_text().replace("A Pack", "My Pack"))
        d._watch_config()
        assert m.config.modpack.name == "My Pack" and caplog.text.count("by hand") == 1
        d._watch_config()
        assert caplog.text.count("by hand") == 1


def test_a_bad_hand_edit_is_on_the_servers_page_at_once(hub_env):
    """`warn_minutes = 5` typed into a running Craft Conductor's server: only the console said so; the
    Servers page named it only after a restart (#283). The server keeps its earlier settings meanwhile."""
    from test_hub import login
    from craft_conductor import config as configmod
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    configmod.set_value(d.m.config.path, "updates", "warn_minutes", "5")
    d._watch_config()
    [card] = [s for s in c.get("/api/hub")[1]["servers"] if s["id"] == "alpha"]
    assert card["state"] == "stopped" and "warn_minutes must be a list" in card["problem"]
    configmod.set_value(d.m.config.path, "updates", "warn_minutes", "[5, 1]")
    d._watch_config()
    [card] = [s for s in c.get("/api/hub")[1]["servers"] if s["id"] == "alpha"]
    assert "problem" not in card


class FakeVanilla(FakeLoader):
    """Minecraft's own server: its "loader" version is Minecraft's."""
    name = "vanilla"
    mod_loaders = ()

    def latest_version(self, minecraft):
        return minecraft


def test_an_updates_message_says_the_minecraft_version_once(make_config, http, modrinth):
    """The bell said "Updated: Minecraft (new install) -> 26.4.1", then "Minecraft (none) -> 26.4.1" again, then a
    vanilla server's "loader (none) -> 26.4.1" (#555): the title says Minecraft's version, the lines what else changed."""
    modrinth.project("AAA", "goodmod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    said = []
    m.notifier.send = lambda text, *a, **k: said.append(text)
    assert update(m).ok
    assert said[-1].splitlines() == ["Updated: Minecraft (new install) -> 1.21.1", "loader (none) -> loader-1.21.1", "+ AAA 1.0"]
    m.mojang.set_releases(["1.21.1", "1.21.2"])
    modrinth.version("AAA", "1.1", ["1.21.2"])
    assert update(m).ok
    assert said[-1].splitlines() == ["Updated: Minecraft 1.21.1 -> 1.21.2", "loader loader-1.21.1 -> loader-1.21.2",
                                     "~ AAA 1.0 -> 1.1"]
    # The update check's list still says it: it has no title.
    m.mojang.set_releases(["1.21.1", "1.21.2", "1.21.3"])
    modrinth.version("AAA", "1.2", ["1.21.3"])
    assert m.check()[1].summary()[0] == "Minecraft 1.21.2 -> 1.21.3"


def test_a_vanilla_servers_update_lists_no_loader(make_config, http):
    cfg = make_config(loader="vanilla")
    mojang = FakeMojang(http, ["1.21.1"])
    m = Manager(cfg, http=http, mojang=mojang, loader=FakeVanilla(http, mojang), providers=providers_for(cfg, http),
                echo=False, sleep=lambda s: None)
    said = []
    m.notifier.send = lambda text, *a, **k: said.append(text)
    assert update(m).ok
    assert said[-1] == "Updated: Minecraft (new install) -> 1.21.1"
    mojang.set_releases(["1.21.1", "1.21.2"])
    decision, changes = m.check()
    assert changes.summary() == ["Minecraft 1.21.1 -> 1.21.2"]
    assert m.apply(decision.plan).ok
    assert said[-1] == "Updated: Minecraft 1.21.1 -> 1.21.2"
