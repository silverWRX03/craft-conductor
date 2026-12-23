"""The Backups page rebuilt its list with every status update (every two seconds): keyboard and
screen-reader users lost their place each time, and the list was asked for again and again (optional
browser check, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_backups_focus.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import backup

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("state,first_status", [("stopped", "soon"), ("running", "soon"), ("stopped", "slow")])
def test_the_backups_page_keeps_the_keyboard_focus(hub_env, state, first_status):
    """("slow": the page's first status comes after the list is drawn. The list drawn then was drawn again when it
    came, and the focus on it was lost, #505)"""
    hub, client = hub_env
    d = hub.get("alpha")
    if state == "running":  # (#474: the list was rebuilt with each status poll while the server ran)
        from test_web import wait_for
        assert client.post("/api/login", {"password": "PASSWORD"})[0] == 200
        assert client.post("/api/servers/alpha/server/start")[0] == 200
        wait_for(lambda: d.state == "running", timeout=30)
    backup.create(d.m.server_dir, d.m.config.backups.dir, "manual", [])
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_backups_focus.cjs")), client.base, state, first_status],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr


