"""A server's Settings saved from two tabs keeps both tabs' changes (#490), in a real browser (optional,
like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_settings_two_tabs.py
"""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_two_tabs_saving_settings_keep_each_others_changes(hub_env):
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_settings_two_tabs.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    d = hub.get("alpha")
    d.m.reload_config()
    assert d.m.config.updates.check_interval == 7 * 3600
