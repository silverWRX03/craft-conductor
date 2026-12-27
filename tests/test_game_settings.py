"""Settings that Minecraft 1.21.9 made game rules (#725), and the two that do nothing any more since 1.21.2 (#740)."""

import json
import textwrap
import threading
import time

import pytest

from craft_conductor import access, config as configmod, lock as lockmod, setup as setupmod, worldtools
from craft_conductor.properties import read_properties, write_properties

import conftest
from test_access import owner_ready
from test_hub import login
from test_remote import invite
from test_web import wait_for

RULES = {"pvp": "true", "spawn_monsters": "true", "allow_entering_nether_using_portals": "true", "command_blocks_work": "true"}
# As Minecraft 26.3 answers (commands.gamerule.* in its own language file). refuse.txt: rules it says nothing about.
SERVER = textwrap.dedent("""\
    import sys, pathlib, json
    path = pathlib.Path("rules.json")
    rules = json.loads(path.read_text()) if path.exists() else %r
    say = lambda x: print("[12:00:00] [Server thread/INFO]: " + x, flush=True)
    say('Done (0.1s)! For help, type "help"')
    for line in sys.stdin:
        cmd, tell = line.split(), say
        if cmd[:1] == ["Robin"]:  # (an operator in the game: the console has it like this)
            line, cmd, tell = line[6:], cmd[1:], lambda x: say(f"[Robin: {x}]")
        if cmd[:1] == ["stop"]:
            break
        if cmd[:1] != ["gamerule"]:
            continue
        with open("asked.txt", "a") as f:
            f.write(line)
        quiet = pathlib.Path("quiet.txt")
        if quiet.exists() and quiet.read_text() in ("all", cmd[1]):
            continue
        if cmd[1] not in rules:
            say("Incorrect argument for command at position 9: gamerule <--[HERE]")
        elif len(cmd) == 2:
            say(f"Game rule {cmd[1]} is currently set to {rules[cmd[1]]}")
        else:
            was, rules[cmd[1]] = rules[cmd[1]], cmd[2]
            path.write_text(json.dumps(rules))  # (before it says so: a test reads it once it has)
            tell(f"Game rule {cmd[1]} is {'already' if was == cmd[2] else 'now'} set to {cmd[2]}")
""" % RULES)
BASE = "/api/servers/alpha"


@pytest.fixture
def new_minecraft(hub_env):
    """A server of Minecraft 26.3 that runs, with old values in its server.properties."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    folder = d.m.server_dir
    (folder / "fake_server.py").write_text(SERVER)
    write_properties(folder / "server.properties", {"pvp": "false", "spawn-animals": "false"})
    assert c.post(BASE + "/server/start")[0] == 200
    wait_for(lambda: d.state == "running")
    d.m.lock.minecraft = "26.3"
    lockmod.save(d.m.config.root, d.m.lock)
    return d, c, folder


def rules_in(folder):
    path = folder / "rules.json"
    return {**RULES, **(json.loads(path.read_text()) if path.exists() else {})}


def asked(folder):
    path = folder / "asked.txt"
    return path.read_text().splitlines() if path.exists() else []


def test_which_version_has_what():
    names = worldtools.setting_rules
    assert names("1.21.8") == names("1.21.1") == names("1.20") == names("25w34b") == names(None) == {}
    assert names("1.21.9") == names("1.21.10") == names("25w37a") == {
        "allow-nether": "allowEnteringNetherUsingPortals", "pvp": "pvp", "spawn-monsters": "spawnMonsters", "enable-command-block": "commandBlocksEnabled"}
    for version in ("1.21.11", "26.1", "26.3", "26.4-pre-3", "25w44a"):
        assert names(version) == {"allow-nether": "allow_entering_nether_using_portals", "pvp": "pvp",
                                  "spawn-monsters": "spawn_monsters", "enable-command-block": "command_blocks_work"}, version
    assert worldtools.gone_settings("1.21.2") == worldtools.gone_settings("26.3") == ["spawn-animals", "spawn-npcs"]
    assert worldtools.gone_settings("1.21.1") == worldtools.gone_settings(None) == []


def test_the_settings_page_has_what_the_game_uses(new_minecraft):
    d, c, folder = new_minecraft
    s = c.get(BASE + "/settings")[1]
    assert s["properties"]["pvp"] == "true" and s["properties"]["enable-command-block"] == "true"   # (the file says pvp=false)
    assert s["gone_settings"] == ["spawn-animals", "spawn-npcs"] and len(s["game_rules"]) == 4
    for _ in range(3):
        c.get(BASE + "/settings")
    assert len(asked(folder)) == 4          # (each is a line on the console: not asked at every look)
    assert rules_in(folder) == RULES        # nothing in the world changed by looking


def test_an_answer_about_another_rule_is_not_taken(new_minecraft):
    """The Settings page asks for its switches and World tools for theirs at the same moment."""
    d, c, folder = new_minecraft

    class Crossed:
        """The console with somebody else's answers on it, just before ours."""
        line_count = 0
        def ask(self, command, parse, timeout=5):
            return parse(["[Server thread/INFO]: Game rule keep_inventory is currently set to false", "Incorrect argument for command at position 9",
                          *([] if command.startswith("gamerule keep") else [f"Game rule {command.split()[1]} is currently set to true"])])
    assert worldtools.read_settings(Crossed(), "26.3") == dict.fromkeys(worldtools.SETTING_RULES, "true")

    class Ours(Crossed):
        def ask(self, command, parse, timeout=5):
            return parse(["Game rule pvp is currently set to true", f"Game rule {command.split()[1]} is currently set to false"])
    assert {r["value"] for r in worldtools.read_rules(Ours(), "26.3")} == {"false"}
    assert d.proc.ask("gamerule nothing", worldtools._confirmed("pvp"), timeout=0.5) is None


def test_only_what_was_flipped_is_set(new_minecraft):
    d, c, folder = new_minecraft
    r = c.post(BASE + "/settings", {"warn_minutes": [5], "properties": {"view-distance": "8"}})
    assert r[0] == 200 and rules_in(folder) == RULES and not any(len(x.split()) == 3 for x in asked(folder))
    r = c.post(BASE + "/settings", {"properties": {"spawn-monsters": "false", "pvp": "true", "spawn-animals": "true"}})
    assert r[0] == 200 and r[1]["not_set"] == []
    assert rules_in(folder) == {**RULES, "spawn_monsters": "false"}
    assert [x for x in asked(folder) if len(x.split()) == 3] == ["gamerule spawn_monsters false"]
    props = read_properties(folder / "server.properties")
    assert props["pvp"] == "false" and props["spawn-animals"] == "false" and "spawn-monsters" not in props  # (the file: as it was)
    assert c.get(BASE + "/settings")[1]["properties"]["spawn-monsters"] == "false"


def test_a_rule_that_somebody_else_sets_is_seen_at_once(new_minecraft):
    d, c, folder = new_minecraft
    looks = lambda: sum(len(x.split()) == 2 for x in asked(folder))  # noqa: E731
    now = lambda: c.get(BASE + "/settings")[1]["properties"]["pvp"]  # noqa: E731
    assert now() == "true"
    for who, value in (("", "false"), ("Robin ", "true"), ("Robin ", "false")):     # (on the Console page, and in the game)
        d.proc.ask(f"{who}gamerule pvp {value}", worldtools._confirmed("pvp"), timeout=10)
        assert now() == value
    assert c.post(BASE + "/settings", {"properties": {"pvp": "true"}})[1]["not_set"] == [] and rules_in(folder)["pvp"] == "true"
    before = looks()
    assert now() == "true"
    d.proc.ask("gamerule spawn_monsters true", worldtools._confirmed("spawn_monsters"), timeout=10)
    assert now() == "true" and looks() == before        # (our own flip, and one that changes nothing: not asked again)


def test_an_answer_from_before_somebody_set_the_rule_is_not_kept(new_minecraft, monkeypatch):
    """World tools sets it at the moment that Settings is asking."""
    d, c, folder = new_minecraft
    ask = d.proc.ask

    def crossed(command, parse, timeout=5):
        got = ask(command, parse, timeout)
        if command == "gamerule pvp":
            monkeypatch.setattr(d.proc, "ask", ask)
            worldtools.set_rule(d.proc, "pvp", "false")
            wait_for(lambda: rules_in(folder)["pvp"] == "false" and any("now set to false" in x for x in d.proc.tail()))
        return got
    monkeypatch.setattr(d.proc, "ask", crossed)
    c.get(BASE + "/settings")
    assert c.get(BASE + "/settings")[1]["properties"]["pvp"] == "false"
    assert c.post(BASE + "/settings", {"properties": {"pvp": "true"}})[1]["not_set"] == [] and rules_in(folder)["pvp"] == "true"


def test_a_rule_set_between_the_rights_check_and_the_save(new_minecraft, hub_env, monkeypatch):
    """A Manager sends command blocks as they are, and an operator turns them off just then: not turned on by the Manager."""
    d, c, folder = new_minecraft
    owner_ready(hub_env[0], c)
    m, _ = invite(hub_env[0], c, "Robin", {"alpha": sorted(access.PRESETS["manager"])})
    assert m.post(BASE + "/settings", {"properties": {}, "__seen": {}})[0] == 403      # (not the page's say-so)
    needs = access.body_needs

    def then_off(path, body, current=None):
        out = needs(path, body, current)
        d.proc.ask("Robin gamerule command_blocks_work false", worldtools._confirmed("command_blocks_work"), timeout=10)
        return out
    monkeypatch.setattr(access, "body_needs", then_off)
    s, r = m.post(BASE + "/settings", {"properties": {"enable-command-block": "true", "pvp": "false"}})[:2]
    assert s == 200 and r["not_set"] == ["enable-command-block"] and worldtools.NOT_KNOWN == (None, {}, 0)
    assert rules_in(folder) == {**RULES, "command_blocks_work": "false", "pvp": "false"}


def test_a_flip_the_game_does_not_confirm_is_said(new_minecraft):
    d, c, folder = new_minecraft
    assert c.get(BASE + "/settings")[1]["properties"]["pvp"] == "true"
    (folder / "quiet.txt").write_text("spawn_monsters")
    r = c.post(BASE + "/settings", {"properties": {"spawn-monsters": "false", "pvp": "false", "view-distance": "9"}})
    assert r[0] == 200 and r[1]["not_set"] == ["spawn-monsters"]
    assert rules_in(folder) == {**RULES, "pvp": "false"} and read_properties(folder / "server.properties")["view-distance"] == "9"


def test_command_blocks_need_their_permission_here_too(new_minecraft, hub_env):
    d, c, folder = new_minecraft
    owner_ready(hub_env[0], c)
    m, _ = invite(hub_env[0], c, "Robin", {"alpha": sorted(access.PRESETS["manager"])})
    assert "players.op" not in access.PRESETS["manager"]
    assert m.post(BASE + "/settings", {"properties": {"enable-command-block": "false"}})[0] == 403
    assert m.post(BASE + "/settings", {"properties": {"enable-command-block": "true", "pvp": "false"}})[0] == 200   # (that one as it is)
    assert rules_in(folder) == {**RULES, "pvp": "false"}
    (folder / "quiet.txt").write_text("all")
    d.proc.setting_rules = worldtools.NOT_KNOWN  # (what it is isn't known: not a way around it)
    for value in ("true", "false"):
        assert m.post(BASE + "/settings", {"properties": {"enable-command-block": value}})[0] == 403


def test_a_game_that_does_not_answer_or_is_off(new_minecraft):
    d, c, folder = new_minecraft
    (folder / "quiet.txt").write_text("all")
    began = time.monotonic()
    s = c.get(BASE + "/settings")[1]
    assert not set(s["game_rules"]) & set(s["properties"]) and "view-distance" in s["properties"]   # not known, and not the file's
    c.get(BASE + "/settings")
    assert len(asked(folder)) == 1 and time.monotonic() - began < 30 and s["game_runs"]
    assert c.post(BASE + "/server/stop")[0] == 200
    wait_for(lambda: d.state == "stopped")
    assert "pvp" not in c.get(BASE + "/settings")[1]["properties"]
    status, r = c.post(BASE + "/settings", {"memory": "3G", "properties": {"pvp": "false"}})[:2]
    assert status == 409 and "start the server first" in r["error"]
    assert c.get(BASE + "/settings")[1]["memory"] != "3G"      # all of it or nothing
    assert c.post(BASE + "/settings", {"properties": {"view-distance": "7"}})[0] == 200


def test_an_older_minecraft_is_as_it_was(hub_env):
    hub, c = hub_env
    login(c)
    s = c.get(BASE + "/settings")[1]
    assert s["game_rules"] == s["gone_settings"] == [] and s["properties"]["pvp"] == "true"
    assert c.post(BASE + "/settings", {"properties": {"pvp": "false", "spawn-animals": "false"}})[0] == 200
    props = read_properties(hub.get("alpha").m.server_dir / "server.properties")
    assert props["pvp"] == "false" and props["spawn-animals"] == "false"


def test_a_new_server_gets_what_was_chosen_for_it_once(new_minecraft):
    d, c, folder = new_minecraft
    state = d.m.config.state_dir
    assert c.post(BASE + "/server/stop")[0] == 200         # (the note is there before a start, as setup writes it)
    wait_for(lambda: d.state == "stopped")
    worldtools.note_first(state, {"pvp": "false", "spawn-monsters": "true", "enable-command-block": "false", "view-distance": "4"})
    assert json.loads((state / worldtools.FIRST_RULES).read_text()) == {"pvp": "false"}     # (not what's as usual)
    worldtools.first_rules(d.proc, d.m, wait=0.1)
    assert worldtools.first_waiting(state)                     # that start failed: it's for the next
    assert c.post(BASE + "/server/start")[0] == 200
    wait_for(lambda: d.state == "running" and not worldtools.first_waiting(state))
    assert rules_in(folder) == {**RULES, "pvp": "false"}
    worldtools.first_rules(d.proc, d.m, wait=0.1)              # (nothing left to do)
    assert sum(x == "gamerule pvp false" for x in asked(folder)) == 1


def test_somebodys_newer_choice_wins(new_minecraft):
    d, c, folder = new_minecraft
    state = d.m.config.state_dir
    d.proc.ask("gamerule pvp false", worldtools._confirmed("pvp"), timeout=10)
    d.proc.ask("gamerule pvp true", worldtools._confirmed("pvp"), timeout=10)
    worldtools.note_first(state, {"pvp": "false"})
    worldtools.first_rules(d.proc, d.m, wait=0.1)
    assert rules_in(folder)["pvp"] == "true" and not worldtools.first_waiting(state)


def test_what_was_set_is_off_the_note_at_once(new_minecraft):
    """One of the choices stays unconfirmed: the next start doesn't set the others again, changed since or not."""
    d, c, folder = new_minecraft
    state = d.m.config.state_dir
    left = lambda: json.loads((state / worldtools.FIRST_RULES).read_text() or "{}")  # noqa: E731
    assert c.post(BASE + "/server/stop")[0] == 200
    wait_for(lambda: d.state == "stopped")
    worldtools.note_first(state, {"pvp": "false", "spawn-monsters": "false"})
    (folder / "quiet.txt").write_text("spawn_monsters")
    assert c.post(BASE + "/server/start")[0] == 200
    wait_for(lambda: d.state == "running" and left() == {"spawn-monsters": "false"})
    d.proc.ask("Robin gamerule pvp true", worldtools._confirmed("pvp"), timeout=10)
    assert c.post(BASE + "/server/stop")[0] == 200
    wait_for(lambda: d.state == "stopped")
    (folder / "quiet.txt").unlink()
    assert c.post(BASE + "/server/start")[0] == 200
    wait_for(lambda: d.state == "running" and not worldtools.first_waiting(state))
    assert rules_in(folder) == {**RULES, "spawn_monsters": "false"}


def test_what_somebody_set_meanwhile_is_off_the_note_at_once(new_minecraft):
    d, c, folder = new_minecraft
    state = d.m.config.state_dir
    (folder / "quiet.txt").write_text("pvp")
    worldtools._write_first(state, {"pvp": "false"})
    threading.Thread(target=worldtools.first_rules, args=(d.proc, d.m, 60), daemon=True).start()
    wait_for(lambda: "gamerule pvp false" in asked(folder))
    time.sleep(4)                                               # (not confirmed: it waits a minute now)
    assert worldtools.first_waiting(state)
    (folder / "quiet.txt").unlink()
    d.proc.ask("Robin gamerule pvp true", worldtools._confirmed("pvp"), timeout=10)
    wait_for(lambda: not worldtools.first_waiting(state), timeout=10)
    assert rules_in(folder)["pvp"] == "true"


def test_setup_notes_the_persons_and_the_packs_choices(hub_env, monkeypatch):
    hub, c = hub_env
    d = hub.get("alpha")
    noted = lambda: json.loads((d.m.config.state_dir / worldtools.FIRST_RULES).read_text()) if worldtools.first_waiting(d.m.config.state_dir) else {}
    monkeypatch.setattr(setupmod, "configure", lambda root, spec: write_properties(d.m.server_dir / "server.properties", {"pvp": "true", **spec.properties}))
    monkeypatch.setattr(setupmod, "bring_in", lambda server_dir, spec: None)
    # The modpack's file goes in after what was chosen, and turns the Nether off:
    monkeypatch.setattr(setupmod, "whitelist_as_chosen", lambda server_dir, spec: write_properties(server_dir / "server.properties", {"allow-nether": "false"}))
    monkeypatch.setattr(d, "check_only", lambda: (_ for _ in ()).throw(RuntimeError("far enough")))
    spec = setupmod.SetupSpec(properties={"pvp": "false"})
    with pytest.raises(RuntimeError, match="far enough"):
        d._run_setup(spec)
    assert noted() == {"pvp": "false", "allow-nether": "false"}
    spec.world_source = "a world of one's own"
    with pytest.raises(RuntimeError, match="far enough"):
        d._run_setup(spec)
    assert noted() == {"pvp": "false"}                          # only what the person picked
    spec.properties = {}
    with pytest.raises(RuntimeError, match="far enough"):
        d._run_setup(spec)
    assert noted() == {}


# As real Minecraft does: from 1.21.9 on it takes the four out of server.properties, and has its rules all on.
CROSSES = textwrap.dedent("""\
    import pathlib, sys
    props = pathlib.Path("server.properties")
    if pathlib.Path("runtime-1.21.11.txt").exists():
        if pathlib.Path("bad.txt").exists():
            print("this Minecraft doesn't start", flush=True)
            sys.exit(1)
        gone = ("allow-nether", "pvp", "spawn-monsters", "enable-command-block")
        props.write_text("".join(x + "\\n" for x in props.read_text().splitlines() if x.split("=")[0] not in gone))
""") + SERVER


@pytest.fixture
def old_minecraft(hub_env, monkeypatch):
    """A server of Minecraft 1.21.1 that runs, with PvP and monsters off; it says nothing about command blocks. 1.21.11 is out."""
    monkeypatch.setattr(conftest, "FAKE_SERVER", CROSSES)
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    folder, toml = d.m.server_dir, d.m.config.path
    (folder / "fake_server.py").write_text(CROSSES)
    write_properties(folder / "server.properties", {"pvp": "false", "spawn-monsters": "false", "allow-nether": "true"})
    for table, key, value in (("server", "minecraft", '"latest"'), ("updates", "strategy", '"latest"'), ("updates", "auto_upgrade", "true")):
        configmod.set_value(toml, table, key, value)
    d.m.reload_config()
    assert c.post(BASE + "/server/start")[0] == 200
    wait_for(lambda: d.state == "running" and d.job is None)
    d.m.mojang.set_releases(["1.21.1", "1.21.11"])
    return d, c, folder


KEPT = {**RULES, "pvp": "false", "spawn_monsters": "false", "command_blocks_work": "false"}


def settled(d, c, minecraft, path=None, **body):
    """Do this, and wait until the server has this Minecraft and nothing of the settings is left to do."""
    d.last_job = None
    if path:
        assert c.post(BASE + path, body)[0] == 200
        wait_for(lambda: d.last_job is not None)
    wait_for(lambda: d.job is None and d.m.lock.minecraft == minecraft, timeout=60)
    if d.state == "running":
        wait_for(lambda: not worldtools.first_waiting(d.m.config.state_dir), timeout=30)


@pytest.mark.parametrize("way", ["Update", "at a start", "by itself"])
def test_an_update_keeps_what_was_off(old_minecraft, way):
    """From a Minecraft that reads them in server.properties to one that has them as game rules (#759)."""
    d, c, folder = old_minecraft
    if way == "by itself":
        d.next_check = 0
        settled(d, c, "1.21.11")
    else:
        if way == "at a start":
            settled(d, c, "1.21.1", "/server/stop")
        settled(d, c, "1.21.11", "/updates/apply" if way == "Update" else "/server/start")
    assert d.state == "running" and rules_in(folder) == KEPT
    # What somebody changes in the game since stays, also after a restart:
    d.proc.ask("Robin gamerule pvp true", worldtools._confirmed("pvp"), timeout=10)
    settled(d, c, "1.21.11", "/server/restart")
    time.sleep(0.5)
    assert d.state == "running" and rules_in(folder) == {**KEPT, "pvp": "true"}


def test_an_update_that_failed_and_one_that_was_rolled_back(old_minecraft):
    """Each update notes what's off then: what was noted for an earlier one doesn't count (#759)."""
    d, c, folder = old_minecraft
    (folder / "bad.txt").write_text("")
    settled(d, c, "1.21.1", "/updates/apply")
    assert not d.last_job["ok"] and d.state == "running" and rules_in(folder) == RULES
    assert read_properties(folder / "server.properties")["pvp"] == "false"       # (the old Minecraft reads it there)
    settled(d, c, "1.21.1", "/server/stop")
    (folder / "bad.txt").unlink()
    write_properties(folder / "server.properties", {"pvp": "true"})
    settled(d, c, "1.21.11", "/updates/apply")                                   # (off, so it's only tried and stopped again)
    assert d.state == "stopped" and worldtools.first_waiting(d.m.config.state_dir)
    settled(d, c, "1.21.11", "/server/start")
    assert rules_in(folder) == {**KEPT, "pvp": "true"}

    settled(d, c, "1.21.11", "/server/stop")
    newest = c.get(BASE + "/backups")[1]["backups"][0]["name"]
    settled(d, c, "1.21.1", "/backups/restore", name=newest)
    write_properties(folder / "server.properties", {"pvp": "false"})
    settled(d, c, "1.21.11", "/updates/apply")
    settled(d, c, "1.21.11", "/server/start")
    assert d.state == "running" and rules_in(folder) == KEPT


def test_a_modpacks_own_settings_count(old_minecraft):
    """A modpack's update brings its own server.properties: what that says holds in the game (#759)."""
    d, c, folder = old_minecraft
    settled(d, c, "1.21.1", "/server/stop")
    decision, _ = d.m.check()
    brings = lambda: write_properties(folder / "server.properties", {"pvp": "true", "allow-nether": "false"})  # noqa: E731
    assert d.m.apply(decision.plan, prepare=brings).ok
    settled(d, c, "1.21.11", "/server/start")
    assert rules_in(folder) == {**KEPT, "pvp": "true", "allow_entering_nether_using_portals": "false"}


def test_which_updates_note_what_was_off(tmp_path):
    state, folder = tmp_path / "state", tmp_path / "server"
    folder.mkdir()

    def noted(before, after, **props):
        write_properties(folder / "server.properties", {k.replace("_", "-"): v for k, v in props.items()})
        worldtools.note_update(state, folder, before, after)
        return worldtools._first_note(state)
    assert noted("1.21.8", "1.21.9", pvp="true") == {"enable-command-block": "false"}
    assert noted("1.21.9", "26.3", pvp="false") == {"enable-command-block": "false"}  # (long there: nothing new is noted)
    assert noted("1.20.1", "26.3", pvp="FALSE", allow_nether="false", spawn_monsters="false", enable_command_block="false") == \
        dict.fromkeys(worldtools.SETTING_RULES, "false")
    assert noted("1.21.1", "26.3", pvp="true", allow_nether="true", spawn_monsters="true", enable_command_block="true") == {}
    assert noted(None, "26.3", pvp="false") == noted("1.20.1", "1.21.8", pvp="false") == {}
