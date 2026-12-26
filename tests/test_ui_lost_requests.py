"""A request that the control panel opens with gets lost, or isn't answered, in a real browser (#686): the words of its
language (it stayed in English, or blank) and how one signs in (the PIN, the passkey and "Pair with a code" were missing).
Optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_lost_requests.py
"""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_page_opens_whole_all_the_same(hub_env):
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_lost_requests.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
