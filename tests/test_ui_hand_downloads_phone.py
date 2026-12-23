"""The owner on a phone while a server's setup waits for a mod downloaded by hand, in a real browser
(optional, like test_ui_browser.py): only the parts that apply on another device, and room for the
list (#361).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_hand_downloads_phone.py
"""
import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_on_a_phone_the_panel_leaves_the_computers_downloads_out(hub_env):
    hub, client = hub_env
    d = hub.get("main")   # (never set up: its setup is pending)
    d.job = {"name": "set up server", "started": time.time() - 30, "can_stop": False}
    d.last_check = {"checked_at": time.time(), "installed": None, "latest": "1.21.1", "target": "1.21.1", "fingerprint": None,
                    "loader_version": None, "up_to_date": False, "changes": [], "dropped": [], "blocked": [],
                    "manual": [{"name": "Player Animation Library", "filename": "player-animation-lib-fabric-1.2.8.jar",
                                "url": "https://www.curseforge.com/minecraft/mc-mods/playeranimator/download/1", "sha1": "a" * 40}]}
    d.waiting_for_manual = True
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_hand_downloads_phone.cjs")),
                                 client.base], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    finally:
        d.job, d.waiting_for_manual = None, False
    assert result.returncode == 0, result.stdout + result.stderr
