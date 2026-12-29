"""Start, Stop and Restart in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_power_buttons.py

A double-click on each counts once: one request, no "busy: start is running" error beside the
result, and Stop (with nobody connected) asks nothing.
"""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("gave_up", [False, True])
def test_power_buttons_count_once(hub_env, gave_up):
    """One that Craft Conductor gave up on is off too, and an update starts it: Stop, which keeps it off, was greyed out (#840)."""
    hub, client = hub_env
    hub.get("alpha").gave_up = gave_up
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_power_buttons.cjs")), client.base, *["gave up"] * gave_up],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
