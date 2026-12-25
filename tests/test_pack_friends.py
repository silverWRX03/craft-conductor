"""What friends get of a Modrinth pack's mods: its players-only ones, and the ones that aren't on Modrinth (#590)."""

import hashlib
import json
import os
import tomllib
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, join, modpack, packupdate, snapshots
from craft_conductor.clientpack import PackBuilder, client_dir
from craft_conductor.mods.modrinth import API as MODRINTH

from test_manager import manager, update
from test_pack_update import build, publish

HUB = "https://github.com/someone/hubmod/releases/download/{0}/hubmod-{0}.jar"


def elsewhere(http, url: str, server: str = "required", client: str = "required", there: bool = True) -> dict:
    """A line of a pack's index for a mod that isn't on Modrinth."""
    data = f"jar at {url}".encode()
    if there:
        http.files[url] = data
    return {"path": f"mods/{url.rsplit('/', 1)[1]}", "downloads": [url], "env": {"server": server, "client": client},
            "hashes": {"sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest()}}


def players_only(http, modrinth, pid: str, vid: str, name: str) -> dict:
    line = build(http, modrinth, pid, vid, name)
    http.json[f"{MODRINTH}/project/{pid}"].update(server_side="unsupported")
    return {**line, "env": {"server": "unsupported", "client": "required"}}


def leaves_modrinth(http, pid: str, vid: str) -> None:
    http.json.pop(f"{MODRINTH}/project/{pid}", None)
    http.json.pop(f"{MODRINTH}/version/{vid}", None)
    http.json[f"{MODRINTH}/projects"] = [p for p in http.json[f"{MODRINTH}/projects"] if p["id"] != pid]


def server(http, make_config, files: list[dict], vid: str = "PACKV001"):
    publish(http, vid, "Test Pack 1.0", "2026-01-01T00:00:00Z", files, {"overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, vid, http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    return m


def move_to(m, http, vid: str, files: list[dict], date: str = "2026-02-01T00:00:00Z") -> str:
    publish(http, vid, f"Test Pack {vid}", date, files, {"overrides/config/a.txt": vid})
    return packupdate.run(SimpleNamespace(m=m, proc=None, want_running=False, last_check=None), vid)


def friends(m) -> dict:
    return PackBuilder(m).build("mc.example.com")


def files(m) -> set[str]:
    return {x["filename"] for x in friends(m)["mods"]}


def by_hand(m) -> dict[str, str]:
    return {x["name"]: x["url"] for x in friends(m)["manual"]}


def on_server(m) -> set[str]:
    return {p.name for p in m.mods_dir.glob("*.jar")}


def test_friends_get_a_packs_players_only_mods_and_the_ones_not_on_modrinth(make_config, http, modrinth, tmp_path):
    good, mini = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), players_only(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map")
    build(http, modrinth, "MINIMAPA", "MINIV002", "Mini Map")  # (newer than the pack's)
    gone, theirs = build(http, modrinth, "GONEMODA", "GONEV001", "Gone Mod"), players_only(http, modrinth, "GONEMINI", "GMINV001", "Gone Mini")
    lost = players_only(http, modrinth, "LOSTMINI", "LMINV001", "Lost Mini")
    for pid, vid in (("GONEMODA", "GONEV001"), ("GONEMINI", "GMINV001"), ("LOSTMINI", "LMINV001")):
        leaves_modrinth(http, pid, vid)
    del http.files[lost["downloads"][0]]  # (one missing file would stop the friend's whole setup)
    m = server(http, make_config, [
        good, mini, gone, theirs, lost, elsewhere(http, HUB.format("1.0")),
        elsewhere(http, "https://gitlab.com/someone/menu/-/raw/main/menu.jar", server="unsupported", there=False),
        elsewhere(http, "https://github.com/someone/x/releases/download/1/serveronly.jar", client="unsupported"),
        elsewhere(http, "https://example.com/other.jar", server="unsupported")])
    assert on_server(m) == {"GoodMod-GOODV001.jar", "GoneMod-GONEV001.jar", "hubmod-1.0.jar", "serveronly.jar"}
    assert m.config.client.mods == ["MINIMAPA"] and m.config.pins["modrinth:MINIMAPA"].version == "MINIV001"

    pack = friends(m)
    assert {x["filename"]: x["side"] for x in pack["mods"]} == {
        "GoodMod-GOODV001.jar": "both", "MiniMap-MINIV001.jar": "client", "GoneMod-GONEV001.jar": "both", "GoneMini-GMINV001.jar": "client"}
    # Not from Modrinth: named with its site and its checksum, to download by hand; the server hands none of it out.
    assert {x["name"]: x["url"] for x in pack["manual"]} == {
        "hubmod-1.0 (github.com)": HUB.format("1.0"), "menu (gitlab.com)": "https://gitlab.com/someone/menu/-/raw/main/menu.jar"}
    assert all(x["sha1"] for x in pack["manual"]) and not any(x.get("local") or "path" in x for x in pack["mods"])
    assert not client_dir(m.config).exists() and pack["problems"] == []

    # A friend's Craft Conductor takes it as it is.
    game = tmp_path / "game"
    j = join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http, say=lambda s: None)
    checked = join.validate_pack(json.loads(json.dumps(pack)))
    j.sync_mods(checked, game)
    assert {p.name for p in (game / "mods").glob("*.jar")} == {x["filename"] for x in pack["mods"]}
    assert len(checked["manual"]) == 2


def test_a_packs_file_you_took_off_or_hand_out_yourself(make_config, http, modrinth):
    m = server(http, make_config, [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), elsewhere(http, HUB.format("1.0"))])
    jar = m.mods_dir / "hubmod-1.0.jar"
    builder = PackBuilder(m)
    names = lambda: [x["name"] for x in builder.build("mc.example.com")["manual"]]  # noqa: E731
    assert names() == ["hubmod-1.0 (github.com)"]
    m.set_jar(jar.name, "disable")  # (the server doesn't run it: friends needn't have it; the download's memory notices)
    assert names() == []
    t = m.mods_dir.stat().st_mtime_ns
    m.set_jar(jar.name, "enable")
    os.utime(m.mods_dir, ns=(t, t))  # (right after: on Windows the folder's time can still be the same)
    assert names() == ["hubmod-1.0 (github.com)"]
    client_dir(m.config).mkdir()  # (added under Players, as #590's workaround was: the server hands that out)
    (client_dir(m.config) / jar.name).write_bytes(jar.read_bytes())
    assert names() == [] and [x["filename"] for x in friends(m)["mods"] if x.get("local")] == [jar.name]

    # The pack's next version has another file: the old one isn't handed out beside it.
    move_to(m, http, "PACKV002", [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), elsewhere(http, HUB.format("1.1"))])
    assert on_server(m) == {"GoodMod-GOODV001.jar", "hubmod-1.1.jar"}
    assert by_hand(m) == {"hubmod-1.1 (github.com)": HUB.format("1.1")}
    assert files(m) == {"GoodMod-GOODV001.jar"}


@pytest.mark.parametrize("before", [False, True], ids=["made now", "made before the fix"])
def test_a_pack_update_keeps_what_friends_get_right(make_config, http, modrinth, before):
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    mini, menu = players_only(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map"), players_only(http, modrinth, "MENUMODA", "MENUV001", "Menu Mod")
    m = server(http, make_config, [good, mini, menu, elsewhere(http, HUB.format("1.0"))])
    if before:  # (the record and settings such a server has)
        path = packupdate.state_path(m.config.root)
        path.write_text(json.dumps({**{k: v for k, v in json.loads(path.read_text()).items() if k != "players"}, "friends": {}}))
        configmod.set_value(m.config.path, "client", "mods", "[]")
        for key in ("modrinth:MINIMAPA", "modrinth:MENUMODA"):
            configmod.set_pin(m.config.path, key, None)
        m.reload_config()
        assert files(m) == {"GoodMod-GOODV001.jar"} and by_hand(m) == {}
    else:
        assert files(m) == {"GoodMod-GOODV001.jar", "MiniMap-MINIV001.jar", "MenuMod-MENUV001.jar"}

    # Next version: one players' mod moved to a new file, the other is a server mod now, and one is new.
    mini2, menu2 = players_only(http, modrinth, "MINIMAPA", "MINIV002", "Mini Map"), build(http, modrinth, "MENUMODA", "MENUV001", "Menu Mod")
    build(http, modrinth, "MENUMODA", "MENUV009", "Menu Mod")
    http.json[f"{MODRINTH}/project/MENUMODA"].update(server_side="required")
    new = players_only(http, modrinth, "NEWMINIA", "NMINV001", "New Mini")
    lines = [good, mini2, menu2, new, elsewhere(http, HUB.format("1.1"))]
    move_to(m, http, "PACKV002", lines)
    assert files(m) == {"GoodMod-GOODV001.jar", "MiniMap-MINIV002.jar", "MenuMod-MENUV001.jar", "NewMini-NMINV001.jar"}
    assert list(by_hand(m).values()) == [HUB.format("1.1")]
    assert on_server(m) == {"GoodMod-GOODV001.jar", "MenuMod-MENUV001.jar", "hubmod-1.1.jar"}
    assert sorted(m.config.client.mods) == ["MINIMAPA", "NEWMINIA"] and m.config.pins["modrinth:MENUMODA"].version == "MENUV001"

    # One you took out of friends' mods stays out; one the pack drops goes.
    configmod.set_value(m.config.path, "client", "mods", '["NEWMINIA"]')
    m.reload_config()
    state = configmod.read_text(m.config.path), packupdate.load_state(m.config.root)
    # An update that fails changes nothing for friends either.
    crash = build(http, modrinth, "CRASHMOD", "CRASHV01", "crash")
    with pytest.raises(modpack.ModpackError, match="rolled back"):
        move_to(m, http, "PACKV003", [good, mini2, crash, elsewhere(http, HUB.format("1.2"))], "2026-03-01T00:00:00Z")
    assert (configmod.read_text(m.config.path), packupdate.load_state(m.config.root)) == state
    assert list(by_hand(m).values()) == [HUB.format("1.1")]
    move_to(m, http, "PACKV004", [good, mini2, menu2], "2026-04-01T00:00:00Z")
    assert m.config.client.mods == [] and files(m) == {"GoodMod-GOODV001.jar", "MenuMod-MENUV001.jar"} and by_hand(m) == {}


def test_a_roll_back_brings_back_what_friends_got(make_config, http, modrinth):
    from craft_conductor import backup
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    m = server(http, make_config, [good, players_only(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map"), elsewhere(http, HUB.format("1.0"))])
    was, record = (files(m), by_hand(m)), packupdate.load_state(m.config.root)
    move_to(m, http, "PACKV002", [build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod"),
                                  players_only(http, modrinth, "MINIMAPA", "MINIV002", "Mini Map"), elsewhere(http, HUB.format("1.1"))])
    assert "MiniMap-MINIV002.jar" in files(m)
    assert set(packupdate.load_state(m.config.root)["players"]) == {"mods/hubmod-1.1.jar"}
    snapshots.roll_back(backup.list_backups(m.config.backups.dir)[-1], m)
    assert (files(m), by_hand(m)) == was
    assert packupdate.load_state(m.config.root) == record  # (all of it, the players' part too)


def test_a_failed_pack_update_puts_back_only_its_own_settings(make_config, http, modrinth, monkeypatch):
    """It put the whole settings file back as it was: what was set while it ran was lost. Your invite links stay as
    they are now."""
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    m = server(http, make_config, [good])
    configmod.set_value(m.config.path, "client", "token", '"' + "a" * 24 + '"')
    configmod.set_value(m.config.path, "client", "enabled", "true")
    m.reload_config()
    before = configmod.read_text(m.config.path)
    apply = m.apply

    def meanwhile(*a, **k):
        for table, key, value in (("client", "token", '"' + "b" * 24 + '"'), ("client", "expires", "2000000000"),
                                  ("server", "memory", '"5G"'), ("backups", "keep", "7"), ("web", "tls_key", '"C:/\\U0001f600.pem"')):
            configmod.set_value(m.config.path, table, key, value)
        return apply(*a, **k)
    monkeypatch.setattr(m, "apply", meanwhile)
    crash = build(http, modrinth, "CRASHMOD", "CRASHV01", "crash")
    with pytest.raises(modpack.ModpackError, match="rolled back"):
        move_to(m, http, "PACKV002", [good, crash, players_only(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map")])
    cfg = m.config
    assert (cfg.client.token, cfg.client.expires, cfg.client.enabled) == ("b" * 24, 2000000000, True)
    now = tomllib.loads(configmod.read_text(cfg.path))
    assert (now["server"]["memory"], now["backups"]["keep"], now["web"]["tls_key"]) == ("5G", 7, "C:/\U0001f600.pem")
    # The pack's own changes are gone, all of them.
    was = tomllib.loads(before)
    assert now["modpack"] == was["modpack"] and now["mods"] == was["mods"] and now["pins"] == was["pins"]
    assert now["server"] == {**was["server"], "memory": "5G"} and now["client"].get("mods", []) == was["client"].get("mods", [])

    # A settings file that can't be read any more: as it was before the update.
    before = configmod.read_text(cfg.path)
    monkeypatch.setattr(m, "apply", lambda *a, **k: cfg.path.write_text("[server\n") and None)
    with pytest.raises(modpack.ModpackError, match="your settings file couldn't be read, so it's as before the update"):  # (#644)
        move_to(m, http, "PACKV004", [good, crash], "2026-02-15T00:00:00Z")
    assert configmod.read_text(cfg.path) == before

    # Stopped while it was still writing its own changes: those don't count as set by you.
    def full(*a):
        raise OSError("No space left on device")
    monkeypatch.setattr(configmod, "toml_string", full)
    with pytest.raises((modpack.ModpackError, OSError)):
        move_to(m, http, "PACKV003", [good], "2026-03-01T00:00:00Z")
    assert tomllib.loads(configmod.read_text(cfg.path)) == tomllib.loads(before)


@pytest.mark.parametrize("when", ["before it was made", "since"])
def test_a_pack_with_a_mod_gone_from_modrinth_can_be_updated_and_keeps_it(make_config, http, modrinth, when):
    """The update said "can't be installed: no Modrinth project named ..." as long as the pack listed the mod."""
    good, gone = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "GONEMODA", "GONEV001", "Gone Mod")
    if when != "since":
        leaves_modrinth(http, "GONEMODA", "GONEV001")
    m = server(http, make_config, [good, gone])
    leaves_modrinth(http, "GONEMODA", "GONEV001")
    good2 = build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")
    managed = {x.key for x in m.lock.mods}

    crash = build(http, modrinth, "CRASHMOD", "CRASHV01", "crash")
    with pytest.raises(modpack.ModpackError, match="rolled back"):  # (put back with the mods it had)
        move_to(m, http, "PACKV002", [good2, gone, crash])
    assert {x.key for x in m.lock.mods} == managed and on_server(m) == {"GoodMod-GOODV001.jar", "GoneMod-GONEV001.jar"}

    publish(http, "PACKV003", "Test Pack 1.3", "2026-03-01T00:00:00Z", [good2, gone], {})
    assert packupdate.preview(m, "PACKV003")["removed"] == []  # (it says so before, too)
    move_to(m, http, "PACKV003", [good2, gone], "2026-03-01T00:00:00Z")
    assert on_server(m) == files(m) == {"GoodMod-GOODV002.jar", "GoneMod-GONEV001.jar"}

    # Its file is gone too: the rest of the update goes on, and says so.
    lost = {**gone, "path": "mods/GoneMod-GONEV002.jar", "downloads": [gone["downloads"][0].replace("GONEV001", "GONEV002")]}
    message = move_to(m, http, "PACKV004", [good, lost], "2026-04-01T00:00:00Z")
    assert "left out, gone from Modrinth: GoneMod-GONEV002.jar" in message.split("\n")
    assert files(m) == {"GoodMod-GOODV001.jar"}


def test_a_gone_mod_you_removed_stays_removed(make_config, http, modrinth):
    good, gone = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "GONEMODA", "GONEV001", "Gone Mod")
    m = server(http, make_config, [good, gone])
    configmod.remove_mod(m.config.path, "modrinth", "GONEMODA")
    m.reload_config()
    assert update(m).ok and on_server(m) == {"GoodMod-GOODV001.jar"}
    leaves_modrinth(http, "GONEMODA", "GONEV001")
    for vid, date in (("PACKV002", "2026-02-01T00:00:00Z"), ("PACKV003", "2026-03-01T00:00:00Z")):
        assert "left out as before: GoneMod-GONEV001" in move_to(m, http, vid, [good, gone], date)
        assert on_server(m) == files(m) == {"GoodMod-GOODV001.jar"}


def test_the_friends_page_links_known_sites_only(tmp_path, http):
    """The links come from the server (and its modpack): the friend's side looks at them again."""
    from craft_conductor.joinui import JoinUI
    from test_friends import pack
    good = ["https://www.curseforge.com/minecraft/mc-mods/x/download/1", "https://github.com/a/b/releases/download/1/x.jar"]
    bad = ["https://evil.example/x.jar", "https://github.com.evil.example/x.jar", "https://www.curseforge.com.evil.example/x",
           "https://github.com@evil.example/x.jar"]
    shown = JoinUI(None, pack=pack(manual=[{"name": f"m{n}", "url": u} for n, u in enumerate(good + bad)]),
                   mc_dir=tmp_path / "mc", prism_dir=tmp_path / "prism", http=http).info()["pack"]["manual"]
    assert [m["url"] for m in shown] == good + [""] * len(bad)
    assert [m["name"] for m in shown] == [f"m{n}" for n in range(6)]  # (still named: Minecraft may ask for it)


def test_only_a_packs_own_sites_are_ever_linked():
    ok = ("https://cdn.modrinth.com/data/a/versions/b/c.jar", HUB.format("1"), "https://raw.githubusercontent.com/a/b/c.jar",
          "https://gitlab.com/a/b.jar")
    assert all(modpack.pack_download(x) for x in ok)
    for x in ("http://github.com/a.jar", "https://github.com.evil.example/a.jar", "https://github.com@evil.example/a.jar",
              "https://github.com:444/a.jar", "https://evil.example/https://github.com/a.jar", "javascript:alert(1)",
              "https://github.com/a b.jar", "https://github.com/a\n.jar", "https://github.com\\@evil.example/", "", None, 5):
        assert not modpack.pack_download(x), x


def test_a_record_from_another_computer_is_checked_again(make_config, http, modrinth):
    m = server(http, make_config, [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")])
    path = packupdate.state_path(m.config.root)
    sha = {"sha1": "a" * 40, "server": False}
    path.write_text(json.dumps({**json.loads(path.read_text()), "players": {
        "mods/a.jar": {**sha, "url": "https://evil.example/a.jar"}, "mods/b.jar": {**sha, "url": "javascript:x"}, "mods/c.jar": "x",
        "mods/..": {**sha, "url": HUB.format("1")}, "mods/d.exe": {**sha, "url": HUB.format("1")},
        "mods/e.jar": {"url": HUB.format("1")}, "mods/f.jar": {**sha, "url": HUB.format("1")}}}))
    assert list(by_hand(m)) == ["f (github.com)"] and files(m) == {"GoodMod-GOODV001.jar"}


def test_make_a_modpack_says_why_a_packs_own_file_stays_out(make_config, http, modrinth):
    """Once each, and not "its author only lets people download it from CurseForge's page"."""
    from craft_conductor import makepack
    from test_make_modpack import versions_answer
    versions_answer(http)
    gone = build(http, modrinth, "GONEMODA", "GONEV001", "Gone Mod")
    leaves_modrinth(http, "GONEMODA", "GONEV001")
    m = server(http, make_config, [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), gone, elsewhere(http, HUB.format("1.0")),
                                   elsewhere(http, "https://gitlab.com/someone/menu/-/raw/main/menu.jar", server="unsupported")])
    left = sorted((x["name"], x["why"]) for x in makepack.contents(m, "mrpack")["left_out"])
    assert left == [(x, "added by hand: not on a mod site") for x in ("GoneMod-GONEV001.jar", "hubmod-1.0.jar", "menu (gitlab.com)")]


def test_the_setup_check_takes_a_packs_players_mods_as_the_packs_own(hub_env, http, modrinth):
    """Its maker checked them: only what was added on top is looked into (as for its server mods)."""
    from test_hub import login
    from test_mod_checks_web import finished
    from test_modcheck import fabric
    from test_pack_load_check import BODY, added_mod, build as jar
    hub, c = hub_env
    login(c)
    mini = jar(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map", fabric("minimap", "1.0", {"nobodyhas": "*"}, "Mini Map"))
    http.json[f"{MODRINTH}/project/MINIMAPA"].update(server_side="unsupported")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z",
            [jar(http, modrinth, "FINEMODA", "FINEV001", "Fine Mod", fabric("finemod", "1.0", {}, "Fine Mod")),
             {**mini, "env": {"server": "unsupported", "client": "required"}}], {})
    added_mod(modrinth)
    result = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "mods": ["added"]})[1])
    assert {p["mod"] for p in result["problems"]} == {"Added"}
    assert mini["downloads"][0] in http.downloads  # (looked into all the same: an added mod may need it)
