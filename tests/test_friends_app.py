"""Craft Conductor for friends, after the first setup: what Servers you've joined says about each server (#592, #599),
that no old copy of a mod stays in the game (#598), and the page of Play on this computer, opened again (#596)."""

import hashlib
import json
import socket
import time

import pytest

from craft_conductor import join, joinui
from craft_conductor.http import HttpError

from test_friends import pack
from test_hub import login
from test_web import wait_for

INVITE = join.Invite("mc.example.com", 8766, "E" * 24, "F" * 43)
URL = f"{INVITE.url}/pack.json"
FILES = {"kind": "modrinth", "name": "Test Pack", "url": "https://cdn.modrinth.com/data/P/versions/1/p.mrpack", "sha1": "a" * 40, "size": 5}


def mod(http, name, version):
    data, filename = f"{name} {version}".encode(), f"{name}-{version}.jar"
    url = f"https://cdn.modrinth.com/data/{name}/versions/{version}/{filename}"
    http.files[url] = data
    return {"name": name, "filename": filename, "url": url, "sha1": hashlib.sha1(data).hexdigest(), "side": "both", "project": f"modrinth:{name}"}


def by_hand(version, name="Hand Mod"):
    return {"name": name, "filename": f"{name.replace(' ', '')}-{version}.jar", "url": "https://www.curseforge.com/minecraft/mc-mods/hand", "sha1": None}


class Friend:
    def __init__(self, http, tmp_path):
        self.http, self.mc, self.game, self.said = http, tmp_path / ".minecraft", tmp_path / "game", []

    def joiner(self):
        return join.Joiner(INVITE, mc_dir=self.mc, http=self.http, say=self.said.append)

    def set_up(self, p):
        self.http.json[URL] = p
        got = self.joiner().fetch_pack()
        joinui.remember(self.mc, got["name"], INVITE.code, joinui.pack_digest(got), None, ["prism"], got["link_until"])

    def told(self, answer):
        """What Servers you've joined is told, when the server answers ``answer`` now."""
        self.http.json[URL] = answer
        [s] = joinui.JoinUI(None, mc_dir=self.mc, http=self.http).check_remembered()
        return s

    def entry(self):
        [x] = joinui.remembered(self.mc)
        return x

    def mods(self):
        return sorted(p.name for p in (self.game / "mods").iterdir())


@pytest.fixture
def friend(http, tmp_path):
    return Friend(http, tmp_path)


# ------------------------------------------------------------------ something new (#592)
def test_the_list_says_when_update_would_change_the_game(friend, http):
    before = dict(mods=[mod(http, "One", "1.0")], manual=[by_hand("1.0")], pack_files=FILES)
    friend.set_up(pack(**before))
    assert friend.told(pack(**before))["changed"] is False
    assert friend.told(pack(**before, memory_gb=8, icon="data:image/png;base64,AA=="))["changed"] is False
    for change in ({"address": "mc.example.com:25570"}, {"address": "example-name.gl.joinmc.link"}, {"manual": [by_hand("2.0")]},
                   {"pack_files": {**FILES, "sha1": "b" * 40}}, {"mods": [mod(http, "One", "1.1")]}, {"loader_version": "0.16.6"}):
        assert friend.told(pack(**{**before, **change}))["changed"] is True, change
    # The owner's side couldn't look the pack's file up just now (packfiles.describe): not something new.
    assert friend.told(pack(**{**before, "pack_files": None}))["changed"] is False
    assert friend.told(pack(**{**before, "pack_files": None, "address": "other.example.com"}))["changed"] is True


def test_a_server_joined_before_the_update_isnt_new_by_itself(friend, http):
    """0.31.4 wrote its digest without the address and the pack's files: compared as it was, then brought up to date."""
    before = dict(mods=[mod(http, "One", "1.0")], manual=[by_hand("1.0")], pack_files=FILES)
    p = pack(**before)
    old = hashlib.sha256(json.dumps({"minecraft": p["minecraft"], "loader": p["loader"], "loader_version": p["loader_version"],
                                     "mods": [f"One-1.0.jar|{p['mods'][0]['sha1']}"], "manual": ["Hand Mod"]},
                                    sort_keys=True).encode()).hexdigest()[:20]
    joinui.remember(friend.mc, "Alpha", INVITE.code, old, "server-one", ["prism"])
    assert friend.told(pack(**{**before, "mods": []}))["changed"] is True and friend.entry()["digest"] == old  # (still to be updated)
    was = friend.entry()
    assert friend.told(p)["changed"] is False
    now = friend.entry()
    assert now["digest"] == joinui.pack_digest(p) and {**was, "digest": ""} == {**now, "digest": ""}
    assert friend.told(pack(**{**before, "address": "mc.example.com:25570"}))["changed"] is True


# ------------------------------------------------------------------ a link that ran out (#599)
NOTHING = HttpError(URL, None, "timed out")


def later(monkeypatch, seconds):
    now = time.time() + seconds
    monkeypatch.setattr(time, "time", lambda: now)


def test_an_expired_link_says_so(friend, monkeypatch):
    friend.set_up(pack(link_seconds=3600))
    told = friend.told(HttpError(URL, 410, "HTTP 410"))
    assert told["told"] and told["error"] == "this invite has expired; ask the server's owner for a new link"
    told = friend.told(NOTHING)   # (its time isn't over: the owner's computer is off, say)
    assert not told["told"] and "couldn't reach the server" in told["error"]
    later(monkeypatch, 3700)
    told = friend.told(NOTHING)   # (over, and the download port closed with it)
    assert told["told"] and told["error"] == joinui.LINK_OVER
    ui = joinui.JoinUI(None, mc_dir=friend.mc, http=friend.http)
    with pytest.raises(ValueError, match="your link has probably run out"):   # (Update, on that server)
        ui.use_invite(INVITE.code)
    assert not friend.told(HttpError(URL, 503, "HTTP 503"))["told"]   # (something did answer: not the link)


def test_the_owner_gives_the_same_link_more_time(friend, monkeypatch):
    friend.set_up(pack(link_seconds=3600))
    assert friend.told(pack(link_seconds=7 * 86400))["error"] is None
    later(monkeypatch, 3700)
    assert friend.told(NOTHING)["told"] is False
    joinui.JoinUI(INVITE, mc_dir=friend.mc, http=friend.http).load_pack()   # (nothing answered: what's remembered stays)
    assert friend.entry()["link_until"] > time.time()
    friend.http.json[URL] = pack(link_seconds=60)
    joinui.JoinUI(INVITE, mc_dir=friend.mc, http=friend.http).load_pack()   # (the invite opened again: heard too)
    assert friend.entry()["link_until"] == int(time.time()) + 60


@pytest.mark.parametrize("odd", ["3600", None, 0, -5, True, 3600.5, 7 * 86400 + 1, pytest.param(10 ** 400, id="huge"), [3600]])
def test_an_odd_or_missing_time_is_ignored(friend, monkeypatch, odd):
    """Also an older Craft Conductor on the owner's side, which doesn't say: as it was."""
    friend.set_up(pack(link_seconds=3600))
    assert friend.told(pack(link_seconds=odd, link_until=5))["error"] is None and "link_until" not in friend.entry()
    later(monkeypatch, 8 * 86400)
    assert friend.told(NOTHING)["told"] is False


def test_the_invite_opens_when_the_time_cant_be_kept(friend, monkeypatch):
    def full(path, text):
        raise OSError("disk full")
    friend.set_up(pack(link_seconds=3600))
    monkeypatch.setattr(joinui.private, "write_text", full)
    assert friend.told(pack(link_seconds=60))["changed"] is False
    ui = joinui.JoinUI(INVITE, mc_dir=friend.mc, http=friend.http)
    ui.load_pack()
    assert ui.pack["name"] == "Weekend Survival" and ui.pack_error == ""


def test_the_owners_side_says_how_long_a_link_still_works(hub_env):
    from craft_conductor import config as configmod
    hub, c = hub_env
    login(c)
    c.post("/api/servers/alpha/client", {"enabled": True})
    assert c.post("/api/servers/alpha/client/new-link", {})[0] == 200
    wait_for(lambda: hub.share is not None and hub.share.httpd is not None)
    d = hub.get("alpha")
    ask = join.Joiner(join.Invite("127.0.0.1", hub.share.port, d.m.config.client.token, hub.share.fingerprint), mc_dir=hub.home / "friend")
    assert abs(ask.fetch_pack()["link_until"] - d.m.config.client.expires) <= 5
    configmod.set_value(d.m.config.path, "client", "expires", "0")   # (a link without an end, from an old version)
    d.m.reload_config()
    assert ask.fetch_pack()["link_until"] is None


# ------------------------------------------------------------------ no old copy (#598)
@pytest.mark.parametrize("then", ["1.2", "1.0"], ids=["a newer one", "back to the first one"])
def test_an_update_cut_off_half_way_leaves_no_old_file(friend, http, then):
    j = friend.joiner()
    own = friend.game / "mods" / "MyOwn-1.0.jar"
    j.sync_mods(pack(mods=[mod(http, "One", "1.0"), mod(http, "Two", "1.0")]), friend.game)
    own.write_bytes(b"the friend's own")
    second = pack(mods=[mod(http, "One", "1.1"), mod(http, "Two", "1.1")])
    del http.files[second["mods"][1]["url"]]
    with pytest.raises((HttpError, join.JoinError)):
        j.sync_mods(second, friend.game)
    j.sync_mods(pack(mods=[mod(http, "One", then), mod(http, "Two", then)]), friend.game)
    assert friend.mods() == ["MyOwn-1.0.jar", f"One-{then}.jar", f"Two-{then}.jar"]
    assert json.loads((friend.game / join.MANIFEST).read_text())["mods"] == [f"One-{then}.jar", f"Two-{then}.jar"]


def test_a_file_already_there_isnt_noted_as_ours_by_a_cut_off_update(friend, http):
    """The friend has the very file already: an update that then fails doesn't make it Craft Conductor's to delete."""
    one, two = mod(http, "One", "1.0"), mod(http, "Two", "1.0")
    (friend.game / "mods").mkdir(parents=True)
    (friend.game / "mods" / "One-1.0.jar").write_bytes(http.files[one["url"]])
    del http.files[two["url"]]
    with pytest.raises((HttpError, join.JoinError)):
        friend.joiner().sync_mods(pack(mods=[one, two]), friend.game)
    friend.joiner().sync_mods(pack(), friend.game)
    assert friend.mods() == ["One-1.0.jar"]


def test_an_old_file_downloaded_by_hand_is_named_until_its_gone(friend, http):
    j, mods = friend.joiner(), friend.game / "mods"
    j.sync_mods(pack(manual=[by_hand("1.0"), by_hand("1.0", "Other")]), friend.game)
    assert j.old_files == []
    for name in ("HandMod-1.0.jar", "Other-1.0.jar"):
        (mods / name).write_bytes(b"downloaded by the friend")
    for _ in range(2):   # (named again as long as it's there)
        friend.said.clear()
        j.sync_mods(pack(manual=[by_hand("2.0"), by_hand("1.0", "Other")]), friend.game)
        assert j.old_files == ["HandMod-1.0.jar"] and any("HandMod-1.0.jar" in x for x in friend.said)
        assert friend.mods() == ["HandMod-1.0.jar", "Other-1.0.jar"]   # (theirs: never deleted)
    (mods / "HandMod-1.0.jar").unlink()
    friend.said.clear()
    j.sync_mods(pack(manual=[by_hand("2.0")]), friend.game)
    assert j.old_files == ["Other-1.0.jar"]   # (and one the server doesn't have at all any more)
    (mods / "Other-1.0.jar").unlink()
    j.sync_mods(pack(manual=[by_hand("2.0")]), friend.game)
    assert j.old_files == []


def test_only_a_plain_file_name_is_looked_for(friend, http):
    """The names come from the server: nothing outside the game's mods folder is looked at."""
    outside = friend.game / "secret.jar"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")
    odd = [{**by_hand("1.0"), "filename": n} for n in ("../secret.jar", str(outside), ".hidden.jar", "options.txt", None, 5)]
    friend.joiner().sync_mods(pack(manual=odd), friend.game)
    (friend.game / join.MANIFEST).write_text(json.dumps({"by_hand": ["../secret.jar", 5, None, ["x"]]}))
    j = friend.joiner()
    j.sync_mods(pack(), friend.game)
    assert j.old_files == [] and outside.exists()


def test_each_launchers_result_names_its_old_files(friend, http, tmp_path):
    (friend.mc / "launcher_profiles.json").parent.mkdir(parents=True)
    (friend.mc / "launcher_profiles.json").write_text("{}")
    prism = tmp_path / "prism"
    (prism / "instances").mkdir(parents=True)
    http.json["https://meta.fabricmc.net/v2/versions/loader/1.21.1/0.16.5/profile/json"] = {"id": "fabric-loader-0.16.5-1.21.1"}
    j = friend.joiner()
    first = j.run_targets(pack(manual=[by_hand("1.0")]), ["minecraft", "prism"], open_after=False, prism_dir=prism, out_dir=tmp_path)
    assert [r["ok"] for r in first] == [True, True], first
    [mods] = [p for p in prism.rglob("mods") if p.is_dir()]
    (mods / "HandMod-1.0.jar").write_bytes(b"downloaded by the friend")   # (in Prism's game only)
    again = j.run_targets(pack(manual=[by_hand("2.0")]), ["minecraft", "prism"], open_after=False, prism_dir=prism, out_dir=tmp_path)
    assert {r["launcher"]: r["old_files"] for r in again} == {"minecraft": [], "prism": ["HandMod-1.0.jar"]}


# ------------------------------------------------------------------ Play on this computer, again (#596)
@pytest.fixture
def play(http, tmp_path):
    ui = joinui.JoinUI(None, pack=pack(name="Alpha", address="localhost", server_id="a" * 16), mc_dir=tmp_path / ".minecraft", http=http,
                       prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.opened = []
    ui.open_browser = ui.opened.append
    ui.start()
    yield ui
    ui.stop()


def test_the_page_opens_again_for_the_server_as_it_is_now(play, http):
    play.results, play.lines = [{"launcher": "prism", "ok": True}], ["Finished."]   # (set up the first time)
    assert play.show(pack(name="Alpha", address="localhost", server_id="a" * 16, mods=[mod(http, "One", "1.0")]))
    wait_for(lambda: play.opened == [play.url])
    info = play.info()
    assert info["need_invite"] is False and info["finished"] is False and info["pack"]["mods"] == ["One"]


def test_a_setup_that_is_running_is_shown_as_it_is(play):
    play.running, play.lines = True, ["Setting up"]
    assert play.show(pack(name="Alpha 2", address="localhost", server_id="a" * 16))
    wait_for(lambda: play.opened == [play.url])
    assert play.pack["name"] == "Alpha" and play.lines == ["Setting up"]
    play.running = False


def test_a_page_that_closed_by_itself_counts_as_closed(play, monkeypatch):
    monkeypatch.setattr(joinui, "IDLE_SECONDS", 0)
    play.wait()
    assert play.done.is_set() and play.show(pack(server_id="a" * 16)) is False and play.opened == []


def test_the_files_a_page_asks_for_at_once_all_wait_their_turn(play):
    """Windows refuses a connection there's no room to wait for, and a page that misses a script never opens (#639)."""
    play.httpd.shutdown()  # (it takes no connection meanwhile, as on a computer that's too busy to)
    waiting = []
    try:
        for _ in range(24):  # (three pages' worth)
            waiting.append(socket.create_connection(play.httpd.server_address, timeout=5))
    finally:
        for s in waiting:
            s.close()


def test_a_friend_without_internet_sees_no_web_address(friend, monkeypatch):
    """The page of the friend's own app; the invite's secret is in that address too (#790)."""
    why = HttpError(URL, None, "request failed: <urlopen error timed out>")
    friend.http.json[URL] = why
    ui = joinui.JoinUI(INVITE, mc_dir=friend.mc, http=friend.http)
    ui.load_pack()
    assert "mc.example.com took too long to answer" in ui.pack_error and "https://" not in ui.pack_error, ui.pack_error

    def gone(*a, **k):
        raise why
    ui.pack = pack(name="Alpha", address="mc.example.com", server_id="a" * 16)
    monkeypatch.setattr(ui.joiner, "run_targets", gone)
    ui.setup(["prism"])
    wait_for(lambda: not ui.running and "Finished." in ui.lines)
    assert "A download failed: mc.example.com took too long to answer; check your internet connection and try again." in ui.lines, ui.lines


def test_why_a_friends_update_failed_is_in_the_log(friend, monkeypatch, caplog):
    """The page says it in words; the log has the address and the cause, without the invite's secret (#790)."""
    secret = "S" * 24

    def gone(*a, **k):
        raise HttpError(f"https://mc.example.com:8765/join/{secret}/mods/a.jar", None, "request failed: <urlopen error timed out>")
    joiner = join.Joiner(INVITE, mc_dir=friend.mc, http=friend.http, say=lambda s: None)
    monkeypatch.setattr(joiner, "run", gone)
    r, = joiner.run_targets(pack(name="Alpha", address="mc.example.com", server_id="a" * 16), ["minecraft"], open_after=False)
    assert not r["ok"] and "://" not in r["message"]
    line, = [x for x in caplog.messages if "urlopen error timed out" in x]
    assert "https://mc.example.com:8765/join/(invite)/mods/a.jar" in line and secret not in caplog.text
