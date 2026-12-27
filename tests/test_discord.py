"""Posting a server's invite to a Discord channel through the user's own bot."""

import pytest

from craft_conductor import discord
from craft_conductor.discord import API, Discord, DiscordError
from craft_conductor.http import HttpError

from test_hub import login

TOKEN = "test-" + "x" * 60  # a made-up token (built here so it never looks like a real one)
GUILD, CHANNEL, OTHER = "111111111111111111", "222222222222222222", "333333333333333333"


def fake_discord(http):
    http.json[f"{API}/users/@me"] = {"id": "999999999999999999", "username": "craft-conductor-bot"}
    http.json[f"{API}/users/@me/guilds"] = [{"id": GUILD, "name": "Our Club"}]
    http.json[f"{API}/guilds/{GUILD}/channels"] = [
        {"id": "444444444444444444", "type": 4, "name": "General stuff", "position": 0},
        {"id": CHANNEL, "type": 0, "name": "minecraft", "parent_id": "444444444444444444", "position": 2},
        {"id": "555555555555555555", "type": 2, "name": "Voice", "position": 1}]
    sent = []
    http.posts[f"{API}/channels/{CHANNEL}/messages"] = lambda body: sent.append(body) or {"id": "777777777777777777"}
    return sent


def test_bot_basics(http):
    fake_discord(http)
    bot = Discord(http, TOKEN)
    assert bot.me() == {"id": "999999999999999999", "name": "craft-conductor-bot"}
    assert "client_id=999999999999999999" in Discord.invite_url("999999999999999999")
    assert [c["name"] for c in bot.channels(GUILD)] == ["minecraft"]  # text channels only
    assert discord.check_token("Bot " + TOKEN) == TOKEN
    with pytest.raises(DiscordError):
        discord.check_token("hunter2")
    http.json[f"{API}/users/@me"] = HttpError(f"{API}/users/@me", 401, "HTTP 401")
    with pytest.raises(DiscordError, match="token"):
        bot.me()


def test_post_the_invite(hub_env):
    hub, c = hub_env
    login(c)
    sent = fake_discord(hub.http)
    assert c.get("/api/hub/discord")[1]["set"] is False
    assert c.get("/api/hub/discord/guilds")[0] == 400  # no bot yet
    status, body, _ = c.post("/api/hub/discord", {"token": TOKEN})
    assert status == 200 and body["bot"]["name"] == "craft-conductor-bot" and "client_id=999" in body["invite_url"]
    info = c.get("/api/hub/discord")[1]
    assert info["set"] and "token" not in info and TOKEN not in str(info)  # never handed back
    assert c.get("/api/hub/discord/guilds")[1]["guilds"] == [{"id": GUILD, "name": "Our Club"}]
    assert [x["id"] for x in c.get(f"/api/hub/discord/channels?guild={GUILD}")[1]["channels"]] == [CHANNEL]

    hub.save_share(hub.share_settings()["port"], "mc.example.com")
    assert c.post("/api/servers/alpha/client", {"enabled": False})[0] == 200
    assert c.post("/api/servers/alpha/client/discord", {"guild": GUILD, "channel": CHANNEL})[0] == 400  # friends off
    assert c.post("/api/servers/alpha/client", {"enabled": True})[0] == 200
    assert c.post("/api/servers/alpha/client/discord", {"guild": GUILD, "channel": OTHER})[0] == 400  # not in it
    status, body, _ = c.post("/api/servers/alpha/client/discord",
                             {"guild": GUILD, "channel": CHANNEL, "message": "Server's up! @everyone"})
    assert status == 200, body
    msg = sent[-1]
    assert msg["content"] == "Server's up! @everyone" and msg["allowed_mentions"] == {"parse": []}
    description = msg["embeds"][0]["description"]
    assert "Click here to join](https://silverwrx03.github.io/craft-conductor/join/#craft-conductor-" in description
    assert hub.discord_settings()["channel"] == CHANNEL  # picked again next time
    assert c.post("/api/hub/discord", {"token": ""})[0] == 200 and not hub.discord_settings()["set"]


def test_post_bedrock_invites(hub_env, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    from craft_conductor import config as configmod
    from craft_conductor.config import ModSpec

    hub, c = hub_env
    login(c)
    sent = fake_discord(hub.http)
    monkeypatch.setattr("craft_conductor.cli.lan_ip", lambda: "192.168.1.42")
    c.post("/api/hub/discord", {"token": TOKEN})
    c.post("/api/servers/alpha/client", {"enabled": True})
    request = {"guild": GUILD, "channel": CHANNEL, "links": ["bedrock_internet"]}
    assert c.post("/api/servers/alpha/client/discord", request)[0] == 400
    assert "bedrock_local" not in c.get("/api/servers/alpha/client")[1]["links"]

    manager = hub.get("alpha").m
    configmod.append_mod(manager.config.path, ModSpec("modrinth", "geyser", required=False))
    manager.reload_config()
    cfg = manager.server_dir / "config/Geyser-Fabric/config.yml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("bedrock:\n  port: 19133\nremote:\n  port: 25565\n")
    hub.save_share(hub.share_settings()["port"], "mc.example.com")
    links = c.get("/api/servers/alpha/client")[1]["links"]
    for kind, host in (("internet", "mc.example.com"), ("local", "192.168.1.42")):
        fragment = urlsplit(links[f"bedrock_{kind}"]).fragment
        params = parse_qs(fragment.removeprefix("bedrock?"))
        assert params["host"] == [host] and params["port"] == ["19133"]
        assert manager.config.client.token not in links[f"bedrock_{kind}"]
    status, body, _ = c.post("/api/servers/alpha/client/discord", request)
    assert status == 200, body
    embed = sent[-1]["embeds"][0]
    assert links["bedrock_internet"] in embed["description"]
    assert "download Craft Conductor" not in embed["footer"]["text"]
    assert "<t:" not in embed["description"]  # Bedrock address links don't expire with Java downloads.
    request["links"] = ["internet", "local", "bedrock_internet", "bedrock_local"]
    assert c.post("/api/servers/alpha/client/discord", request)[0] == 200
    assert all(link in sent[-1]["embeds"][0]["description"] for link in links.values() if link)
    assert "Java invite works until <t:" in sent[-1]["embeds"][0]["description"]
    hub.save_share(hub.share_settings()["port"], "")
    assert c.get("/api/servers/alpha/client")[1]["links"]["bedrock_internet"] is None
    request["links"] = ["bedrock_internet"]
    assert c.post("/api/servers/alpha/client/discord", request)[0] == 400
    request["links"] = ["bedrock_local"]
    assert c.post("/api/servers/alpha/client/discord", request)[0] == 200


def test_live_status_message(hub_env):
    """One message in a channel, kept up to date: posted once, edited when something changes,
    posted again if someone deleted it, and "craft-conductor is closed" at the end."""
    from test_web import wait_for
    hub, c = hub_env
    login(c)
    sent = fake_discord(hub.http)
    c.post("/api/hub/discord", {"token": TOKEN})
    msg_url = f"{API}/channels/{CHANNEL}/messages/777777777777777777"
    edits = []
    hub.http.patches = {msg_url: lambda body: edits.append(body) or {}}
    assert c.post("/api/hub/discord/status", {"channel": "not a channel"})[0] == 400
    assert c.post("/api/hub/discord/status", {"channel": CHANNEL})[1]["status_channel"] == CHANNEL
    wait_for(lambda: sent and not hub._status_lock.locked())  # the first post, all done
    embed = sent[-1]["embeds"][0]
    assert embed["title"] == "Minecraft servers" and "offline" in embed["description"] and sent[-1]["allowed_mentions"] == {"parse": []}
    hub.discord_status()  # nothing changed: nothing sent
    assert len(sent) == 1 and not edits
    hub._status_sent = "something else"  # a change
    hub.discord_status()
    assert len(edits) == 1 and len(sent) == 1
    hub.http.patches = {}  # someone deleted the message
    hub._status_sent = None
    hub.discord_status()
    assert len(sent) == 2
    hub.http.patches = {msg_url: lambda body: edits.append(body) or {}}
    hub.discord_status(off=True)
    assert "Craft Conductor is closed" in edits[-1]["embeds"][0]["description"]
    assert c.post("/api/hub/discord/status", {"channel": ""})[1]["status_channel"] == ""


def test_an_empty_token_or_key_is_asked_for_and_removes_nothing(hub_env):
    """Only the request that Disconnect and Remove send takes away what's saved (also from a page opened before an update, #762)."""
    hub, c = hub_env
    login(c)
    saved = {"token": TOKEN, "bot": {"id": "999999999999999999", "name": "bot"}, "status_channel": CHANNEL,
             "whitelist": {"enabled": False, "mode": "allow", "role": OTHER}}
    hub._update_hub_file(lambda d: d.update(discord=saved, curseforge_api_key="x" * 40))
    for body in ({}, {"token": None}, {"token": "  "}, {"token": "\n"}):
        status, r, _ = c.post("/api/hub/discord", body)
        assert (status, r["error"]) == (400, "paste the bot token first"), body
    for body in ({}, {"key": None}, {"key": " \t"}):
        status, r, _ = c.post("/api/hub/curseforge", body)
        assert (status, r["error"]) == (400, "paste your CurseForge API key first"), body
    now = hub._hub_file()
    assert now["discord"] == saved and now["curseforge_api_key"] == "x" * 40
    assert c.post("/api/hub/discord", {"token": ""})[0] == 200 and not hub.discord_settings()["set"]
    assert c.post("/api/hub/curseforge", {"key": ""})[0] == 200 and "curseforge_api_key" not in hub._hub_file()
