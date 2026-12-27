"""New server: once a server type was picked under Custom setup, the Quick start tab did nothing any more (#788).
Optional browser check, like test_ui_browser.py.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_quick_start_tab.py
"""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("how", ["tabs", "guide"])
def test_the_quick_start_tab_shows_its_cards(hub_env, how):
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_quick_start_tab.cjs")), client.base, how],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
