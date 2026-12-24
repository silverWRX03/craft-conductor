"""A setup that fails though everything is installed says only that, and opens the server's Dashboard (#623), in a real
browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_failed_late.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import backup

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_setup_that_failed_after_the_install_isnt_called_ready(hub_env, monkeypatch):
    hub, client = hub_env
    real = backup.prune

    def prune(folder, *a, **kw):  # (something after the install goes wrong, for the servers called Late ...)
        if "late" in Path(folder).parent.name:
            raise OSError("the backups can't be read")
        return real(folder, *a, **kw)
    monkeypatch.setattr(backup, "prune", prune)
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_failed_late.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    for sid in ("late-friends", "late-phones"):
        d = hub.get(sid)
        assert d.m.lock.installed and not d.last_job["ok"], d.last_job  # (it's this failure that was looked at)
