"""The box on the setup page that says which mod stopped the server, and offers to move it or leave it out, in a real browser
(optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_failed_box.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import packupdate

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def look(hub_env, modrinth, http, what):
    from craft_conductor.mods.modrinth import API
    hub, client = hub_env
    modrinth.project("SVCP", "voicechat", "Simple Voice Chat")
    modrinth.version("SVCP", "2.6", ["1.21.1"], deps=["VLIB"])
    modrinth.project("VLIB", "voice-lib", "Voice Library")
    modrinth.version("VLIB", "1.0", ["1.21.1"])
    http.json[f"{API}/search"] = {"total_hits": 1, "hits": [{"project_id": "SVCP", "slug": "voicechat", "title": "Simple Voice Chat", "description": "",
                                                             "downloads": 1, "versions": ["1.21.1"], "client_side": "required", "server_side": "required"}]}
    d = hub.get("main")
    packupdate.record(d.m.config.root, "modrinth", "PROJAAAA", "PACKV001", "Test Pack 1.0", {"modrinth:SVCP": "SVCV001"}, [], {}, {})
    d.m.reload_config()
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_failed_box.cjs")), client.base, what],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_a_mod_thats_in_the_pack_and_picked_too_is_moved_with_one_press(hub_env, modrinth, http):
    sent = look(hub_env, modrinth, http, "both")
    assert sent["modpack_exclude"] == ["mods/voicechat.jar"] and "voicechat" in sent["client_mods"], sent
    assert not sent["mods"] + sent["optional_mods"], sent


@pytest.mark.parametrize("what", ["opened again", "a choice"])
def test_the_box_stays(hub_env, modrinth, http, what):
    look(hub_env, modrinth, http, what)
