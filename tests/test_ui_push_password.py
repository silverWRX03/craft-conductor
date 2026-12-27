"""After a new password, the browser it was changed in keeps its notifications without a reload, and one where they
were off stays off; a paired phone turns its own on again when it's opened. In a real browser (optional, like
test_ui_browser.py), with a stand-in for its push service.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_push_password.py
"""
import os
import subprocess
import time
from pathlib import Path

import pytest

from test_hub import login
from test_push import phone

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_notifications_after_a_new_password(hub_env):
    hub, client = hub_env
    login(client)
    assert client.post("/api/auth/change", {"mode": "password", "secret": "Owner-Strong-Pass-1"})[0] == 200
    token, _ = hub.ui.users.invite("Sam", {"alpha": ["status.view"]}, time.time())
    hub.ui.users.accept(token, "sam", "Sam-Strong-Pass-4", time.time())
    token, _ = hub.ui.users.invite("Alex", {"alpha": ["status.view"]}, time.time())
    alex = hub.ui.users.accept(token, "alex", "Alex-Strong-Pass-4", time.time())
    _, key, auth = phone()
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_push_password.cjs")), client.base,
                             key, auth, hub.ui.devices.new_code(time.time(), alex["id"])],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, **hidden)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "paired phone: on again when opened" in result.stdout, result.stdout
