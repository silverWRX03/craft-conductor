"""Whitelist through Discord: the websocket, the /whitelist command and what it answers."""

import json
import socket
import struct
import threading

import pytest

from craft_conductor import discordbot
from craft_conductor.discordbot import WebSocket, WhitelistBot, command_definition

GUILD = "123456789012345678"
ROLE = "223456789012345678"


def server_frame(payload: bytes, opcode=1, fin=True) -> bytes:
    """A frame as a server sends it (not masked)."""
    n = len(payload)
    head = bytes([(0x80 if fin else 0) | opcode])
    head += bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)
    return head + payload


def unmask(frame: bytes) -> tuple[int, bytes]:
    n, i = frame[1] & 0x7F, 2
    if n == 126:
        n, i = struct.unpack(">H", frame[2:4])[0], 4
    mask = frame[i:i + 4]
    return frame[0] & 0x0F, bytes(b ^ mask[k % 4] for k, b in enumerate(frame[i + 4:i + 4 + n]))


def test_websocket_frames():
    a, b = socket.socketpair()
    b.settimeout(10)  # (a mistake here fails the test rather than hanging it)
    ws = WebSocket(a)
    ws.send_json({"op": 1, "d": None})
    op, data = unmask(b.recv(1000))
    assert op == 1 and json.loads(data) == {"op": 1, "d": None}
    big = json.dumps({"x": "y" * 30000}).encode()
    b.sendall(server_frame(b'{"op":10,') + server_frame(b"x", 9))  # a message, then a ping
    # (from another thread: a socket pair's buffer is small on macOS, so a big write waits for the reader)
    writer = threading.Thread(target=b.sendall, args=(server_frame(big[:10], 1, fin=False) + server_frame(big[10:], 0),))
    writer.start()
    got = []
    for _ in range(20):
        got += ws.poll(0.2)
        if len(got) == 2:
            break
    writer.join(5)
    assert got[0] == '{"op":10,' and json.loads(got[1]) == {"x": "y" * 30000}
    op, data = unmask(b.recv(1000))
    assert op == 10 and data == b"x"  # the ping was answered
    b.sendall(server_frame(struct.pack(">H", 4004) + b"bad token", 8))
    with pytest.raises(discordbot.GatewayError) as e:
        ws.poll(0.5)
    assert e.value.code == 4004
    a.close()
    b.close()


def test_the_command_lists_servers_only_when_there_are_several():
    one = command_definition([{"id": "alpha", "name": "Alpha"}])
    assert one["name"] == "whitelist" and [o["name"] for o in one["options"]] == ["name"]
    two = command_definition([{"id": "alpha", "name": "Alpha"}, {"id": "beta", "name": "Beta"}])
    assert two["options"][1]["choices"] == [{"name": "Alpha", "value": "alpha"}, {"name": "Beta", "value": "beta"}]


class FakeHub:
    def __init__(self, servers):
        self.servers = servers
        self.asked, self.allowed = [], []
        self.left: set[str] = set()  # (servers whose Minecraft was left running from before)
        self.http = None

    def left_running(self, sid):
        return sid in self.left

    def summary_for_discord(self):
        return self.servers

    def add_join_request(self, sid, name, ip):
        self.asked.append((sid, name, ip))
        return "asked"

    def whitelist_from_discord(self, sid, name, who):
        self.allowed.append((sid, name, who))
        return f"added {name} to the whitelist"


def interaction(name, server=None, roles=()):
    options = [{"name": "name", "type": 3, "value": name}] + ([{"name": "server", "type": 3, "value": server}] if server else [])
    return {"type": 2, "guild_id": GUILD, "data": {"name": "whitelist", "options": options},
            "member": {"roles": list(roles), "user": {"id": "42", "username": "steve_discord"}}}


def test_asking_goes_to_the_players_page():
    hub = FakeHub([{"id": "alpha", "name": "Alpha"}])
    bot = WhitelistBot(hub, "x" * 60, {"mode": "ask"})
    assert "will let Steve in" in bot.handle(interaction("Steve"))
    assert hub.asked == [("alpha", "Steve", "discord:42")] and not hub.allowed
    assert "isn't a Minecraft name" in bot.handle(interaction("no spaces allowed"))
    assert "direct message" in bot.handle({**interaction("Steve"), "guild_id": None})


def test_letting_in_and_the_role():
    hub = FakeHub([{"id": "alpha", "name": "Alpha"}, {"id": "beta", "name": "Beta"}])
    bot = WhitelistBot(hub, "x" * 60, {"mode": "allow", "role": ROLE})
    assert "Pick which" in bot.handle(interaction("Steve"))
    assert "can join Beta now" in bot.handle(interaction("Steve", "beta", roles=[ROLE]))
    assert hub.allowed == [("beta", "Steve", "steve_discord")]
    bot.handle(interaction("Alex", "beta", roles=[]))  # without the role: asked for instead
    assert hub.asked == [("beta", "Alex", "discord:42")]
    # A Minecraft left running from before can't be told who may join: the owner is asked (#609).
    hub.left.add("beta")
    assert "will let Zoe in" in bot.handle(interaction("Zoe", "beta", roles=[ROLE]))
    assert len(hub.allowed) == 1 and hub.asked[-1] == ("beta", "Zoe", "discord:42")


def test_letting_in_while_the_server_starts(hub_env, http, monkeypatch):
    """Minecraft reads the whitelist early in its start, so a friend let in just then couldn't join, and was
    told they could (#597). They're told to try again, and a request that's waiting stays."""
    from craft_conductor.daemon import Daemon
    from craft_conductor.players import MOJANG_PROFILE, PlayerError
    from test_hub import login
    hub, c = hub_env
    login(c)
    http.json[f"{MOJANG_PROFILE}/Steve"] = {"id": "0" * 32, "name": "Steve"}
    whitelist = hub.get("alpha").m.server_dir / "whitelist.json"
    hub.add_join_request("alpha", "Steve", "203.0.113.5")
    bot = WhitelistBot(hub, "x" * 60, {"mode": "allow"})
    with monkeypatch.context() as patch:
        patch.setattr(Daemon, "state", property(lambda self: "starting"))
        assert bot.handle(interaction("Steve", "alpha")) == "Steve wasn't let in: the server is starting; try again in a moment"
    assert [r["name"] for r in hub.join_requests["alpha"]] == ["Steve"] and not whitelist.exists()
    # Nor is any other refusal said as "can join now".
    def refuse(*_):
        raise PlayerError("there is no Minecraft account named 'Steve'")
    with monkeypatch.context() as patch:
        patch.setattr("craft_conductor.players.Players.act", refuse)
        assert bot.handle(interaction("Steve", "alpha")) == "Steve wasn't let in: there is no Minecraft account named 'Steve'"
    assert [r["name"] for r in hub.join_requests["alpha"]] == ["Steve"]


def test_allowing_a_request_while_the_server_starts(hub_env, http, monkeypatch):
    """Allow on the Players page, just then: the same (#597). Ignore changes nothing on the server, so it works."""
    from craft_conductor.daemon import Daemon
    from craft_conductor.players import MOJANG_PROFILE
    from test_hub import login
    hub, c = hub_env
    login(c)
    http.json[f"{MOJANG_PROFILE}/Steve"] = {"id": "0" * 32, "name": "Steve"}
    whitelist = hub.get("alpha").m.server_dir / "whitelist.json"
    for name in ("Steve", "Alex"):
        hub.add_join_request("alpha", name, "203.0.113.5")

    def answer(name, allow):
        code, body, _ = c.post("/api/servers/alpha/join-requests/answer", {"name": name, "allow": allow})
        return code, body
    for state, job in (("starting", None), ("stopped", {"name": "start"})):
        with monkeypatch.context() as patch:
            patch.setattr(Daemon, "state", property(lambda self: state))
            patch.setattr(hub.get("alpha"), "job", job)
            code, body = answer("Steve", True)
            assert code == 409 and "the server is starting; try again in a moment" in json.dumps(body), (state, code, body)
            assert "Steve" in [r["name"] for r in hub.join_requests["alpha"]] and not whitelist.exists()
            assert answer("Alex", False)[0] == 200
    assert [r["name"] for r in hub.join_requests["alpha"]] == ["Steve"]
    assert answer("Steve", True)[0] == 200  # (once it isn't starting any more)
    assert hub.join_requests["alpha"] == [] and "Steve" in whitelist.read_text(encoding="utf-8")


def test_turning_it_on_needs_a_bot(hub_env):
    from test_hub import login
    hub, c = hub_env
    login(c)
    status, r, _ = c.post("/api/hub/discord/whitelist", {"enabled": True, "mode": "ask"})
    assert status == 400
    with pytest.raises(ValueError):
        discordbot.check_settings("everyone", "")
    with pytest.raises(ValueError):
        discordbot.check_settings("allow", "not-a-role")


def test_something_unexpected_from_discord_connects_again(monkeypatch):
    """Only network and Discord errors were caught: anything else Discord sent that wasn't as expected
    (a KeyError reading it) ended the bot's thread for good, and Whitelist through Discord stopped
    answering with nothing said."""
    import time
    hub = FakeHub([{"id": "alpha", "name": "Alpha"}])
    bot = WhitelistBot(hub, "x" * 60, {"mode": "ask"})
    sessions = []

    def session():
        sessions.append(1)
        if len(sessions) == 1:
            raise KeyError("d")
        bot.stop.set()
    monkeypatch.setattr(bot, "_session", session)
    monkeypatch.setattr(discordbot.random, "random", lambda: 0.0)
    real_wait = bot.stop.wait
    monkeypatch.setattr(bot.stop, "wait", lambda t=None: real_wait(0.01))
    t = threading.Thread(target=bot._run, daemon=True)
    t.start()
    t.join(5)
    assert len(sessions) == 2 and bot.error == "'d'"
