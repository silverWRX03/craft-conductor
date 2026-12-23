"""Removing a pack mod on the setup page, or taking its removal back with Undo, checks the pack again (#471),
in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_pack_recheck.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import packupdate

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("source", ["modrinth", "curseforge"])
def test_removing_a_pack_mod_checks_the_pack_again(hub_env, source):
    hub, client = hub_env
    d = hub.get("main")
    ids = ("PROJAAAA", "PACKV001", "KEEPMODA", "KEEPV001") if source == "modrinth" else ("1234567", "7654321", "1111111", "2222222")
    packupdate.record(d.m.config.root, source, ids[0], ids[1], "Test Pack 1.0", {f"{source}:{ids[2]}": ids[3]}, [], {}, {})
    d.m.reload_config()
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_pack_recheck.cjs")), client.base, source],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1])["modpack_exclude"] == ["mods/cut-1.0.jar"]

