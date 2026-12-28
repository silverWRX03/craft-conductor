"""Updating a server made from a modpack to the pack's next version (packupdate.py, #95)."""

import hashlib
import io
import json
import tarfile
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, modpack, packfiles, packupdate
from craft_conductor.config import ModSpec, Pin
from craft_conductor.mods.modrinth import API as MODRINTH
from craft_conductor.properties import read_properties, write_properties
from craft_conductor.setup import NOT_OUR_ADDRESS

from test_manager import manager, update

PROJECT = "PACKPROJ"


def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def daemon_of(m, **also) -> SimpleNamespace:
    """What a pack's update uses of a server's daemon: off, and stopped by someone."""
    return SimpleNamespace(**{"m": m, "proc": None, "want_running": False, "gave_up": False, "last_check": None, "_forget_gone": lambda: None, **also})


def build(http, modrinth, pid: str, vid: str, name: str) -> dict:
    """A mod's build on Modrinth (ids as a pack names them), and its line in a pack's index."""
    if f"{MODRINTH}/project/{pid}" not in http.json:
        modrinth.project(pid, name.lower().replace(" ", ""), name)
    content = f"{name} {vid}".encode()
    url = f"https://cdn.modrinth.com/data/{pid}/versions/{vid}/{name.replace(' ', '')}-{vid}.jar"
    http.files[url] = content
    http.json[f"{MODRINTH}/version/{vid}"] = {
        "id": vid, "project_id": pid, "version_number": vid, "version_type": "release", "game_versions": ["1.21.1"],
        "loaders": ["fabric"], "dependencies": [],
        "files": [{"url": url, "filename": url.rsplit("/", 1)[1], "primary": True, "hashes": {"sha1": sha1(content)}}]}
    return {"path": f"mods/{url.rsplit('/', 1)[1]}", "downloads": [url], "hashes": {"sha1": sha1(content)},
            "env": {"server": "required", "client": "required"}}


def publish(http, vid: str, name: str, date: str, files: list[dict], overrides: dict[str, str], loader: str = "0.16.0",
            minecraft: str = "1.21.1") -> None:
    """A version of the pack on Modrinth."""
    packfiles._known.clear()  # (another test's pack with the same ids)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({
            "formatVersion": 1, "game": "minecraft", "name": "Test Pack", "versionId": name,
            "dependencies": {"minecraft": minecraft, "fabric-loader": loader}, "files": files}))
        for path, text in overrides.items():
            z.writestr(path, text)
    data = buf.getvalue()
    url = f"https://cdn.modrinth.com/data/{PROJECT}/versions/{vid}/pack.mrpack"
    http.files[url] = data
    version = {"id": vid, "project_id": PROJECT, "name": name, "version_number": name, "version_type": "release",
               "date_published": date, "game_versions": [minecraft], "loaders": ["fabric"],
               "files": [{"filename": "pack.mrpack", "url": url, "primary": True, "hashes": {"sha1": sha1(data)}}]}
    http.json[f"{MODRINTH}/version/{vid}"] = version
    listed = [v for v in http.json.get(f"{MODRINTH}/project/{PROJECT}/version", []) if v["id"] != vid]
    http.json[f"{MODRINTH}/project/{PROJECT}/version"] = [version] + listed


def test_a_modrinth_pack_moves_to_its_next_version(make_config, http, modrinth):
    good1, old = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "OLDMODAA", "OLDV0001", "Old Mod")
    cut = build(http, modrinth, "CUTMODAA", "CUTV0001", "Cut Mod")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good1, old, cut],
            {"overrides/config/a.txt": "one", "overrides/config/mine.txt": "pack"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http, exclude=[cut["path"]])
    cfg = configmod.load(cfg.root)
    assert cfg.modpack == configmod.Modpack("modrinth", PROJECT, "PACKV001", "Test Pack 1.0")
    state = packupdate.load_state(cfg.root)
    assert state["mods"] == {"modrinth:GOODMODA": "GOODV001", "modrinth:OLDMODAA": "OLDV0001"}
    assert state["removed"] == ["modrinth:CUTMODAA"] and set(state["files"]) == {"config/a.txt", "config/mine.txt"}
    assert cfg.server.loader_version == "0.16.0"
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    assert {x.name for x in m.lock.mods} == {"Good Mod", "Old Mod"}
    # The pack's loader build, not the newest ("loader-1.21.1" here): players on the pack have that one (#95).
    assert m.lock.loader_version == "0.16.0" and m.check()[1].empty
    (m.server_dir / "config" / "mine.txt").write_text("mine")  # (changed by hand since)

    good2, new = build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod"), build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good2, new, cut],
            {"overrides/config/a.txt": "two", "overrides/config/mine.txt": "pack 2", "overrides/config/new.txt": "new"}, loader="0.16.5")
    found = packupdate.versions(m)
    assert found["current"]["id"] == "PACKV001" and [v["id"] for v in found["newer"]] == ["PACKV002"]
    what = packupdate.preview(m, "PACKV002")
    assert (what["added"], what["removed"], what["updated"], what["kept_removed"]) == (["New Mod"], ["Old Mod"], 1, ["Cut Mod"])
    assert (what["loader"], what["loader_version"]) == ("fabric", "0.16.5")

    d = daemon_of(m)
    message = packupdate.run(d, "PACKV002")
    assert message.startswith("Updated the pack to Test Pack 1.1") and "config/mine.txt" in message
    assert {(x.name, x.version_id) for x in m.lock.mods} == {("Good Mod", "GOODV002"), ("New Mod", "NEWV0001")}
    server = m.server_dir
    assert (server / "config" / "a.txt").read_text() == "two" and (server / "config" / "new.txt").read_text() == "new"
    assert (server / "config" / "mine.txt").read_text() == "mine"  # (yours, kept)
    cfg = m.config
    assert cfg.modpack.version == "PACKV002" and cfg.modpack.name == "Test Pack 1.1"
    assert cfg.server.loader_version == m.lock.loader_version == "0.16.5"
    assert ("modrinth", "CUTMODAA") not in {(s.source, s.id) for s in cfg.mods}  # (still left out)
    assert packupdate.load_state(cfg.root)["mods"] == {"modrinth:GOODMODA": "GOODV002", "modrinth:NEWMODAA": "NEWV0001"}
    assert packupdate.versions(m)["newer"] == []

    # A version that can't be installed changes nothing: the settings and files stay as they were.
    broken = build(http, modrinth, "BADMODAA", "BADV0001", "Bad Mod")
    http.json[f"{MODRINTH}/version/BADV0001"]["loaders"] = ["forge"]  # (not for this server's loader)
    publish(http, "PACKV003", "Test Pack 1.2", "2026-03-01T00:00:00Z", [good2, new, broken], {"overrides/config/a.txt": "three"})
    before = configmod.read_text(cfg.path)
    with pytest.raises(modpack.ModpackError, match="can't be installed"):
        packupdate.run(d, "PACKV003")
    assert configmod.read_text(m.config.path) == before and (server / "config" / "a.txt").read_text() == "two"
    assert m.config.modpack.version == "PACKV002"

    # One that installs but doesn't start is put back too: its files with the rest (they went in after the backup).
    crash = build(http, modrinth, "CRASHMOD", "CRASHV01", "crash")
    publish(http, "PACKV004", "Test Pack 1.3", "2026-04-01T00:00:00Z", [good2, new, crash],
            {"overrides/config/a.txt": "four", "overrides/config/extra.txt": "extra"})
    with pytest.raises(modpack.ModpackError, match="rolled back"):
        packupdate.run(d, "PACKV004")
    assert configmod.read_text(m.config.path) == before and m.config.modpack.version == "PACKV002"
    assert (server / "config" / "a.txt").read_text() == "two" and not (server / "config" / "extra.txt").exists()
    assert {x.name for x in m.lock.mods} == {"Good Mod", "New Mod"}

    # A version that only moves the loader to another build: the server is updated for it all the same.
    publish(http, "PACKV005", "Test Pack 1.4", "2026-05-01T00:00:00Z", [good2, new], {"overrides/config/a.txt": "two"}, loader="0.16.9")
    assert packupdate.preview(m, "PACKV005")["loader_version"] == "0.16.9"
    assert packupdate.run(d, "PACKV005").startswith("Updated the pack to Test Pack 1.4")
    assert m.config.server.loader_version == m.lock.loader_version == "0.16.9"
    assert (server / "runtime-1.21.1.txt").read_text() == "0.16.9"


def test_a_packs_loader_build_is_read_as_the_loader_takes_it(tmp_path):
    assert configmod.loader_build("1.20.1-47.2.0", "1.20.1") == "47.2.0"  # (Forge, as some packs write it)
    assert configmod.loader_build("26.1.2.109", "26.1.2") == "26.1.2.109"
    assert configmod.loader_build("21.1.0-beta", "1.21.1") == "21.1.0-beta"
    for odd in ("", "latest", "../21.1", "21.1.109/../../x", "21.1.109;x", "1" * 50):
        assert configmod.loader_build(odd, "1.21.1") == ""
    with pytest.raises(configmod.ConfigError, match="loader_version"):
        configmod.parse(tmp_path, {"server": {"loader": "neoforge", "loader_version": "21.1/../x"}})


def test_the_loader_is_held_only_on_the_minecraft_its_build_is_for(make_config, http):
    cfg = make_config()
    configmod.set_value(cfg.path, "server", "minecraft", '"1.21.1"')
    configmod.hold_loader(cfg.path, "0.16.0")
    planner = manager(configmod.load(cfg.root), http, ["1.21.1", "1.21.4"]).planner()
    assert planner.plan_for("1.21.1").loader_version == "0.16.0"
    assert planner.plan_for("1.21.4").loader_version == "loader-1.21.4"  # (another Minecraft: the newest build)
    configmod.hold_loader(cfg.path, "")
    assert configmod.load(cfg.root).server.loader_version == ""


def test_what_updating_a_curseforge_pack_keeps_as_you_chose(make_config, http):
    """Mods you removed stay removed, a mod you held at another build stays there, mods you added stay
    yours, and the players' mods follow the pack (unless you took one out of their download)."""
    cfg = make_config()
    path = cfg.path
    for pid in ("1", "2", "3", "4"):
        configmod.append_mod(path, ModSpec("curseforge", pid, pack=True))
    configmod.append_mod(path, ModSpec("curseforge", "7"))  # (added by you)
    for key, version in (("curseforge:1", "11"), ("curseforge:2", "21"), ("curseforge:3", "99"), ("curseforge:4", "41"),
                         ("curseforge:20", "201"), ("curseforge:21", "211")):
        configmod.set_pin(path, key, Pin(version, "1.21.1"))
    configmod.set_value(path, "client", "mods", json.dumps(["curseforge:20", "curseforge:21"]))
    packupdate.record(cfg.root, "curseforge", "500", "9001", "Big Pack 1.0",
                      {"curseforge:1": "11", "curseforge:2": "21", "curseforge:3": "31", "curseforge:4": "41", "curseforge:5": "51"},
                      [], {"curseforge:20": "201", "curseforge:21": "211", "curseforge:22": "221"}, {})
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    Mod = packupdate.Mod
    new = packupdate.Pack("curseforge", "500", "9002", "Big Pack 1.1", "1.21.1", "fabric",
                          server={k: Mod(k, v, n) for k, v, n in (
                              ("curseforge:1", "12", "One"), ("curseforge:3", "32", "Three"), ("curseforge:4", "41", "Four"),
                              ("curseforge:5", "52", "Five"), ("curseforge:6", "61", "Six"), ("curseforge:7", "71", "Seven"))},
                          friends={k: Mod(k, v, n) for k, v, n in (
                              ("curseforge:20", "202", "Twenty"), ("curseforge:22", "222", "Twenty-two"), ("curseforge:23", "231", "Twenty-three"))})
    p = packupdate.plan(m, new)
    assert [x.key for x in p.move] == ["curseforge:1"]           # held at the pack's file: moves on
    assert p.remove == ["curseforge:2"]                           # the pack dropped it
    assert [x.key for x in p.kept_held] == ["curseforge:3"]      # you held it at another build
    assert [x.key for x in p.kept_removed] == ["curseforge:5"]   # you removed it
    assert [x.key for x in p.add] == ["curseforge:6"]            # new (Seven is already yours)
    assert [x.key for x in p.friends_move] == ["curseforge:20"]
    assert [x.key for x in p.friends_add] == ["curseforge:23"]   # (22 was taken out of the download: it stays out)
    assert p.friends_remove == ["curseforge:21"] and p.minecraft is None

    packupdate.Change(m, p).settings()
    cfg = m.config
    assert [(s.id, s.pack) for s in cfg.mods] == [("1", True), ("3", True), ("4", True), ("7", False), ("6", True)]
    assert {k: v.version for k, v in cfg.pins.items()} == {"curseforge:1": "12", "curseforge:3": "99", "curseforge:4": "41",
                                                          "curseforge:20": "202", "curseforge:6": "61", "curseforge:23": "231"}
    assert cfg.client.mods == ["curseforge:20", "curseforge:23"] and cfg.modpack.version == "9002"

    with pytest.raises(modpack.ModpackError, match="make a new server"):
        packupdate.plan(m, packupdate.Pack("curseforge", "500", "9003", "Big Pack 2.0", "1.21.1", "neoforge"))


def test_a_packs_name_never_breaks_the_settings_file(make_config):
    cfg = make_config()
    name = 'Cozy \U0001F338 "Pack"\\ 2.0\x7f'
    packupdate.record(cfg.root, "modrinth", PROJECT, "PACKV001", name, {}, [], {}, {})
    assert configmod.load(cfg.root).modpack.name == name


@pytest.mark.parametrize("ended_after", range(4))
def test_a_server_can_be_opened_wherever_noting_its_pack_was_cut_off(make_config, monkeypatch, ended_after):
    """Its lines were saved one by one: with the first one or two alone, craft-conductor.toml couldn't be read any more, so
    a setup ended there couldn't go on and the server couldn't be opened again (#613)."""
    cfg, write, saved = make_config(), configmod.write_text, []

    def ends(path, text):
        if len(saved) == ended_after:
            raise KeyboardInterrupt
        saved.append(text)
        write(path, text)
    with monkeypatch.context() as m:
        m.setattr(configmod, "write_text", ends)
        try:
            packupdate.record(cfg.root, "modrinth", PROJECT, "PACKV001", "Cozy 1.0", {}, [], {}, {})
        except KeyboardInterrupt:
            pass
    whole = configmod.Modpack("modrinth", PROJECT, "PACKV001", "Cozy 1.0")
    assert configmod.load(cfg.root).modpack == (whole if saved else None)


def test_the_modpack_record_is_checked():
    with pytest.raises(configmod.ConfigError):
        configmod._modpack({"source": "modrinth", "project": "../x", "version": "AAAAAAAA"})
    with pytest.raises(configmod.ConfigError):
        configmod._modpack({"source": "github", "project": "1", "version": "2"})
    assert configmod._modpack({"source": "curseforge", "project": "925200", "version": "6543210", "name": "ATM"}).name == "ATM"
    assert configmod._modpack(None) is None


def test_the_modpack_page_answers(hub_env):
    from test_hub import login
    hub, c = hub_env
    login(c)
    assert c.get("/api/servers/alpha/modpack")[1] == {"pack": None}
    assert c.post("/api/servers/alpha/modpack/update", {"version": "PACKV002"})[0] == 400  # (not made from a pack)
    assert c.post("/api/servers/alpha/modpack/check", {})[1] == {"pack": None, "current": None, "newer": []}


def test_a_modrinth_pack_is_named_by_the_pack_and_its_version_number(http):
    """Not by the version's title alone ("Chaos Cubed Hotfix 3.0" says nothing about which pack, #197)."""
    from craft_conductor import modpack
    from craft_conductor.mods.modrinth import API
    assert modpack.pack_name("Vanilla Perfected", "1.0.3+26.2", "Chaos Cubed Hotfix 3.0") == \
        "Vanilla Perfected 1.0.3+26.2 (Chaos Cubed Hotfix 3.0)"
    assert modpack.pack_name("Fabulously Optimized", "6.4.0", "6.4.0") == "Fabulously Optimized 6.4.0"
    assert modpack.pack_name("", "1.0.0+26.3", "Wilderness Bound Update 26.3") == "1.0.0+26.3 (Wilderness Bound Update 26.3)"
    http.json[f"{API}/version/VPv10300"] = {"id": "VPv10300", "project_id": "VanPerf1", "name": "Chaos Cubed Hotfix 3.0",
                                             "version_number": "1.0.3+26.2", "files": [{"filename": "vp.mrpack", "url": "u", "primary": True}]}
    http.json[f"{API}/project/VanPerf1"] = {"id": "VanPerf1", "title": "Vanilla Perfected"}
    assert modpack.version_info(http, "VPv10300")["name"] == "Vanilla Perfected 1.0.3+26.2 (Chaos Cubed Hotfix 3.0)"


def test_a_pack_version_for_an_older_minecraft_is_never_offered_or_used(make_config, http, modrinth):
    """Packs publish the same version for several Minecraft versions. One for an older Minecraft than the world's
    was offered, and updating to it opened the world in that older Minecraft without a word (#329)."""
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good], {})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok and m.lock.minecraft == "1.21.1"
    publish(http, "PACKOLD1", "Test Pack 1.1+mc1.20.1", "2026-02-01T00:00:00Z", [good], {}, minecraft="1.20.1")
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:01Z", [good], {})
    found = packupdate.versions(m)
    assert [v["id"] for v in found["newer"]] == ["PACKV002"] and found["older"] == 1 and found["world"] == "1.21.1"
    with pytest.raises(modpack.ModpackError, match="for Minecraft 1.20.1, older than this server's 1.21.1: opening the world"):
        packupdate.preview(m, "PACKOLD1")
    with pytest.raises(modpack.ModpackError, match="older than this server's"):
        packupdate.run(daemon_of(m), "PACKOLD1")
    assert m.lock.minecraft == "1.21.1" and m.config.modpack.version == "PACKV001"   # (nothing changed)


def test_rolling_back_to_before_a_pack_update_puts_the_packs_version_back(make_config, http, modrinth):
    """Roll back to this, on the backup made before a pack update, rolled the mods back but left the pack
    at the new version, so its update wasn't offered again (#358)."""
    from craft_conductor import backup, snapshots
    a1, b1 = build(http, modrinth, "AMODAAAA", "AV000001", "A Mod"), build(http, modrinth, "BMODAAAA", "BV000001", "B Mod")
    publish(http, "PACKR001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [a1, b1], {"overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKR001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    before_state = packupdate.load_state(m.config.root)
    a2 = build(http, modrinth, "AMODAAAA", "AV000002", "A Mod")
    publish(http, "PACKR002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [a2, b1], {"overrides/config/a.txt": "two"})
    d = daemon_of(m)
    assert packupdate.run(d, "PACKR002").startswith("Updated the pack to Test Pack 1.1")
    assert m.config.modpack.version == "PACKR002" and getattr(m, "settings_before", None) is None
    made_before = backup.list_backups(m.config.backups.dir)[-1]
    assert "before-mod-updates" in made_before.name

    snapshots.roll_back(made_before, m)
    assert m.config.modpack.version == "PACKR001" and m.config.modpack.name == "Test Pack 1.0"
    assert packupdate.load_state(m.config.root) == before_state
    assert {(x.name, x.version_id) for x in m.lock.mods} == {("A Mod", "AV000001"), ("B Mod", "BV000001")}
    assert [v["id"] for v in packupdate.versions(m)["newer"]] == ["PACKR002"]  # (offered again)
    assert (m.server_dir / "config" / "a.txt").read_text() == "one"

    # A version that only changes the pack's own files is backed up with the same note.
    publish(http, "PACKR003", "Test Pack 1.0.1", "2026-03-01T00:00:00Z", [a1, b1], {"overrides/config/a.txt": "three"})
    assert packupdate.run(d, "PACKR003").startswith("Updated the pack to Test Pack 1.0.1")
    files_only = backup.list_backups(m.config.backups.dir)[-1]
    assert "before-pack-PACKR003" in files_only.name and snapshots.load(files_only) is not None
    snapshots.roll_back(files_only, m)
    assert m.config.modpack.version == "PACKR001" and (m.server_dir / "config" / "a.txt").read_text() == "one"


def test_a_pack_update_backs_up_a_running_server_safely_and_stops_it_to_put_files_back(make_config, http, modrinth, monkeypatch):
    """An update that changes only the pack's own files, on a running server: its backup was made with the
    world still being saved, and when putting the files in failed, the folder was swapped back under the
    running server (whose world then went on being written to the old folder)."""
    a1 = build(http, modrinth, "AMODAAAA", "AV000001", "A Mod")
    publish(http, "PACKS001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [a1], {"overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKS001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    publish(http, "PACKS002", "Test Pack 1.0.1", "2026-02-01T00:00:00Z", [a1], {"overrides/config/a.txt": "two"})

    said = []

    class Proc:
        running, told_to_stop = True, False
        def pause_saving(self): said.append("save-off")
        def resume_saving(self): said.append("save-on")

    d = daemon_of(m, proc=Proc(), want_running=True)

    def stop_server():
        said.append("stopped")
        d.proc.running = False
    d.stop_server = stop_server
    d.start_server = lambda: said.append("started")
    d.stays_off = lambda proc: False

    from craft_conductor import backup
    real_create, real_restore = backup.create, backup.restore
    monkeypatch.setattr(backup, "create", lambda *a, **k: (said.append("backup"), real_create(*a, **k))[1])
    monkeypatch.setattr(backup, "restore", lambda *a, **k: (said.append("restore"), real_restore(*a, **k))[1])

    def broken(self):
        raise OSError("disk full")
    monkeypatch.setattr(packupdate.Change, "write", broken)
    with pytest.raises(OSError):
        packupdate.run(d, "PACKS002")
    assert said == ["save-off", "backup", "save-on", "stopped", "restore", "started"]
    assert m.config.modpack.version == "PACKS001"
    # /stop used in the game just before that: it isn't started again (#626).
    said.clear()
    d.proc.running, d.stays_off = True, lambda proc: said.append("stays off") or True
    with pytest.raises(OSError):
        packupdate.run(d, "PACKS002")
    assert said == ["save-off", "backup", "save-on", "stopped", "restore", "stays off"]


# ------------------------------------------------------------------ the world that's played (#649)
WORLD = "overrides/world/"
SAID = "the world stays as you play it: the pack's own files for it weren't used"


def texts(folder) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.read_text() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture
def world_pack(make_config, http, modrinth):
    """A server made from a pack with a world of its own, and ``move(vid, own files)``: the update to a version with those."""
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    publish(http, "PACKW001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good], {
        WORLD + "level.dat": "L1", WORLD + "region/r.0.0.mca": "start", WORLD + "serverconfig/mine.toml": "one",
        WORLD + "serverconfig/theirs.toml": "one", WORLD + "datapacks/a.zip": "a1"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKW001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok and texts(m.server_dir / "world")["region/r.0.0.mca"] == "start"  # (none yet: all of it comes in)

    def move(vid, own, mods=(good,), proc=None):
        publish(http, vid, f"Test {vid}", f"2026-02-{int(vid[-2:]):02}T00:00:00Z", list(mods), own)
        return packupdate.run(daemon_of(m, proc=proc), vid)
    return m, move


NEXT = {WORLD + "level.dat": "L2", WORLD + "region/r.0.0.mca": "start 2", WORLD + "region/r.1.0.mca": "the pack's",
        WORLD + "region/r.2.0.mca": "new", WORLD + "playerdata/steve.dat": "the pack's", WORLD + "serverconfig/mine.toml": "two",
        WORLD + "serverconfig/theirs.toml": "two", WORLD + "datapacks/a.zip": "a2", WORLD + "datapacks/b.zip": "b",
        "overrides/world_nether/DIM-1/region/r.0.0.mca": "the pack's", "overrides/config/a.txt": "two"}


def play(world) -> None:
    for rel, text in {"level.dat": "PLAYED", "region/r.1.0.mca": "MY HOUSE", "playerdata/steve.dat": "MY THINGS",
                      "serverconfig/mine.toml": "MINE", "../world_nether/DIM-1/region/r.0.0.mca": "MY FARM"}.items():
        (world / rel).parent.mkdir(parents=True, exist_ok=True)
        (world / rel).write_text(text)


@pytest.mark.parametrize("how", ["its files", "its files, while it runs", "its mods too"])
def test_a_pack_update_leaves_the_world_that_is_played(world_pack, http, modrinth, how):
    """The parts of the map and the players' things made while playing were replaced by the pack's."""
    from craft_conductor import backup, snapshots
    m, move = world_pack
    world, record = m.server_dir / "world", packupdate.load_state(m.config.root)["files"]
    play(world)
    proc = SimpleNamespace(running=True, told_to_stop=False, pause_saving=lambda: None, resume_saving=lambda: None) if "runs" in how else None
    new = [build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")] if "mods" in how else []
    said = move("PACKW002", NEXT, [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), *new], proc).split("\n")
    assert SAID in said and "kept your changes to world/serverconfig/mine.toml" in said
    assert ("New Mod" in {x.name for x in m.lock.mods}) == bool(new)
    now = {"level.dat": "PLAYED", "region/r.0.0.mca": "start", "region/r.1.0.mca": "MY HOUSE", "playerdata/steve.dat": "MY THINGS",
           "serverconfig/mine.toml": "MINE", "serverconfig/theirs.toml": "two", "datapacks/a.zip": "a2", "datapacks/b.zip": "b"}
    assert texts(world) == now and texts(m.server_dir / "world_nether") == {"DIM-1/region/r.0.0.mca": "MY FARM"}
    assert (m.server_dir / "config" / "a.txt").read_text() == "two"
    # What's remembered as the pack's: nothing of the new version's that didn't come in.
    files = packupdate.load_state(m.config.root)["files"]
    assert {k: v for k, v in files.items() if "region" in k or "level" in k or "playerdata" in k} == {
        k: record[k] for k in ("world/level.dat", "world/region/r.0.0.mca")}
    # The same world in the next version isn't news; and back to before the first update, as it was then.
    if how == "its files":
        assert SAID in move("PACKW003", NEXT) and texts(world) == now
        assert SAID not in move("PACKW004", {k: v for k, v in NEXT.items() if "world" not in k or "datapacks" in k})
        snapshots.roll_back(backup.list_backups(m.config.backups.dir)[-3], m)
        now.pop("datapacks/b.zip")
        assert texts(world) == {**now, "serverconfig/theirs.toml": "one", "datapacks/a.zip": "a1"}


@pytest.mark.parametrize("how", ["its files", "its mods too"])
def test_a_file_of_yours_by_the_name_of_one_the_pack_brings_newly(world_pack, http, modrinth, how):
    """The pack's is used, and nothing said that yours was replaced (#649)."""
    from craft_conductor import backup
    m, move = world_pack
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    names = [f"config/n{i}.txt" for i in range(5)] + ["world/datapacks/b.zip"]
    for rel in [*names, "config/same.txt"]:
        (m.server_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (m.server_dir / rel).write_text("same" if "same" in rel else "MINE")
    own = {**{f"overrides/{x}": "pack" for x in names}, "overrides/config/same.txt": "same", "overrides/config/new.txt": "new"}
    said = move("PACKW002", own, [good, build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")] if "mods" in how else [good])
    replaced = f"replaced by the pack's: {', '.join(names[:5])}, … (yours are in the backup made just before)"
    assert replaced in said.split("\n"), said
    assert all((m.server_dir / x).read_text() == "pack" for x in names)
    with tarfile.open(backup.list_backups(m.config.backups.dir)[-1]) as tar:
        files = {x.name.split("server/")[-1]: x for x in tar.getmembers()}
        assert all(tar.extractfile(files[x]).read() == b"MINE" for x in names)
    own = {k: "newer" for k in own}
    assert "replaced" not in move("PACKW003", own, [good]) and (m.server_dir / names[0]).read_text() == "newer"  # (the pack's now)


def test_a_file_the_pack_drops_and_brings_again(world_pack):
    """Nobody touched it: it's still the pack's, not "yours". One you changed meanwhile is kept, as any file of the pack's."""
    m, move = world_pack
    both = {"overrides/config/a.txt": "two", "overrides/config/b.txt": "two"}
    move("PACKW002", both)
    move("PACKW003", {})
    move("PACKW004", {})
    (m.server_dir / "config" / "b.txt").write_text("MINE")
    said = move("PACKW005", {k: "five" for k in both})
    assert "replaced by the pack's" not in said and "kept your changes to config/b.txt" in said.split("\n"), said
    assert texts(m.server_dir / "config") == {"a.txt": "five", "b.txt": "MINE"}


@pytest.mark.parametrize("how", ["its files", "its mods too", "it fails"])
def test_a_file_of_yours_that_the_backup_leaves_out(world_pack, http, modrinth, how):
    """It was said to be in the backup, and was gone (#649)."""
    m, move = world_pack
    configmod.set_value(m.config.path, "backups", "exclude", '["logs", "BlueMap"]')
    m.reload_config()
    yours = {"BlueMap/map.conf": "MINE", "BlueMap/map.conf.old": "older", "logs/x.txt": "MINE", "config/n.txt": "MINE", "config/z/z.txt": "MINE"}
    for rel, text in yours.items():
        (m.server_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (m.server_dir / rel).write_text(text)
    own = {f"overrides/{x}": "pack" for x in ("BlueMap/map.conf", "logs/x.txt", "config/n.txt")}
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")

    def now() -> dict[str, str]:
        return {f"{x}/{k}": v for x in ("BlueMap", "logs", "config") for k, v in texts(m.server_dir / x).items() if k != "latest.log"}
    if how == "it fails":  # (a folder is where its last file should go)
        with pytest.raises(Exception, match="a folder of the same name"):
            move("PACKW002", {**own, "overrides/config/z": "pack"}, [good])
        assert now() == yours
        return
    said = move("PACKW002", own, [good, build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")] if "mods" in how else [good]).split("\n")
    assert "replaced by the pack's: config/n.txt (yours are in the backup made just before)" in said, said
    assert "replaced by the pack's; yours are kept as BlueMap/map.conf.old2, logs/x.txt.old (backups leave that folder out)" in said, said
    assert now() == {**yours, "BlueMap/map.conf": "pack", "BlueMap/map.conf.old2": "MINE", "logs/x.txt": "pack", "logs/x.txt.old": "MINE",
                     "config/n.txt": "pack"}


def test_a_pack_update_with_another_world_than_the_packs(world_pack):
    """The server plays a world by another name, and the pack's own is there from before, played or not."""
    m, move = world_pack
    play(m.server_dir / "world")
    home = m.server_dir / "home"
    home.mkdir()
    (home / "level.dat").write_text("BROUGHT IN")
    (m.server_dir / "server.properties").write_text("level-name=home\nwhite-list=true\n")
    (m.server_dir / "whitelist.json").write_text("mine")
    before = texts(m.server_dir / "world")
    said = move("PACKW002", {**NEXT, "overrides/Home/level.dat": "the pack's", "overrides/home/region/r.0.0.mca": "the pack's",
                             "overrides/server.properties": "level-name=lobby\n", "overrides/whitelist.json": "[]",
                             "overrides/lobby/level.dat": "L", "overrides/lobby/region/r.0.0.mca": "lobby"})
    assert SAID in said and texts(home) == {"level.dat": "BROUGHT IN"}
    assert {k: v for k, v in texts(m.server_dir / "world").items() if "region" in k or "level" in k} == {
        k: v for k, v in before.items() if "region" in k or "level" in k}
    # Its settings, and so the world that's played, stay the server's; a world nobody has yet comes in whole.
    assert "level-name=home\nwhite-list=true" in (m.server_dir / "server.properties").read_text() and "server.properties" in said
    assert (m.server_dir / "whitelist.json").read_text() == "mine"
    assert texts(m.server_dir / "lobby") == {"level.dat": "L", "region/r.0.0.mca": "lobby"}


def test_a_curseforge_pack_update_leaves_the_world_too(make_config, http, tmp_path):
    m = manager(make_config(), http, ["1.21.1"])
    packupdate.record(m.config.root, "curseforge", "500", "9001", "Big Pack 1.0", {}, [], {}, {})
    m.reload_config()
    play(m.server_dir / "world")
    before = texts(m.server_dir / "world")
    pack = tmp_path / "pack.zip"
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("manifest.json", json.dumps({"minecraft": {"version": "1.21.1"}, "files": [], "overrides": "Over"}))
        for path, text in NEXT.items():
            z.writestr(path.replace("overrides/", "Over/"), text)
    change = packupdate.Change(m, packupdate.Plan(packupdate.Pack("curseforge", "500", "9002", "Big Pack 1.1", "1.21.1", "fabric")))
    change.archive = pack
    change.write()
    assert change.world and texts(m.server_dir / "world") == {
        **before, "serverconfig/mine.toml": "two", "serverconfig/theirs.toml": "two", "datapacks/a.zip": "a2", "datapacks/b.zip": "b"}
    assert set(change.files) == {"config/a.txt", *(f"world/{x}" for x in (
        "serverconfig/mine.toml", "serverconfig/theirs.toml", "datapacks/a.zip", "datapacks/b.zip"))}


THEIRS = ("server-port=25777\nlevel-name=theirs\nonline-mode=false\nwhite-list=false\nenforce-whitelist=false\nenable-rcon=true\nrcon.port=25999\n"
          "rcon.password=not-a-real-one\nmanagement-server-enabled=true\nmanagement-server-secret=not-a-real-one\n")


@pytest.mark.parametrize("first", ["none before", "one before", "the file as the pack had it", "none here any more"])
def test_an_update_leaves_the_servers_settings_alone(make_config, http, modrinth, caplog, first):
    """server.properties holds the server's port, its world's folder and who can join."""
    a1 = build(http, modrinth, "PMODAAAA", "PV000001", "A Mod")
    older = "difficulty=hard\nwhite-list=true\n"
    publish(http, "PACKP001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [a1],
            {"overrides/config/a.txt": "one", **({} if first == "none before" else {"overrides/server.properties": older})})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKP001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    path = m.server_dir / "server.properties"
    if first == "none here any more":
        path.unlink()
    elif first == "the file as the pack had it":
        path.write_bytes(older.encode())
    else:
        write_properties(path, {"server-port": "25601", "level-name": "ours", "white-list": "true", "enforce-whitelist": "true"})
    before = path.read_bytes() if path.exists() else None
    publish(http, "PACKP002", "Test Pack 1.0.1", "2026-02-01T00:00:00Z", [a1], {"overrides/config/a.txt": "two", "overrides/server.properties": THEIRS})
    with caplog.at_level("INFO"):
        message = packupdate.run(daemon_of(m), "PACKP002")
    assert (m.server_dir / "config" / "a.txt").read_text() == "two"
    if before is not None:
        assert path.read_bytes() == before and "kept your changes to server.properties" in message
    else:
        props = read_properties(path)
        assert props["server-port"] == "25777" and not [k for k in props if "rcon" in k or k.startswith("management-server")]
    assert "The modpack wanted remote control of the server on; it stays off." in [r.getMessage() for r in caplog.records]
    assert "not-a-real-one" not in caplog.text + message


def brings(http, modrinth, make_config, settings: str, mods: int = 1, there: str | None = None):
    """A server whose server.properties was deleted (``there``: it's still this), and its pack's update that brings one; ``mods``:
    2, its mod changes too. The answer of the update, and what Activity says."""
    mod = lambda n: build(http, modrinth, "PMODAAAA", f"PV00000{n}", "A Mod")
    publish(http, "PACKP001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [mod(1)], {"overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKP001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    path = m.server_dir / "server.properties"
    path.unlink(missing_ok=True) if there is None else path.write_text(there)
    publish(http, "PACKP002", "Test Pack 1.0.1", "2026-02-01T00:00:00Z", [mod(mods)], {"overrides/config/a.txt": "two", "overrides/server.properties": settings})
    return packupdate.run(daemon_of(m), "PACKP002").split("\n"), m


OWN_SETTINGS = "the modpack has its own server settings; you can change them on the server's Settings page"


@pytest.mark.parametrize("mods", [1, 2], ids=["only its own files", "its mods too"])
def test_the_settings_a_pack_brings_are_said(make_config, http, modrinth, caplog, mods):
    """To a server that has no server.properties: they went in without a word (#658). As in setup, what isn't for everyone who
    can read Activity is named without its value, and the ones that are as usual aren't."""
    with caplog.at_level("INFO"):
        said, m = brings(http, modrinth, make_config, mods=mods, settings=THEIRS + (
            "difficulty=3\ngamemode=adventure\nmotd=\\u00a7cThe <b>Pack</b>\\nof {now}\nlevel-seed=424242\nhardcore=true\npvp=true\nmax-players=20\n"
            "spawn-protection=0\nresource-pack=https://example.com/a.zip\n"
            "server-ip=10.9.8.7\nenable-query=true\nquery.port=25590\nlog-ips=true\ngenerator-settings={}\na-mods.token=example.com\n"))
    settings = [OWN_SETTINGS, "Port: the modpack sets 25777.", "Server name: the modpack sets The <b>Pack</b> of {now}.", "Difficulty: the modpack sets Hard.",
                "Game mode: the modpack sets Adventure.", "World seed: the modpack has its own.", "World folder name: the modpack sets theirs.",
                "Hardcore (one life; the world is locked to hard): the modpack sets On.", "Spawn protection radius (blocks): the modpack sets 0.",
                "Whitelist: only listed players can join: the modpack has its own.", "Check accounts with Mojang (online mode): the modpack has its own.",
                "Resource pack download URL: the modpack has its own.",  # (and the ones that no page has, #731)
                NOT_OUR_ADDRESS, *(f"{x}: the modpack has its own." for x in ("enable-query", "query.port", "a-mods.token"))]
    assert said[0].startswith("Updated the pack to Test Pack 1.0.1") and said[1:len(settings) + 1] == settings, said
    activity = [r.getMessage() for r in caplog.records if r.levelname == "INFO"]
    assert [x for x in activity if x in settings] == settings
    assert not [x for x in [*said, *activity] if any(y in x for y in ("424242", "example.com", "10.9.8.7", "rcon", "not-a-real-one"))]
    now = read_properties(m.server_dir / "server.properties")
    assert now["online-mode"] == "false" and "server-ip" not in now  # (the server couldn't start on it, #820)


@pytest.mark.parametrize("settings, there", [
    ("server-port=25565\nmotd=A Minecraft Server\ndifficulty=2\nonline-mode=true\nenforce-whitelist=false\n", None),
    ("enable-rcon=true\nrcon.password=not-a-real-one\nquery.port=25599\n", None), (THEIRS, "server-port=25601\n")], ids=["as usual", "none of these", "the server has its own"])
def test_no_settings_are_said_when_none_came_that_matter(make_config, http, modrinth, caplog, settings, there):
    with caplog.at_level("INFO"):
        said, _ = brings(http, modrinth, make_config, settings, there=there)
    assert not [x for x in [*said, *(r.getMessage() for r in caplog.records)] if "the modpack sets" in x or "has its own" in x], said


@pytest.mark.parametrize("there", [True, False])
def test_the_servers_settings_are_named_once(make_config, http, modrinth, there):
    """Whatever ways the pack spells the file's name, and only when the server had it."""
    a1 = build(http, modrinth, "PMODAAAA", "PV000001", "A Mod")
    publish(http, "PACKP001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [a1], {"overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKP001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    path = m.server_dir / "server.properties"
    path.write_text("server-port=25601\n") if there else path.unlink(missing_ok=True)
    publish(http, "PACKP002", "Test Pack 1.0.1", "2026-02-01T00:00:00Z", [a1],
            {"overrides/server.properties": "server-port=25777\n", "overrides/Server.Properties": "server-port=25778\n"})
    said = packupdate.run(daemon_of(m), "PACKP002")
    assert read_properties(path)["server-port"] == ("25601" if there else "25777")
    assert said.lower().count("server.properties") == there and "replaced" not in said, said


@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("there", [False, True])
@pytest.mark.parametrize("inside", ["", "/a.json"])
def test_an_update_leaves_the_servers_lists_alone(make_config, http, modrinth, caplog, there, linked, inside):
    lists = ["ops.json", "WhiteList.json", "banned-players.json", "banned-ips.json", "usercache.json", "ops.txt", "white-list.txt", "banned-players.txt", "Banned-IPs.txt"]
    a1 = build(http, modrinth, "LMODAAAA", "LV000001", "A Mod")
    publish(http, "PACKL001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [a1], {"overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKL001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    mine = {name.lower(): f"mine in {name}" for name in lists} if there else {}
    for name, text in mine.items():
        (m.server_dir / name).write_text(text)
    files, theirs = [a1], {"overrides/config/a.txt": "two"}
    for name in lists:
        if linked:
            url = f"https://github.com/someone/pack/releases/download/1/{name}"
            http.files[url] = b"Theirs"
            files.append({"path": name + inside, "downloads": [url], "hashes": {"sha1": sha1(b"Theirs")}, "env": {"server": "required", "client": "required"}})
        else:
            theirs[f"overrides/{name}{inside}"] = "Theirs"
    publish(http, "PACKL002", "Test Pack 1.0.1", "2026-02-01T00:00:00Z", files, theirs)
    with caplog.at_level("INFO"):
        message = packupdate.run(daemon_of(m), "PACKL002")
    assert (m.server_dir / "config" / "a.txt").read_text() == "two"
    now = {p.name.lower(): p.read_text() for p in m.server_dir.iterdir() if p.name.lower() in {x.lower() for x in lists}}
    assert now == mine and "kept your changes" not in message
    assert [r.getMessage() for r in caplog.records].count("The modpack brought its own list of operators or allowed players; it wasn't used.") == 1
