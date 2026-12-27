"""While one of Craft Conductor's files can't be opened, so that signing everyone out isn't finished, the sign-in page
opens and says what to do, in its language; then signing in works. In a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_sign_in_waits.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import webauth

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_sign_in_page_says_what_to_do(hub_env, tmp_path, monkeypatch):
    hub, client = hub_env
    free, real = tmp_path / "free", hub.ui.devices._read

    def read():
        if not free.exists():
            raise PermissionError(13, "in use", str(hub.ui.devices.path))
        return real()
    monkeypatch.setattr(hub.ui.devices, "_read", read)
    webauth.AuthStore(hub).reset(sign_out="everyone")
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_sign_in_waits.cjs")), client.base, str(free)],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, **hidden)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "told, then signed in" in result.stdout, result.stdout
