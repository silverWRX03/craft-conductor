"""The Home page says why a server's start failed, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_home_failures.py

A start pressed on a server's card that was refused or failed said nothing: only the server's own pages told why (#642).
"""
import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")

TAKEN = "port 25565 is already used by Beta, which is running; stop it first, or give this server another port in its Settings"


@pytest.mark.parametrize("who", ["owner", "phone"])
def test_home_says_why_a_start_failed(hub_env, who):
    """The owner on a computer; someone invited for this server only, on a phone."""
    hub, client = hub_env
    d, starts = hub.get("alpha"), []
    d.last_job = {"name": "start", "ok": False, "message": "an old failure", "finished": time.time() - 60}

    def start(keep=None):   # (the third one takes a while to fail, the last one goes well)
        starts.append(keep)
        if len(starts) == 3:
            time.sleep(4)
            raise RuntimeError("the server stopped while starting")
        if len(starts) == (5 if who == "phone" else 6):
            return "started"
        raise RuntimeError(TAKEN)
    d.start_kept_on = start
    if who == "phone":
        hub.ui.host = "0.0.0.0"   # (as if restarted with access from other devices on: people can be invited)
        token, _ = hub.ui.users.invite("Sam", {"alpha": ["status.view", "server.power"]}, time.time())
        hub.ui.users.accept(token, "sam", "Sam-Strong-Pass-4", time.time())
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_home_failures.cjs")), client.base, who],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
