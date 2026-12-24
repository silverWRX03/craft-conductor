"""While a modpack's site can't be reached, friends keep the pack's scripts and settings (packfiles.py, #618).

The owner's side named no pack then, which means "this server isn't on a pack any more", and a friend's Update
removed the files."""

import json
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, join, joinui, launchers, packfiles
from craft_conductor.http import HttpError
from craft_conductor.mods import curseforge as cf
from craft_conductor.mods.modrinth import API as MODRINTH

from test_friends_app import INVITE
from test_pack_friends import friends, move_to, server
from test_pack_update import build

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


def test_each_version_of_the_pack_is_kept(m, http, modrinth, tmp_path):
    """Rolled back, or on a version not looked up yet: its own file when it's known, else the last one friends got."""
    from craft_conductor import backup, snapshots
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
