"""While a modpack's site can't be reached, friends keep the pack's scripts and settings (packfiles.py, #618).

The owner's side named no pack then, which means "this server isn't on a pack any more", and a friend's Update
removed the files."""

import hashlib
import json
import os
import threading
import time
import urllib.request
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, join, joinui, launchers, packfiles, setup as setupmod
from craft_conductor.daemon import Daemon
from craft_conductor.http import HttpError
from craft_conductor.mods import curseforge as cf
from craft_conductor.mods.modrinth import API as MODRINTH

from test_friends_app import INVITE
from test_manager import manager
from test_pack_friends import friends, move_to, server
from test_pack_update import build, publish
from test_web import wait_for

VERSION = f"{MODRINTH}/version/PACKV001"
SETTINGS = "config/a.txt"  # (what test_pack_friends' packs have)
NO_ANSWER = [HttpError(VERSION, 503, "HTTP 503"), HttpError(VERSION, None, "timed out"), OSError("no route"), {}, None, [],
             {"files": []}, {"files": "none"}, {"files": [{"primary": True, "url": "https://example.com/x", "hashes": {}}]}]


class Friend:
    """A friend's game of the server ``m``, set up and updated as the friends' page does it."""

    def __init__(self, m, http, tmp_path):
        self.m, self.http, self.game, self.mc, self.said = m, http, tmp_path / "game", tmp_path / ".minecraft", []

    def pack(self) -> dict:
        return join.validate_pack(json.loads(json.dumps(friends(self.m))))

    def update(self) -> None:
        pack = self.pack()
        join.Joiner(INVITE, mc_dir=self.mc, http=self.http, say=self.said.append).sync_mods(pack, self.game)
        joinui.remember(self.mc, pack["name"], INVITE.code, joinui.pack_digest(pack), pack["server_id"], ["prism"])

    def changed(self) -> bool:
        """What Servers you've joined says."""
        [entry] = joinui.remembered(self.mc)
        return joinui.changed_since(entry["digest"], self.pack())

    def settings(self) -> str | None:
        path = self.game / SETTINGS
        return path.read_text() if path.is_file() else None


@pytest.fixture
def m(make_config, http, modrinth):
    packfiles._known.clear()
    return server(http, make_config, [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")])


def restarted(m, forget=False) -> None:
    """The owner's Craft Conductor, started again. ``forget``: it never found the pack's file before either."""
    packfiles._known.clear()
    if forget:
        (m.config.state_dir / packfiles.KEPT).unlink(missing_ok=True)


def by_0_31_4(info) -> str:
    """What 0.31.4 on the friend's computer does with ``pack_files`` (its checked() and sync())."""
    if info is None:
        return "removes the files"
    if info.get("kind") not in ("curseforge", "modrinth") or not info.get("url") or not info.get("sha1"):
        return "an error, before anything is changed"
    return f"keeps the files of {info['sha1']}"


@pytest.mark.parametrize("answer", NO_ANSWER, ids=lambda x: str(x)[:20])
def test_what_was_found_last_is_named(m, http, tmp_path, answer):
    friend = Friend(m, http, tmp_path)
    friend.update()
    named = friends(m)["pack_files"]
    (friend.game / SETTINGS).write_text("my own")
    good = http.json[VERSION]
    http.json[VERSION] = answer
    restarted(m)
    assert friends(m)["pack_files"] == named and by_0_31_4(named) == f"keeps the files of {named['sha1']}"
    assert not friend.changed()
    friend.update()
    assert friend.settings() == "my own" and not friend.changed()
    http.json[VERSION] = good
    restarted(m)
    friend.update()
    assert friend.settings() == "my own" and not friend.changed()


def test_nothing_was_ever_found(m, http, tmp_path):
    """(A server from before the fix, say, just updated.) An older friend's app says an error; this one goes on with
    the mods and keeps the files it has, and what's noted about them."""
    old, new = Friend(m, http, tmp_path / "old"), Friend(m, http, tmp_path / "new")
    old.update()
    (old.game / SETTINGS).write_text("my own")
    noted = json.loads((old.game / join.MANIFEST).read_text())["pack_files"]
    good, http.json[VERSION] = http.json[VERSION], {}
    restarted(m, forget=True)
    assert friends(m)["pack_files"] == packfiles.UNKNOWN and by_0_31_4(packfiles.UNKNOWN) == "an error, before anything is changed"
    assert not old.changed()
    for friend in (old, new):
        friend.update()
        assert "none of them were changed" in friend.said[-1] and [p.name for p in (friend.game / "mods").iterdir()] == ["GoodMod-GOODV001.jar"]
    assert old.settings() == "my own" and new.settings() is None
    assert json.loads((old.game / join.MANIFEST).read_text())["pack_files"] == noted
    assert not packfiles._known and not (m.config.state_dir / packfiles.KEPT).exists()  # ("nothing" isn't remembered)

    http.json[VERSION] = good
    m_packs = friends(m)["pack_files"]
    assert m_packs["sha1"] == noted["sha1"]
    assert not old.changed() and new.changed()  # (only the one that hasn't got them is told there's something new)
    for friend in (old, new):
        friend.update()
        assert not friend.changed()
    assert old.settings() == "my own" and new.settings() == "one"


def test_a_server_joined_before_the_update_isnt_new_because_of_it(m, http, tmp_path):
    """0.31.4 noted no pack's files: brought up to date only once they're known."""
    friend = Friend(m, http, tmp_path)
    friend.update()
    pack = friend.pack()
    joinui.remember(friend.mc, pack["name"], INVITE.code, joinui._digest(pack, []), pack["server_id"], ["prism"])
    http.json[f"{INVITE.url}/pack.json"] = lambda _: friends(m)
    good, http.json[VERSION] = http.json[VERSION], {}
    restarted(m, forget=True)
    ui = joinui.JoinUI(None, mc_dir=friend.mc, http=http)
    assert ui.check_remembered()[0]["changed"] is False
    http.json[VERSION] = good
    assert ui.check_remembered()[0]["changed"] is False
    assert joinui.remembered(friend.mc)[0]["digest"] == joinui.pack_digest(friend.pack())


def test_leaving_the_pack_still_lets_its_files_go(m, http, tmp_path):
    friend = Friend(m, http, tmp_path)
    friend.update()
    assert friend.settings() == "one"
    text = configmod.read_text(m.config.path)
    start = text.index("[modpack]")
    end = text.find("\n[", start)
    configmod.write_text(m.config.path, text[:start] + (text[end + 1:] if end > 0 else ""))
    m.reload_config()
    assert m.config.modpack is None and friends(m)["pack_files"] is None
    friend.update()
    assert friend.settings() is None and "pack_files" not in json.loads((friend.game / join.MANIFEST).read_text())


@pytest.fixture
def looked_up(monkeypatch):
    """What's looked up in the background is done when note_soon() returns; ``looked_up`` counts them."""
    started = []

    class AtOnce(threading.Thread):
        def start(self):
            started.append(self.name)
            super().start()
            self.join(30)
    monkeypatch.setattr(packfiles, "threading", SimpleNamespace(Thread=AtOnce, Lock=threading.Lock))
    return started


@pytest.mark.parametrize("status", [404, 410])
def test_the_new_versions_file_cant_be_had_yet(m, http, modrinth, tmp_path, status):
    """The Update brought the new version's mods and noted its settings too, though they weren't there: nothing
    said so once they could be had."""
    friend, late = Friend(m, http, tmp_path / "friend"), Friend(m, http, tmp_path / "late")
    friend.update()
    move_to(m, http, "PACKV002", [build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")])
    url = friends(m)["pack_files"]["url"]
    data, download = http.files.pop(url), http.download

    def missing(address, *a, **k):
        if address == url and url not in http.files:
            raise HttpError(url, status, f"HTTP {status}")
        return download(address, *a, **k)
    http.download = missing
    for who, has in ((friend, "one"), (late, None)):
        who.update()
        assert "none of them were changed" in who.said[-1] and who.settings() == has
        assert [p.name for p in (who.game / "mods").iterdir()] == ["GoodMod-GOODV002.jar"] and who.changed()
    http.files[url] = data
    for who in (friend, late):
        assert who.changed()
        who.update()
        assert who.settings() == "PACKV002" and not who.changed()


def test_the_page_notes_what_is_there_and_can_try_again(m, http, tmp_path, monkeypatch):
    """The same on the friends' page: Update pressed again in the same window gets them."""
    pack = http.json[f"{INVITE.url}/pack.json"] = Friend(m, http, tmp_path).pack()
    ui = joinui.JoinUI(INVITE, pack=pack, mc_dir=tmp_path / ".minecraft", http=http)
    game = tmp_path / "game"
    monkeypatch.setattr(ui.joiner, "run_targets", lambda pack, *a, **k: [ui.joiner.sync_mods(pack, game) and {"ok": True}])

    def press() -> str:
        ui.setup(["prism"])
        wait_for(lambda: not ui.running)
        return joinui.remembered(tmp_path / ".minecraft")[0]["digest"]
    data = http.files.pop(pack["pack_files"]["url"])
    download = http.download
    monkeypatch.setattr(http, "download", lambda url, *a, **k: download(url, *a, **k) if url in http.files else gone(url))

    def gone(url):
        raise HttpError(url, 404, "HTTP 404")
    assert joinui.changed_since(press(), pack) and not (game / SETTINGS).exists()
    http.files[pack["pack_files"]["url"]] = data
    assert not joinui.changed_since(press(), pack) and (game / SETTINGS).read_text() == "one"


@pytest.mark.parametrize("how", ["the page loaded again", "the page left open"])
def test_a_page_that_was_open_sets_up_what_the_server_has_now(m, http, modrinth, tmp_path, monkeypatch, how):
    """The server had updated a mod since the friend opened the page: they got the old one, and it said ready (#855)."""
    from craft_conductor.join import JoinError, Unreachable
    friend, page = Friend(m, http, tmp_path), f"{INVITE.url}/pack.json"
    http.json[page] = friend.pack()
    ui = joinui.JoinUI(INVITE, mc_dir=tmp_path / ".minecraft", http=http)
    got = []
    monkeypatch.setattr(joinui.Joiner, "run_targets", lambda self, pack, *a, **k: got.append(pack) or [{"ok": True}])
    monkeypatch.setattr(ui, "open_browser", lambda url: None)
    url = ui.start()

    def load() -> dict:
        with urllib.request.urlopen(url + "api/info") as r:
            return json.load(r)

    def files(pack: dict) -> list[str]:
        return [x["filename"] for x in pack["mods"]]
    try:
        assert load()["pack"]["name"] == http.json[page]["name"] and files(ui.pack) == ["GoodMod-GOODV001.jar"]
        move_to(m, http, "PACKV002", [build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")])
        http.json[page] = {**friend.pack(), "name": "Otter Bay"}
        if how == "the page loaded again":
            assert load()["pack"]["name"] == "Otter Bay"
        ui.setup(["prism"])
        wait_for(lambda: not ui.running)
        assert files(got[0]) == ["GoodMod-GOODV002.jar"] and got[0]["name"] == "Otter Bay"
        # A server that doesn't answer just then changes nothing on the page; one that says no to the link does
        answers, was = [Unreachable("couldn't reach the server"), JoinError("this invite has expired")], ui.pack
        monkeypatch.setattr(ui.joiner, "fetch_pack", lambda: (_ for _ in ()).throw(answers.pop(0)))
        assert load()["pack"]["name"] == "Otter Bay" and ui.pack is was
        again = load()
        assert again["pack"] is None and again["error"]
    finally:
        ui.stop()


def test_the_packs_file_is_looked_up_before_a_friend_asks(m, http, modrinth, looked_up):
    """When a server is opened, set up, or its pack updated: later its site may be out of reach, and nothing known."""
    note = m.config.state_dir / packfiles.KEPT

    def kept() -> list[str]:
        return list(json.loads(note.read_text(encoding="utf-8"))["versions"]) if note.exists() else []
    assert kept() == []
    d = Daemon(m, tick=0.05, autostart=False)
    d._notice_accepted = lambda: True
    checks = []

    def check(*a, **k):
        d.next_check = time.monotonic() + 3600
        checks.append(a)
    d.check_for_updates = check
    good, http.json[VERSION] = http.json[VERSION], HttpError(VERSION, 503, "HTTP 503")
    running = threading.Thread(target=d._loop, daemon=True)
    running.start()
    try:
        for expected in ([], ["PACKV001"], ["PACKV001"]):  # (not reached: tried again with the next check; then no more)
            wait_for(lambda: d.next_check > time.monotonic() and not d.ops.locked())
            n, d.next_check = len(checks), 0
            wait_for(lambda: len(checks) > n)
            assert kept() == expected
            http.json[VERSION] = good
    finally:
        d.stop_requested.set()
        running.join(10)
    assert looked_up == ["pack-file"] * 2
    move_to(m, http, "PACKV002", [build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")])
    assert kept() == ["PACKV001", "PACKV002"]
    http.json[VERSION] = http.json[f"{MODRINTH}/version/PACKV002"] = {}
    restarted(m)
    assert friends(m)["pack_files"]["sha1"] == m_sha1(http, "PACKV002")


def test_a_pack_server_just_set_up_has_its_file_noted(make_config, http, modrinth, looked_up, fake_template):
    packfiles._known.clear()
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")],
            {"overrides/config/a.txt": "one"})
    m = manager(make_config(), http, ["1.21.1"])
    Daemon(m, autostart=False).run_setup(setupmod.SetupSpec.from_dict({"loader": "fabric", "modpack_version": "PACKV001", "accept_eula": True}))
    assert looked_up == ["pack-file"] and "PACKV001" in (m.config.state_dir / packfiles.KEPT).read_text(encoding="utf-8")


def test_no_file_is_left_when_it_cant_be_kept(m, http, monkeypatch):
    replace = os.replace

    def held(src, dst):
        if str(dst).endswith(packfiles.KEPT):
            raise PermissionError(13, "in use")
        replace(src, dst)
    monkeypatch.setattr(os, "replace", held)
    assert packfiles.describe(m)["kind"] == "modrinth"
    assert not [p.name for p in m.config.state_dir.iterdir() if packfiles.KEPT in p.name]


def test_a_deleted_servers_folder_isnt_made_again(m):
    """Its pack's file was still being looked up when the server was deleted: the late answer isn't kept."""
    from craft_conductor.removal import rmtree
    rmtree(m.config.root)
    assert packfiles.describe(m)["kind"] == "modrinth"
    assert not m.config.root.exists()


def m_sha1(http, version: str) -> str:
    return hashlib.sha1(next(data for url, data in http.files.items() if f"/{version}/" in url)).hexdigest()


def test_each_version_of_the_pack_is_kept(m, http, modrinth, tmp_path, monkeypatch):
    """Rolled back, or on a version not looked up yet: its own file when it's known, else the last one friends got."""
    from craft_conductor import backup, snapshots
    monkeypatch.setattr(packfiles, "note_soon", lambda m: None)
    friend = Friend(m, http, tmp_path)
    friend.update()
    first = friends(m)["pack_files"]
    move_to(m, http, "PACKV002", [build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")])
    good, http.json[f"{MODRINTH}/version/PACKV002"] = http.json[f"{MODRINTH}/version/PACKV002"], {}
    restarted(m)
    assert friends(m)["pack_files"] == first  # (the friend's files stay until the new version's can be had)
    friend.update()
    assert friend.settings() == "one"
    http.json[f"{MODRINTH}/version/PACKV002"] = good
    assert packfiles.describe(m)["sha1"] != first["sha1"]
    snapshots.roll_back(backup.list_backups(m.config.backups.dir)[-1], m)
    http.json[VERSION] = {}
    restarted(m)
    assert m.config.modpack.version == "PACKV001" and packfiles.describe(m) == first
    # Another pack's isn't used, nor a damaged note.
    note = m.config.state_dir / packfiles.KEPT
    kept = json.loads(note.read_text(encoding="utf-8"))
    for bad in ({**kept, "project": "OTHER"}, {**kept, "versions": {"PACKV001": {**first, "url": "https://example.com/x"}}}, [], {}):
        note.write_text(json.dumps(bad), encoding="utf-8")
        assert packfiles.describe(m) == packfiles.UNKNOWN, bad
    note.write_text("[" * 100_000, encoding="utf-8")
    assert packfiles.describe(m) == packfiles.UNKNOWN


def test_curseforge_says_no_or_doesnt_answer(http, tmp_path):
    """An author who keeps the pack to CurseForge's own app is an answer; no such file, or no key, isn't."""
    packfiles._known.clear()
    m = SimpleNamespace(config=SimpleNamespace(modpack=configmod.Modpack("curseforge", "500", "9001", "Big"), state_dir=tmp_path / "state"),
                        loader=SimpleNamespace(mods_folder="mods"), http=http, providers={"curseforge": SimpleNamespace(api_key="not-a-real-key")})
    files = f"{cf.API}/mods/files"
    http.posts[files] = lambda body: {"data": []}
    assert packfiles.describe(m) == packfiles.UNKNOWN
    http.posts[files] = lambda body: {"data": [{"id": 9001, "downloadUrl": None, "hashes": []}]}
    assert packfiles.describe(m) is None
    http.posts[files] = lambda body: {"data": []}
    packfiles._known.clear()
    assert packfiles.describe(m) is None
    m.providers["curseforge"].api_key = ""
    m.config.modpack = configmod.Modpack("curseforge", "500", "9002", "Big")
    assert packfiles.describe(m) == packfiles.UNKNOWN


@pytest.mark.parametrize("status", [404, 410, 503])
def test_the_packs_file_is_gone_from_its_site(m, http, tmp_path, status):
    """Its version was taken off Modrinth: a new friend gets the mods, as before, and nobody loses anything."""
    friend, late = Friend(m, http, tmp_path / "friend"), Friend(m, http, tmp_path / "late")
    friend.update()
    url = friends(m)["pack_files"]["url"]
    http.json[VERSION] = HttpError(VERSION, 404, "HTTP 404")
    download = http.download

    def gone(address, *a, **k):
        if address == url:
            raise HttpError(url, status, f"HTTP {status}")
        return download(address, *a, **k)
    http.download = gone
    restarted(m)
    friend.update()
    assert friend.settings() == "one"
    joiner = join.Joiner(INVITE, mc_dir=late.mc, http=http, say=late.said.append)
    if status == 503:  # (not gone: said, as before)
        with pytest.raises(join.JoinError, match="couldn't get the modpack's settings and scripts"):
            late.update()
        with pytest.raises(join.JoinError, match="couldn't get the modpack's settings and scripts"):
            launchers.build_mrpack(joiner, late.pack(), tmp_path)
        return
    late.update()
    assert late.settings() is None and (late.game / "mods" / "GoodMod-GOODV001.jar").is_file()
    late.said.clear()
    assert launchers.build_mrpack(joiner, late.pack(), tmp_path).is_file() and "none of them were changed" in late.said[-1]
