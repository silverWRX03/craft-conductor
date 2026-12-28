"""The Cloudflare tunnel that closed by itself after its hours, in a real browser (optional, like test_ui_browser.py):
the Away from home card says when it closed (#323).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_tunnel_closed.py
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from craft_conductor import cloudflare

from test_remote import STRONG

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_card_says_the_tunnel_closed_after_its_hours(hub_env, monkeypatch):
    hub, client = hub_env
    tools = hub.ui.doors.tools()   # (cloudflared, as if downloaded and checked)
    cloudflare.program_path(tools).write_bytes(b"cloudflared")
    (tools / cloudflare.STATE).write_text(json.dumps({"version": "2026.10.1", "sha256": cloudflare._sha256(cloudflare.program_path(tools))}))
    monkeypatch.setattr(cloudflare, "_check", lambda path, check=None: None)
    closed = time.time() - 60
    hub.ui.doors.quick_closed = closed
    shown = time.strftime(":%M", time.localtime(closed))  # (the browser's own 12- or 24-hour clock)
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_tunnel_closed.cjs")), client.base, STRONG],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    text = result.stdout.strip().splitlines()[-1]
    assert f"after {cloudflare.HOURS} hours: the control panel is off the internet again." in text, text
    assert text.startswith("Closed at ") and shown in text, (shown, text)


def test_the_card_says_that_the_tunnel_stopped_while_its_open(hub_env, monkeypatch, tmp_path):
    """The page went on showing the address of a tunnel that was gone (#823)."""
    from test_web import wait_for
    hub, client = hub_env
    state, asked = {"running": True, "address": "https://not-a-real-one.trycloudflare.com", "error": ""}, []
    was = hub.ui.doors.quick_info

    def info():
        asked.append(1)
        return {**was(), "installed": True, "starting": False, "ends": time.time() + 3600, "closed": 0, **state}
    monkeypatch.setattr(hub.ui.doors, "quick_info", info)
    go = tmp_path / "go"
    p = subprocess.Popen([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_tunnel_closed.cjs")), client.base, STRONG, "stops", str(go)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        wait_for(lambda: go.exists() or p.poll() is not None, 90)  # (its address is on the page)
        state.update(running=False, address="", error="The Cloudflare tunnel stopped.")
        said = p.communicate(timeout=120)[0]
    finally:
        p.kill()
    assert p.returncode == 0 and asked, said
