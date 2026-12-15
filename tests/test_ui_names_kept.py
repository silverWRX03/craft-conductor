"""A server's name is shown as it is in other languages, even one that is also a text the page translates
(a server called "A Minecraft server", the setup's default name), in a real browser (#509); and the Servers
page's closing-tab note is all in that language (#510). Optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_names_kept.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor.properties import write_properties

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_server_called_like_a_text_keeps_its_name(hub_env):
    hub, client = hub_env
    write_properties(hub.get("alpha").m.server_dir / "server.properties", {"motd": "A Minecraft server"})
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_names_kept.cjs")), client.base],
                            capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "alpha" in hub.daemons  # (the window was only looked at)
