"""A server left running from before, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_left_running.py

How many players are on isn't known then: no page shows 0 or says that the server is stopped, and Stop, Delete, Quit
and Uninstall say so (#609).
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor.java import process_mark

from test_left_running import leave, no_browser  # noqa: F401  (the fixtures)
from test_web_uninstall import uhub  # noqa: F401  (the fixture: nothing on this computer is removed)

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")

REAL_ENV = dict(os.environ)  # (the browser keeps the real home: Edge won't start in the fixture's made-up one)


def test_it_says_that_players_may_be_on(uhub, leave):  # noqa: F811
    hub, client, runner, _, _ = uhub
    pid = leave(hub.get("alpha").m.config.root)
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_left_running.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=REAL_ENV,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    assert process_mark(pid) and not runner.calls  # (only asked: nothing was stopped or removed)
