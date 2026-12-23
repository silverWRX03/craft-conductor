"""A failed modpack setup opened again keeps the pack's mods removed by hand (#395), with no script error
while the page's choices load after the failed setup's message (#396), in a real browser (optional, like
test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_reopened_pack.py
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from craft_conductor import packupdate

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_failed_pack_setup_opened_again_keeps_its_removed_mods(hub_env):
    hub, client = hub_env
    d = hub.get("main")  # (the unfinished server, made from a pack with one mod removed by hand)
    packupdate.record(d.m.config.root, "modrinth", "PROJAAAA", "PACKV001", "Test Pack 1.0", {"modrinth:KEEPMODA": "KEEPV001"},
                      ["modrinth:CUTMODAA"], {}, {})
    d.m.reload_config()
    d.last_job = {"name": "set up server", "ok": False, "message": "the server stopped while starting", "finished": time.time()}
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_reopened_pack.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    sent = json.loads(result.stdout.strip().splitlines()[-1])
    assert sent["modpack_version"] == "PACKV001"
    assert sent["modpack_exclude"] == ["mods/cut-1.0.jar"]
