"""A server set up in several launchers: each has its own version of it (#771)."""

import pytest

from craft_conductor import join, joinui, launchers

from test_friends import pack
from test_friends_app import mod
from test_web import wait_for

INVITE = join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43)
URL = f"{INVITE.url}/pack.json"


@pytest.fixture
def friend(tmp_path, http, monkeypatch):
    (tmp_path / "prism" / "instances").mkdir(parents=True)
    (tmp_path / "out").mkdir()
    install = launchers.install_prism

    class Friend:
        mc, broken = tmp_path / ".minecraft", False

        def server(self, version):
            http.json[URL] = pack(name="Srv", mods=[mod(http, "AAA", version)])

        def window(self):
            ui = joinui.JoinUI(INVITE, mc_dir=self.mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path / "out")
            ui.load_pack()
            return ui

        def ticked(self):
            return sorted(self.window().info()["setup_launchers"])

        def update(self, *targets, broken=False):
            self.broken = broken
            ui = self.window()
            ui.setup(list(targets or self.ticked()))
            wait_for(lambda: not ui.running and ui.results, timeout=20)
            return {r["launcher"]: r["ok"] for r in ui.results}

        def entry(self):
            [x] = joinui.remembered(self.mc)
            return x

        def changed(self):
            [s] = joinui.JoinUI(None, mc_dir=self.mc, http=http).check_remembered()
            return s["changed"]
    f = Friend()

    def install_prism(*a):
        if f.broken:
            raise join.JoinError("in use, say")
        return install(*a)
    monkeypatch.setattr(launchers, "install_prism", install_prism)
    f.server("1.0")
    return f


def test_one_that_failed_is_offered_again(friend):
    assert friend.update("prism", "modrinth") == {"prism": True, "modrinth": True}
    assert not friend.changed() and friend.ticked() == ["modrinth", "prism"] and "digests" not in friend.entry()
    old = friend.entry()["digest"]
    friend.server("2.0")
    assert friend.changed() and friend.ticked() == ["modrinth", "prism"]
    assert friend.update(broken=True) == {"prism": False, "modrinth": True}
    assert friend.changed() and friend.ticked() == ["prism"]
    assert friend.entry()["digest"] == old  # (an older version, which knows only that one, says changed too)
    assert friend.update(broken=True) == {"prism": False} and friend.changed() and friend.ticked() == ["prism"]
    assert friend.update() == {"prism": True}
    assert not friend.changed() and friend.ticked() == ["modrinth", "prism"] and "digests" not in friend.entry()
    friend.server("3.0")
    assert friend.changed() and friend.ticked() == ["modrinth", "prism"]


def test_one_that_never_worked_is_offered_until_its_unticked(friend):
    assert friend.update("prism", "modrinth", broken=True) == {"prism": False, "modrinth": True}
    assert friend.changed() and friend.ticked() == ["prism"]
    assert friend.update("modrinth") == {"modrinth": True}
    assert not friend.changed() and friend.ticked() == ["modrinth"]


def test_a_list_of_an_older_version(friend):
    """It has one digest for all of them (or no launchers at all)."""
    friend.update("prism", "modrinth")
    old = friend.entry()["digest"]
    for used in (["prism", "modrinth"], None):
        joinui.remember(friend.mc, "Srv", INVITE.code, old, None, used)
        assert not friend.changed() and friend.ticked() == sorted(used or [])
        friend.server("2.0")
        assert friend.changed() and friend.update("prism", "modrinth", broken=True)["modrinth"]
        assert friend.changed() and friend.ticked() == ["prism"]
        friend.server("1.0")
        assert friend.ticked() == ["modrinth"]  # (the server went back: now the other one has something else)


def test_the_packs_files_that_couldnt_be_had_count_for_each(tmp_path):
    """#618: only the launchers that have them from before are said to have them."""
    known = {"kind": "curseforge", "name": "P", "url": "https://edge.forgecdn.net/files/1/2/p.zip", "sha1": "a" * 40}
    p, q = pack(pack_files=known), pack(pack_files={"kind": "unknown"})
    joinui.remember(tmp_path, "Srv", INVITE.code, joinui.pack_digest(p), None, ["prism"])
    joinui.remember(tmp_path, "Srv", INVITE.code, joinui.pack_digest(q), None, ["prism", "minecraft"])
    [x] = joinui.remembered(tmp_path)
    assert joinui.behind(x, p) == ["minecraft"] and joinui.behind(x, q) == []
