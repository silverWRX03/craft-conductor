"""Switching off "Allow access from phones and other computers" with Tailscale still on, in a real browser (#569): the
page says that Tailscale still lets devices in, with its Stop button beside it, in the page's language.
Optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_ways_in.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import tailscale

from test_remote import STRONG

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_way_in_left_open_is_said_with_its_stop_button(hub_env, monkeypatch):
    hub, client = hub_env
    stopped = []
    monkeypatch.setattr(tailscale, "unserve", lambda funnel=False: stopped.append(funnel) or True)
    hub.ui.doors.tailscale_on("pc.example-tailnet.ts.net", False, lambda port, funnel: {"ok": True})
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_ways_in.cjs")), client.base, STRONG],
                            capture_output=True, text=True, encoding="utf-8", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    assert stopped == [False] and hub.ui.doors.ways_in() == []
