"""A server whose setup failed is opened again at its Setup page (#613), in a real browser (optional, like
test_ui_browser.py): nothing changed there, it's made as first chosen.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_again.py
"""
import json
import os
import subprocess
import tomllib
from pathlib import Path

import pytest

from craft_conductor import backup
from craft_conductor.http import HttpError
from craft_conductor.properties import read_properties

from test_setup_again import MINE, SAID, THEIRS, WORLD, pack, setup  # noqa: F401 (the fixture)
from test_world import zip_bytes

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
CHOSEN = {
    "loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "port": 25590, "difficulty": "hard", "gamemode": "creative",
    "max_players": 5, "memory_gb": 3, "mods": ["betamod"], "mod_channels": {"betamod": "beta"}, "friends": True,
    "client_mods": ["playermod"], "reach": "home", "accept_eula": True,
    "properties": {"level-seed": "424242", "hardcore": "true", "pvp": "false", "white-list": "true", "enforce-whitelist": "true", "view-distance": "7"},
}


def page(setup, what, *more):  # noqa: F811
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_again.cjs")), setup.c.base, setup.sid, what, *more],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def written(setup):  # noqa: F811
    root = setup.hub.get(setup.sid).m.config.root
    settings = tomllib.loads((root / "craft-conductor.toml").read_text(encoding="utf-8"))
    for key in ("token", "expires"):  # (each try makes its own link for friends)
        settings["client"].pop(key)
    return settings, read_properties(setup.server / "server.properties")


@pytest.fixture
def failed(setup, modrinth):  # noqa: F811
    modrinth.project("PPP", "playermod", "Player Mod", client_side="required", server_side="unsupported")
    modrinth.version("PPP", "2.0", ["1.21.1"])
    modrinth.project("BBB", "betamod", "Beta Mod")
    modrinth.version("BBB", "0.9-beta", ["1.21.1"], version_type="beta")
    return setup.first_try(**CHOSEN, local_mods=[setup.upload("mine-1.0.jar", b"PK")])


def test_nothing_changed_makes_the_server_as_first_chosen(failed):
    before = written(failed)
    assert before[1]["server-port"] == "25590" and before[1]["difficulty"] == "hard"
    failed.restart()
    got = page(failed, "nothing")
    assert got["shown"] == {"name": "Second", "players": "5", "difficulty": "hard", "gamemode": "creative", "port": 25590, "eula": True}
    assert got["answers"] == [200] and got["world"] is None
    assert got["sent"][0]["local_mods"] == [] and not got["sent"][0].get("remove_local")
    failed.wait()
    after = written(failed)
    assert after[0] == before[0]
    assert {k: after[1][k] for k in before[1]} == before[1]


def test_a_setting_put_back_to_the_usual_one_is(failed):
    failed.restart()
    page(failed, "back")
    failed.wait()
    props = written(failed)[1]
    assert (props["pvp"], props["view-distance"], props["hardcore"], props["level-seed"]) == ("true", "10", "true", "424242")


def test_the_whitelist_off_is_asked_about_on_the_next_try(setup):  # noqa: F811
    """As for a new server friends can reach (#633): kept on, nothing is made; off, it's made and stays off."""
    setup.first_try(reach="playit")
    setup.restart()
    got = page(setup, "whitelist")
    assert got["answers"] == [409, 409, 200] and got["kept"] == "true"
    assert [bool(b.get("whitelist_off_ok")) for b in got["sent"]] == [False, False, True]
    setup.wait()
    assert read_properties(setup.server / "server.properties")["white-list"] == "false" and setup.hub.whitelist_when_reachable() == []


def test_a_modpacks_own_settings_are_said_when_its_done(setup, http, modrinth):  # noqa: F811
    """What they replaced of what was chosen (#632), also at the second try, and the button goes to the server's settings."""
    setup.first_try("late", **{**pack(http, modrinth, **{"server.properties": THEIRS}), **MINE})
    setup.restart()
    got = page(setup, "pack")
    assert got["answers"] == [200] and (got["sent"][0]["difficulty"], got["sent"][0]["port"]) == ("peaceful", 25599)
    assert got["shown"] == SAID


def test_a_modpacks_own_settings_are_said_too_when_only_what_comes_after_the_install_fails(setup, http, modrinth, monkeypatch):  # noqa: F811
    """The server can be used then, so the page goes to its Dashboard: with what's wrong, and with these."""
    setup.first_try("late", **{**pack(http, modrinth, **{"server.properties": THEIRS}), **MINE})
    setup.restart()

    def prune(*a, **kw):
        raise OSError("the backups can't be read")
    monkeypatch.setattr(backup, "prune", prune)
    got = page(setup, "pack late")
    assert got["answers"] == [200] and got["shown"] == SAID
    d = setup.hub.get(setup.sid)
    assert not d.last_job["ok"] and d.m.lock.installed and not d.setup_pending


def test_the_imported_world_is_still_chosen_on_the_next_try(setup, tmp_path, monkeypatch):  # noqa: F811
    """Both tries in one visit: the first one failed before the world was brought in."""
    from craft_conductor import world
    install, tries = world.install, []

    def once(*a, **kw):
        tries.append(1)
        if len(tries) == 1:
            raise HttpError("https://api.modrinth.com/v2/version", 0, "timed out")
        return install(*a, **kw)
    monkeypatch.setattr(world, "install", once)
    zip_path = tmp_path / "Castle.zip"
    zip_path.write_bytes(zip_bytes({"Castle/level.dat": WORLD}))
    setup.sid = "main"
    got = page(setup, "world", str(zip_path))
    assert got["answers"] == [200, 200] and got["world"] == "Castle"
    setup.wait()
    assert len(tries) == 2 and setup.level() == WORLD
