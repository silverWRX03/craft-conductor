"""The Settings page on newer Minecraft, in a browser: the switches that are game rules now (#725), and the two that do
nothing any more (#740). Skipped unless CRAFT_UI_NODE and CRAFT_UI_PLAYWRIGHT are set (see test_ui_rights.py)."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from test_access import owner_ready
from test_game_settings import BASE, RULES, new_minecraft, rules_in  # noqa: F401 (new_minecraft: a fixture)
from test_remote import STRONG
from test_web import wait_for

NODE, PLAYWRIGHT = os.environ.get("CRAFT_UI_NODE"), os.environ.get("CRAFT_UI_PLAYWRIGHT")
pytestmark = pytest.mark.skipif(not (NODE and PLAYWRIGHT), reason="needs Node and Playwright")
GAME_RULES = ("Players can hurt each other (PvP)", "Spawn monsters", "Allow the Nether", "Enable command blocks")


def look(c, *what):
    r = subprocess.run([NODE, str(Path(__file__).with_name("ui_game_settings.cjs")), c.base, STRONG, *what], capture_output=True, text=True,
                       encoding="utf-8", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return json.loads(r.stdout)


def test_the_switches_are_the_games(hub_env, new_minecraft):  # noqa: F811
    d, c, folder = new_minecraft
    owner_ready(hub_env[0], c)
    on = look(c, "flip")
    assert on[GAME_RULES[0]] == ["off", "open", ""], on
    assert all(on[name] == ["on", "open", ""] for name in GAME_RULES[1:]), on
    assert rules_in(folder) == {**RULES, "pvp": "false"} and "Settings saved" in on["toasts"]
    for name in ("Spawn animals", "Spawn villagers"):
        assert on[name][1:] == ["greyed", "Does nothing any more in this Minecraft version."]
    assert c.post(BASE + "/server/stop")[0] == 200
    wait_for(lambda: d.state == "stopped")
    off = look(c, "look")
    assert all(off[name][:2] == ["unknown", "greyed"] and off[name][2].startswith("Start the server") for name in GAME_RULES), off
    assert off["Allow flying (needed by some mods; otherwise flyers get kicked)"][1] == "open"
