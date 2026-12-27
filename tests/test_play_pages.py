"""The setup page in this computer's browser has three ways in: Play on this computer (a server), Install (a single-player
game), and a friend's invite, which goes to the page that's already open. Whatever follows whatever, a page's server, invite,
downloads and notes belong together, and a setup that's running goes on (#596)."""

import shutil
import threading
import webbrowser

import pytest

from craft_conductor import clipboard, join, joinui, singleplayer

from test_friends import pack
from test_hub import login
from test_singleplayer import mojang
from test_web import wait_for

BOB = join.Invite("bob.example.com", 8766, "B" * 24, "F" * 43)
KINDS = ("alpha", "beta", "game", "bob")


class Desk:
    """This computer: press(what) does what a person does, and gives the page that then shows it."""

    def __init__(self, hub, c, http, mc):
        self.hub, self.c, self.http, self.mc = hub, c, http, mc
        self.pages, self.went_in, self.gates = [], [], {}
        status, game, _ = c.post("/api/hub/singleplayer", {"name": "Cozy", "loader": "fabric", "minecraft": "1.21.1", "mods": ["sodium"]})
        assert status == 200, game
        self.game = game["id"]

    def run_targets(self, joiner, p, targets, **kw):
        self.went_in.append((p["name"], p["address"], joiner.invite.host))
        if p["name"] in self.gates:
            assert self.gates[p["name"]].wait(60)
        return [{"launcher": t, "label": t, "ok": True, "message": "ok", "old_files": []} for t in targets]

    def press(self, what):
        if what == "bob":   # (the invite opened: Craft Conductor hands it to the page that was opened last)
            assert joinui.hand_over(self.mc, BOB)
            return self.pages[-1]
        r = self.c.post(*{"game": ("/api/hub/singleplayer/install", {"id": self.game})}.get(what, (f"/api/servers/{what}/play-here", {})))
        assert r[0] == 200, r[1]
        if r[1]["url"] not in [ui.url for ui in self.pages]:
            self.pages.append(self.hub._play_ui)
        return next(ui for ui in self.pages if ui.url == r[1]["url"])

    def shows(self, ui, what):
        """The page is for ``what`` and nothing else: its server, its invite, and where its files come from."""
        info = ui.info()
        got = (info["pack"]["name"], info["pack"]["address"], ui.invite and ui.invite.host, ui.joiner.invite.host)
        assert not ui.done.is_set() and got == {
            "alpha": ("Alpha", "localhost", None, "localhost"), "beta": ("Beta", "localhost:25570", None, "localhost"),
            "game": ("Cozy", "", None, "localhost"), "bob": ("Bob's", "bob.example.com", BOB.host, BOB.host)}[what]
        return True

    def set_up(self, ui, wait=True):
        ui.setup(["prism"])
        if wait:
            wait_for(lambda: ui.results and not ui.running)

    def clear(self):
        """Every page closed with "I'm done". What's noted on this computer: the servers joined, whether the game's in."""
        for ui in self.pages:
            ui.done.set()
        noted = [(x["name"], joinui._host(x["code"])) for x in joinui.remembered(self.mc)], singleplayer.load(self.hub, self.game).get("installed")
        joinui._invites_file(self.mc).unlink(missing_ok=True)
        singleplayer.save(self.hub, {k: v for k, v in singleplayer.load(self.hub, self.game).items() if k not in ("installed", "launchers")})
        self.pages, self.went_in, self.gates = [], [], {}
        return noted


@pytest.fixture
def desk(hub_env, http, modrinth, tmp_path, monkeypatch):
    hub, c = hub_env
    mc = tmp_path / "me" / ".minecraft"
    monkeypatch.setattr(join, "minecraft_dir", lambda env=None, home=None: mc)
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    monkeypatch.setattr(webbrowser, "open", lambda url: True)
    login(c)
    mojang(http, ["1.21.1"])
    http.json["https://meta.fabricmc.net/v2/versions/loader/1.21.1"] = [{"loader": {"version": "0.16.5", "stable": True}}]
    modrinth.project("SOD", "sodium", "Sodium", server_side="unsupported")
    modrinth.version("SOD", "0.6", ["1.21.1"])
    http.json[f"{BOB.url}/pack.json"] = lambda *a, **kw: pack(name="Bob's", address="bob.example.com")
    beta = hub.home / "servers" / "beta"
    with hub._lock:   # (or it takes up a server that is only half there)
        shutil.copytree(hub.home / "servers" / "alpha", beta)
    for name, server in (("Alpha", hub.home / "servers" / "alpha"), ("Beta", beta)):
        (server / "server" / "server.properties").write_text(f"motd={name}\nserver-port={25565 if name == 'Alpha' else 25570}\n")
    hub.scan()
    desk = Desk(hub, c, http, mc)
    monkeypatch.setattr(join.Joiner, "run_targets", lambda self, p, targets, **kw: desk.run_targets(self, p, targets, **kw))
    yield desk
    for gate in desk.gates.values():
        gate.set()
    desk.clear()


NAMES = {"alpha": "Alpha", "beta": "Beta", "game": "Cozy", "bob": "Bob's"}


@pytest.mark.parametrize("state", ["open", "running", "finished"])
def test_one_after_the_other(desk, state):
    for first in ("alpha", "game", "bob"):
        for second in KINDS:
            pair = f"{first} ({state}), then {second}"
            if first == "bob":
                desk.press("alpha")   # (the page it's handed to)
            one = desk.press(first)
            assert desk.shows(one, first), pair
            went_in = [] if state == "open" else [first]
            if state == "running":
                gate = desk.gates[NAMES[first]] = threading.Event()
                desk.set_up(one, wait=False)
                wait_for(lambda: desk.went_in)
            elif state == "finished":
                desk.set_up(one)
            two = desk.press(second)
            if state == "running":
                assert desk.shows(one, first) and one.running, pair   # (never closed, never turned into something else)
                if second in (first, "bob"):   # (how far it is; an invite waits until it's done, as before)
                    assert two is one, pair
                else:
                    assert two is not one and desk.shows(two, second), pair
                    desk.set_up(two)
                    went_in.append(second)
                gate.set()
                wait_for(lambda: one.results and not one.running)
            else:
                assert desk.shows(two, second), pair
                desk.set_up(two)
                went_in.append(second)
            assert [x[0] for x in desk.went_in] == [NAMES[x] for x in went_in], pair
            assert all((host == BOB.host) == (name == "Bob's") for name, _, host in desk.went_in), pair
            joined, installed = desk.clear()
            assert joined == ([("Bob's", BOB.host)] if "bob" in went_in else []), pair
            assert bool(installed) == ("game" in went_in), pair


def test_the_server_again_has_the_same_page_and_another_its_own(desk):
    alpha = desk.press("alpha")
    beta = desk.press("beta")
    assert desk.press("alpha") is alpha and desk.press("beta") is beta
    assert desk.shows(alpha, "alpha") and desk.shows(beta, "beta")   # (what's in the browser's tab is what gets set up)
    desk.press("bob")   # (goes to Beta's page, the last one opened)
    assert desk.shows(beta, "bob") and desk.press("beta") is not beta and desk.shows(beta, "bob")


def test_craft_conductor_opened_again_without_an_invite(desk):
    """That page goes to Servers you've joined; the button then opens a page for its server, and an invite is no one else's."""
    one = desk.press("game")
    assert joinui.hand_over(desk.mc, None) and one.info()["need_invite"]
    one.use_invite(BOB.code)   # (one of that list)
    desk.set_up(one)
    two = desk.press("alpha")
    assert desk.shows(one, "bob") and desk.shows(two, "alpha")
    desk.set_up(two)
    assert desk.clear() == ([("Bob's", BOB.host)], None)
