import json

import pytest

from craft_conductor.players import (MAX_BROADCAST, MOJANG_PROFILE, PING_SETTLING_SECONDS, PlayerError, Players,
                                     broadcast_text, offline_uuid, ping_state)
from craft_conductor.pinghelper import VANILLA_REASON as NO_PING_REASON   # (what a roster says without a reason)



@pytest.fixture
def server(tmp_path):
    d = tmp_path / "server"
    d.mkdir()
    (d / "server.properties").write_text("online-mode=true\nop-permission-level=3\n")
    return d


def read(server, name):
    return json.loads((server / name).read_text())


def test_offline_uuid_matches_minecraft():
    # The well-known offline-mode UUID for "Notch".
    assert offline_uuid("Notch") == "b50ad385-829d-3141-a216-7e7d7539ba7f"


def test_offline_edits_when_server_stopped(server, http):
    for n in ("steve", "Steve"):  # Mojang's lookup is case-insensitive
        http.json[f"{MOJANG_PROFILE}/{n}"] = {"id": "8667ba71b85a4004af54457a9734eed7", "name": "Steve"}
    (server / "usercache.json").write_text(json.dumps(
        [{"name": "Alex", "uuid": "ec561538-f3fd-461d-aff5-086b22154bce", "expiresOn": "2030-01-01 00:00:00 +0000"}]))
    p = Players(server, http)

    assert "Steve an operator (level 3)" in p.act("op", "steve")  # proper casing from Mojang
    assert read(server, "ops.json") == [{"uuid": "8667ba71-b85a-4004-af54-457a9734eed7", "name": "Steve",
                                         "level": 3, "bypassesPlayerLimit": False}]
    p.act("op", "Steve")  # idempotent
    assert len(read(server, "ops.json")) == 1

    p.act("ban", "Alex", "griefing\nop Alex")  # uuid from usercache; newline can't smuggle a command
    [ban] = read(server, "banned-players.json")
    assert ban["uuid"] == "ec561538-f3fd-461d-aff5-086b22154bce" and ban["reason"] == "griefing op Alex"

    p.act("whitelist-on")
    p.act("whitelist-add", "Alex")
    p.act("ban-ip", "203.0.113.9", "alt accounts")
    s = p.summary({"Steve"})
    assert s["whitelist_enabled"] and [w["name"] for w in s["whitelist"]] == ["Alex"]
    assert [b["ip"] for b in s["ip_bans"]] == ["203.0.113.9"]
    assert s["online"] == ["Steve"] and not s["running"]

    p.act("pardon", "alex")
    p.act("deop", "Steve")
    p.act("pardon-ip", "203.0.113.9")
    p.act("whitelist-off")
    s = p.summary()
    assert s["bans"] == [] and s["ops"] == [] and s["ip_bans"] == [] and not s["whitelist_enabled"]



def test_two_players_added_at_once_are_both_kept(server, http, monkeypatch):
    """With the server stopped, adding a player read the whitelist, asked Mojang, then wrote what it
    had read: two at once (two Allow clicks, the Discord whitelist sync) kept only the last."""
    import threading
    import time
    from craft_conductor import players as pm
    monkeypatch.setattr(pm.Players, "lookup", lambda self, name: (time.sleep(0.2), (pm.offline_uuid(name), name))[1])
    names = [f"Player{i}" for i in range(5)]
    threads = [threading.Thread(target=Players(server, http).act, args=("whitelist-add", n)) for n in names]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert sorted(e["name"] for e in read(server, "whitelist.json")) == names

def test_offline_mode_uses_offline_uuids(server, http):
    (server / "server.properties").write_text("online-mode=false\n")
    Players(server, http).act("op", "Notch")
    assert read(server, "ops.json")[0]["uuid"] == "b50ad385-829d-3141-a216-7e7d7539ba7f"


def test_validation(server, http):
    p = Players(server, http)
    with pytest.raises(PlayerError, match="valid player name"):
        p.act("op", "two words")
    with pytest.raises(PlayerError, match="valid player name"):
        p.act("ban", "x;stop")
    with pytest.raises(PlayerError, match="no Minecraft account"):
        p.act("op", "NoSuchPlayer")  # Mojang lookup 404s
    with pytest.raises(PlayerError, match="only works while the server is running"):
        p.act("kick", "Steve")
    with pytest.raises(PlayerError, match="enter the IP"):
        p.act("ban-ip", "Steve")
    with pytest.raises(PlayerError, match="not an operator"):
        p.act("deop", "Steve")
    with pytest.raises(PlayerError, match="unknown action"):
        p.act("explode", "Steve")


def test_running_server_gets_commands(server, http):
    sent = []
    p = Players(server, http, sent.append)
    p.act("op", "Steve")
    p.act("kick", "Steve", "be nice\r\nstop")
    p.act("ban-ip", "Steve")
    p.act("whitelist-add", "Alex")
    assert sent == ["op Steve", "kick Steve be nice stop", "ban-ip Steve", "whitelist add Alex"]


def test_cli_reports_when_the_server_cant_find_a_player(make_config, monkeypatch, capsys):
    from craft_conductor import cli

    class FakeRcon:
        replies = {"op Notch": "That player does not exist", "op Steve": "Made Steve a server operator"}

        @classmethod
        def from_server_dir(cls, d):
            return cls()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def command(self, c):
            return self.replies[c]

    cfg = make_config([])
    monkeypatch.setattr(cli, "Rcon", FakeRcon)
    monkeypatch.setattr(cli, "running_pid", lambda m: 123)
    assert cli.main(["-C", str(cfg.root), "player", "op", "Notch"]) == 1
    assert "Mojang's lookup service may be busy" in capsys.readouterr().out
    assert cli.main(["-C", str(cfg.root), "player", "op", "Steve"]) == 0
    assert "Made Steve a server operator" in capsys.readouterr().out


def test_a_second_command_cant_be_slipped_in(server, http):
    sent = []
    p = Players(server, http, send=sent.append)
    for action, target in [("ban-ip", "fe80::1%eth0\nop Evil"), ("pardon-ip", "::1%x\rstop"), ("whitelist-add", "Steve\nop Evil")]:
        with pytest.raises(PlayerError):
            p.act(action, target)
    assert sent == []


def test_the_console_takes_one_line_at_a_time(tmp_path):
    import sys
    from craft_conductor.process import ServerProcess
    proc = ServerProcess([sys.executable, "-c", "import sys; sys.stdin.read()"], tmp_path, echo=False)
    proc.start()
    try:
        with pytest.raises(ValueError):
            proc.send("say hi\nop Evil")
        proc.send("say hi")
    finally:
        proc.proc.kill()


# ----------------------------------------------- the Dashboard's Connected Players card
def op_entry(name, level=None):
    entry = {"uuid": offline_uuid(name), "name": name, "bypassesPlayerLimit": False}
    if level is not None:
        entry["level"] = level
    return entry


def test_roster_badges_come_from_ops_json_levels(server, http):
    (server / "server.properties").write_text("max-players=30\nwhite-list=true\n")
    (server / "ops.json").write_text(json.dumps([op_entry("Steve", 4), op_entry("alex", 2), op_entry("Sam"),
                                                  op_entry("Odd", "high"), op_entry("Zero", 0), op_entry("Away", 3)]))
    roster = Players(server, http, lambda c: None).roster({"Steve", "Alex", "Sam", "Odd", "Zero", "Kit"})
    assert roster["max"] == 30 and roster["whitelist_enabled"] and roster["running"]
    by = {p["name"]: p for p in roster["players"]}
    assert [p["name"] for p in roster["players"]] == sorted(by, key=str.lower)  # (alphabetical: rows don't jump)
    assert (by["Steve"]["op"], by["Steve"]["op_level"]) == (True, 4)
    assert (by["Alex"]["op"], by["Alex"]["op_level"]) == (True, 2)   # (ops.json says "alex": names match any case)
    assert by["Sam"]["op_level"] == 4                                  # (no level in the file: Minecraft's default, 4)
    assert (by["Odd"]["op"], by["Odd"]["op_level"]) == (True, None)    # (a level that makes no sense: OP, no number)
    assert by["Zero"]["op_level"] is None
    assert (by["Kit"]["op"], by["Kit"]["op_level"]) == (False, None)   # nobody else gets a role made up
    assert "Away" not in by                                            # (an op who isn't online isn't listed)
    assert set(by["Kit"]) == {"name", "op", "op_level", "ping_ms", "ping_state"}


def test_roster_survives_a_hand_edited_file(server, http):
    """ops.json and whitelist.json are edited by hand now and then: odd entries are skipped, not fatal."""
    (server / "ops.json").write_text(json.dumps([{"name": 5}, "Steve", None, {"name": None}, {"name": "Alex", "level": 3}]))
    (server / "whitelist.json").write_text(json.dumps([{"name": ["x"]}, 7, {"name": ""}, {"name": "Sam"}]))
    r = Players(server, http).roster({"Alex", "Steve"}, whitelist=True)
    assert [(p["name"], p["op_level"]) for p in r["players"]] == [("Alex", 3), ("Steve", None)] and r["whitelist"] == ["Sam"]
    (server / "ops.json").write_text("{not json")
    assert Players(server, http).roster({"Alex"})["players"][0]["op"] is False


BANS = [  # as Minecraft writes banned-players.json: UTF-8, whatever the reason's language
    {"uuid": "ec561538-f3fd-461d-aff5-086b22154bce", "name": "Alex", "created": "2026-10-01 12:00:00 +0000",
     "source": "Server", "expires": "forever", "reason": "破坏建筑"},
    {"uuid": "8667ba71-b85a-4004-af54-457a9734eed7", "name": "Steve", "created": "2026-10-02 12:00:00 +0000",
     "source": "Server", "expires": "forever", "reason": "Ángel's base, АНТИЧИТ"},
]


def test_bans_in_any_language_survive_an_edit(server, http):
    """A ban list with reasons in Chinese, Spanish or Russian is read as it is (on Windows it used to
    come back empty), and banning someone else while the server is stopped keeps every ban."""
    (server / "banned-players.json").write_bytes(json.dumps(BANS, ensure_ascii=False, indent=2).encode("utf-8"))
    (server / "usercache.json").write_text(json.dumps(
        [{"name": "Kit", "uuid": "0f1c7d4e-2b9a-4c31-9a77-2d3c4b5a6f70", "expiresOn": "2030-01-01 00:00:00 +0000"}]))
    p = Players(server, http)
    assert [(b["name"], b["reason"]) for b in p.summary()["bans"]] == [("Alex", "破坏建筑"), ("Steve", "Ángel's base, АНТИЧИТ")]
    p.act("ban", "Kit", "spam")
    saved = json.loads((server / "banned-players.json").read_text(encoding="utf-8"))
    assert [(b["name"], b["reason"]) for b in saved] == [("Alex", "破坏建筑"), ("Steve", "Ángel's base, АНТИЧИТ"), ("Kit", "spam")]
    p.act("pardon", "Alex")
    assert [b["name"] for b in json.loads((server / "banned-players.json").read_text(encoding="utf-8"))] == ["Steve", "Kit"]


def test_a_list_that_cant_be_read_isnt_replaced(server, http):
    """A damaged ops.json (or ban list, or whitelist) isn't treated as empty and overwritten by the
    next change made while the server is stopped: that would wipe every op, ban or name on it."""
    (server / "usercache.json").write_text(json.dumps(
        [{"name": "Kit", "uuid": "0f1c7d4e-2b9a-4c31-9a77-2d3c4b5a6f70", "expiresOn": "2030-01-01 00:00:00 +0000"}]))
    damaged = b'[{"uuid": "ec561538-f3fd-461d-aff5-086b22154bce", "name": "Alex", "level": 4}, {"uuid": '
    for name, action in (("ops.json", "op"), ("banned-players.json", "ban"), ("whitelist.json", "whitelist-add")):
        (server / name).write_bytes(damaged)
        with pytest.raises(PlayerError, match=name):
            Players(server, http).act(action, "Kit")
        assert (server / name).read_bytes() == damaged
    # Odd entries someone typed in by hand are kept as they are, not a reason to fail.
    (server / "ops.json").write_text(json.dumps(["Steve", {"name": None}, {"name": "Alex", "uuid": "x", "level": 4}]))
    Players(server, http).act("deop", "Alex")
    assert read(server, "ops.json") == ["Steve", {"name": None}]


def test_roster_without_files_or_server(server, http):
    roster = Players(server / "nowhere", http).roster(set())
    assert roster == {"running": False, "players": [], "max": 20, "whitelist_enabled": False,
                      "ping": {"available": False, "reason": NO_PING_REASON}}
    (server / "server.properties").write_text("max-players=lots\n")
    assert Players(server, http).roster({"A"})["max"] == 20


def test_ping_is_shown_only_where_there_is_a_source(server, http):
    p = Players(server, http, lambda c: None)
    none = p.roster({"Steve"})   # no source: a dash, and why
    assert none["ping"] == {"available": False, "reason": NO_PING_REASON}
    assert none["players"][0]["ping_ms"] is None and none["players"][0]["ping_state"] is None
    assert "mod or plugin" in NO_PING_REASON

    got = p.roster({"Steve", "Alex", "Kit"}, pings={"steve": 42, "Alex": 150, "Kit": True})
    assert got["ping"] == {"available": True, "reason": ""}
    by = {x["name"]: x for x in got["players"]}
    assert (by["Steve"]["ping_ms"], by["Steve"]["ping_state"]) == (42, "good")
    assert (by["Alex"]["ping_ms"], by["Alex"]["ping_state"]) == (150, "fair")
    assert by["Kit"]["ping_ms"] is None                                # (not a number: no reading)
    waiting = p.roster({"Steve"}, pings={})                            # a source that hasn't read anyone yet
    assert waiting["ping"]["available"] and waiting["players"][0]["ping_ms"] is None
    assert [ping_state(ms) for ms in (0, 99, 100, 199, 200, 900)] == ["good", "good", "fair", "fair", "poor", "poor"]


def test_zero_ms_just_after_joining_is_not_a_reading_yet(server, http):
    """Minecraft says 0 until it has measured a player (its first keep-alive, 15 s after joining): a 0 in
    a player's first PING_SETTLING_SECONDS online is a dash. After that a 0 is real: someone playing on
    the server's own computer (#342)."""
    p = Players(server, http, lambda c: None)
    now = 1_000_000.0
    joined = {"New": now - 5, "Local": now - PING_SETTLING_SECONDS - 1, "Quick": now - 3}
    got = p.roster({"New", "Local", "Quick", "Unknown"}, pings={"New": 0, "Local": 0, "Quick": 35, "Unknown": 0},
                   joined=joined, now=now)
    by = {x["name"]: (x["ping_ms"], x["ping_state"]) for x in got["players"]}
    assert by == {"New": (None, None),          # (just joined: not measured yet)
                  "Local": (0, "good"),         # (on long enough: a real 0, the same computer)
                  "Quick": (35, "good"),        # (measured already: shown at once)
                  "Unknown": (0, "good")}       # (no join time known: taken as it is)
    assert got["ping"]["available"]
    assert 15 < PING_SETTLING_SECONDS <= 30


def test_the_roster_asks_the_server_nothing(server, http):
    sent = []
    p = Players(server, http, sent.append)
    for _ in range(5):
        p.roster({"Steve", "Alex"}, whitelist=True)
    assert sent == []


def test_whitelist_as_the_dashboard_uses_it(server, http):
    """The Dashboard's Whitelist panel makes the same calls as the Players page."""
    (server / "usercache.json").write_text(json.dumps([{"name": "Alex", "uuid": offline_uuid("Alex")},
                                                       {"name": "Sam", "uuid": offline_uuid("Sam")}]))
    p = Players(server, http)
    assert p.roster(set())["whitelist_enabled"] is False and "whitelist" not in p.roster(set())
    p.act("whitelist-on")
    p.act("whitelist-add", "Sam")
    p.act("whitelist-add", "alex")
    r = p.roster(set(), whitelist=True)
    assert r["whitelist_enabled"] and r["whitelist"] == ["Alex", "Sam"]
    p.act("whitelist-remove", "alex")
    p.act("whitelist-off")
    r = p.roster(set(), whitelist=True)
    assert not r["whitelist_enabled"] and r["whitelist"] == ["Sam"]
    with pytest.raises(PlayerError, match="not whitelisted"):
        p.act("whitelist-remove", "Nobody")
    # (running: the server's own commands, and only for names that pass the same check)
    sent = []
    live = Players(server, http, sent.append)
    live.act("whitelist-on"); live.act("whitelist-add", "Alex"); live.act("whitelist-remove", "Alex"); live.act("whitelist-off")
    for bad in ("two words", "Steve\nop Evil", "x" * 17, "", "Steve;stop", "Zoë"):
        for action in ("whitelist-add", "whitelist-remove"):
            with pytest.raises(PlayerError, match="valid player name"):
                live.act(action, bad)
    assert sent == ["whitelist on", "whitelist add Alex", "whitelist remove Alex", "whitelist off"]


def test_a_broadcast_is_one_short_line():
    assert broadcast_text("  Restarting in 5 minutes!  ") == "Restarting in 5 minutes!"
    assert broadcast_text("a\tb") == "a\tb"                       # (a tab is fine, as in the console)
    assert broadcast_text("x" * MAX_BROADCAST) == "x" * MAX_BROADCAST
    for bad, why in [("", "write a message"), ("   ", "write a message"), (None, "write a message"), (5, "write a message"),
                     ("x" * (MAX_BROADCAST + 1), "too long"), ("hi\nop Evil", "one line"), ("hi\rthere", "one line"),
                     ("hi\x00there", "control characters"), ("hi\x1b[31m", "control characters"), ("a\x7fb", "control characters")]:
        with pytest.raises(PlayerError, match=why):
            broadcast_text(bad)


def test_a_running_server_says_when_a_name_does_not_exist(server, http):
    """Whitelisting a name that doesn't exist used to show a success toast: only the console said otherwise."""
    said = {"whitelist add Ghost": ["[12:00:00] [Server thread/INFO]: That player does not exist"],
            "whitelist add Steve": ["[12:00:01] [Server thread/INFO]: Added Steve to the whitelist"],
            "whitelist add Alex": ["[12:00:02] [Server thread/INFO]: Player is already whitelisted"],
            "op Steve": ["[12:00:03] [Server thread/INFO]: Made Steve a server operator"]}
    asked = []

    def ask(command, parse, timeout):
        asked.append(command)
        return parse(said[command]) if command in said else None  # (None: no answer in time)

    p = Players(server, http, lambda c: None, ask)
    with pytest.raises(PlayerError, match="no Minecraft account named 'Ghost'"):
        p.act("whitelist-add", "Ghost")
    assert p.act("whitelist-add", "Steve") == "Added Steve to the whitelist"
    assert p.act("whitelist-add", "Alex") == "Player is already whitelisted"
    assert p.act("op", "Steve") == "Made Steve a server operator"
    assert p.act("deop", "Steve") == "sent: deop Steve"   # (no answer in time: as before)
    assert asked[0] == "whitelist add Ghost"


def test_bedrock_names_on_a_server_with_floodgate(server, http):
    """Floodgate names Bedrock players with a "." and their Xbox gamertag: the Players page
    whitelists them (Floodgate's own command while it runs, Geyser's lookup while it's stopped)
    and lists them like the others (#212)."""
    from craft_conductor.players import GEYSER_XUID, floodgate_prefix
    p = Players(server, http)
    with pytest.raises(PlayerError, match="valid player name"):  # (no Floodgate: not a name at all)
        p.act("whitelist-add", ".SilverWRX03")
    assert floodgate_prefix(server) is None
    (server / "mods").mkdir()
    (server / "mods" / "Floodgate-Fabric-2.2.7.jar").write_bytes(b"PK")
    assert floodgate_prefix(server) == "."  # (before its first start wrote config.yml)
    sent = []
    running = Players(server, http, sent.append)
    running.act("whitelist-add", ".SilverWRX03")
    running.act("whitelist-remove", ".SilverWRX03")
    running.act("kick", ".SilverWRX03")
    assert sent == ["fwhitelist add SilverWRX03", "fwhitelist remove SilverWRX03", "kick .SilverWRX03"]
    # stopped: the XUID from Geyser's lookup makes Floodgate's UUID
    http.json[f"{GEYSER_XUID}/SilverWRX03"] = {"xuid": 2535428654021843}
    stopped = Players(server, http)
    assert "SilverWRX03" in stopped.act("whitelist-add", ".SilverWRX03")
    assert read(server, "whitelist.json") == [{"uuid": "00000000-0000-0000-0009-01f57c46bcd3", "name": ".SilverWRX03"}]
    assert stopped.summary()["bedrock_prefix"] == "."
    with pytest.raises(PlayerError, match="Xbox account"):
        stopped.act("whitelist-add", ".NoSuchTag")
    with pytest.raises(PlayerError, match=r"put \. before their Xbox gamertag"):
        stopped.act("op", "NoSuchPlayer")  # (a Java name Mojang doesn't know: it says how a Bedrock one looks)
    # Floodgate's prefix as its config.yml sets it
    cfg = server / "config" / "floodgate" / "config.yml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('# the prefix\nusername-prefix: "*"\nreplace-spaces: true\n')
    assert floodgate_prefix(server) == "*"
    assert not Players(server, http).valid_name(".SilverWRX03") and Players(server, http).valid_name("*SilverWRX03")


def test_bedrock_players_show_as_online():
    from craft_conductor.process import JOINED, LEFT
    assert JOINED.search("[12:00:01] [Server thread/INFO]: .SilverWRX03 joined the game").group(1) == ".SilverWRX03"
    assert LEFT.search("[12:00:01] [Server thread/INFO]: System chat: .SilverWRX03 left the game").group(1) == ".SilverWRX03"
    assert JOINED.search("[12:00:01] [Server thread/INFO]: Steve joined the game").group(1) == "Steve"
    assert JOINED.search("[12:00:01] [Server thread/INFO]: <Steve> Bob joined the game") is None


LOG = "[12:00:01] [Server thread/INFO]: "


@pytest.mark.parametrize("prefix", ["[12:00:01] [Server thread/INFO]: ", "[12:00:01 INFO]: ", "12:00:01 [Server thread/INFO]: ",
                                    "[12:00:01] [Server thread/INFO] [minecraft/MinecraftServer]: ",
                                    "[26Dec2026 12:00:01.123] [Server thread/INFO] [net.minecraft.server.players.PlayerList/]: "])
@pytest.mark.parametrize("shown", ["Steve", "[Red] Steve", "Steve [AFK]", "Admin | Steve", "\u2605Steve\u2605"])
def test_players_in_a_team_are_counted(prefix, shown):
    """Someone whose name shows with a team's prefix or suffix wasn't counted: a restart that waits for an empty server
    threw them out (#726). Minecraft logs their bare name itself."""
    from craft_conductor.process import JOINED, LEFT
    online = set()

    def line(text):
        if m := JOINED.search(prefix + text):
            online.add(m.group(1))
        elif m := LEFT.search(prefix + text):
            online.discard(m.group(1))
    for address in ("/192.0.2.1:50000", "/[2001:db8:0:0:0:0:0:1]:50000", "IP hidden", "local"):
        line(f"Steve[{address}] logged in with entity id 2589 at (1.27, 110.0, -2.3)")
        line(f"{shown} joined the game")
        assert online == {"Steve"}, address
        line("Steve lost connection: Disconnected")
        line(f"{shown} left the game")
        assert not online


@pytest.mark.parametrize("text", [
    "<Evil> Steve {did}", "<Evil> x]: Steve {did}", "[Not Secure] <Evil> [x]: Steve {did}", "<[Red] Evil> ]: Steve {did}",
    "[Not Secure] [Evil] Steve {did}", "[Evil] Steve {did}", "* Evil Steve {did}", "[x]: Steve {did}", "[x] [y]: Steve {did}",
    "Evil was slain by Steve {did}", "-> [Red] <Evil> Steve {did}", "System chat: <Evil> Steve {did}", "Evil: Steve {did}",
    "System chat: Evil was slain by Steve {did}",
    "<Evil> x]: Steve[/192.0.2.1:5] logged in with entity id 1 at (", "* Evil Steve[/192.0.2.1:5] logged in with entity id 1 at (",
    "Evil was slain by Steve[/192.0.2.1:5] logged in with entity id 1 at (", "System chat: Steve[x] logged in with entity id 1 at (",
    "<Evil> x]: Steve lost connection: x", "* Evil Steve lost connection: x", "System chat: Steve lost connection: x",
    "Steve (/192.0.2.1:56021) lost connection: You are banned from this server."])
def test_what_a_player_writes_is_nobody_joining_or_leaving(text):
    from craft_conductor.process import JOINED, LEFT
    for did in ("joined the game", "left the game"):
        line = LOG + text.format(did=did)
        assert JOINED.search(line) is None and LEFT.search(line) is None, line


def test_a_restart_that_waits_for_an_empty_server_sees_someone_in_a_team(hub_env):
    import time

    from test_hub import login
    from test_web import wait_for
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/server/start")[0] == 200
    wait_for(lambda: d.state == "running" and d.started_at)
    for text in ("Steve[/192.0.2.1:50000] logged in with entity id 7 at (1.5, 64.0, -2.5)", "[Red] Steve joined the game"):
        d._on_line(LOG + text)
    d.m.config.schedule.restart_when_empty = True
    asked = []
    d.submit = lambda what, *a: asked.append(what) or True
    d._restart_owed = time.time() + 5
    d._run_schedules(True)
    assert c.get("/api/servers/alpha/players")[1]["online"] == ["Steve"] and "scheduled restart" not in asked


def test_a_busy_mojang_is_never_no_such_account(server, http):
    """Mojang answering a name lookup with 429 (too many lookups from one network) said "there is no
    Minecraft account named …" (#307). The other lookup is asked; when both are busy it says so."""
    from craft_conductor.http import HttpError
    from craft_conductor.players import MOJANG_PROFILE_2
    busy = lambda url: HttpError(url, 429, "HTTP 429")  # noqa: E731
    http.json[f"{MOJANG_PROFILE}/Steve"] = busy(f"{MOJANG_PROFILE}/Steve")
    http.json[f"{MOJANG_PROFILE_2}/Steve"] = {"id": "8667ba71b85a4004af54457a9734eed7", "name": "Steve"}
    p = Players(server, http)
    assert "Steve" in p.act("whitelist-add", "Steve")   # (stopped server: found through the other lookup)
    assert read(server, "whitelist.json")[0]["uuid"] == "8667ba71-b85a-4004-af54-457a9734eed7"
    http.json[f"{MOJANG_PROFILE}/Alex"] = busy(f"{MOJANG_PROFILE}/Alex")
    http.json[f"{MOJANG_PROFILE_2}/Alex"] = busy(f"{MOJANG_PROFILE_2}/Alex")
    with pytest.raises(PlayerError, match="Mojang is busy right now") as e:
        p.act("whitelist-add", "Alex")
    assert "no Minecraft account" not in str(e.value)
    # A running server's "That player does not exist" while Mojang was busy for it.
    said = ["[12:00:00] [Server thread/INFO]: That player does not exist"]
    running = Players(server, http, lambda c: None, lambda command, parse, timeout: parse(said))
    with pytest.raises(PlayerError, match="the server couldn't find 'Steve': Mojang is busy"):
        running.act("whitelist-add", "Steve")    # (the account is there: Mojang was only busy)
    with pytest.raises(PlayerError, match="Mojang is busy right now"):
        running.act("whitelist-add", "Alex")     # (busy for us too)
    with pytest.raises(PlayerError, match="no Minecraft account named 'Ghost'"):
        running.act("whitelist-add", "Ghost")    # (really not there: 404)
