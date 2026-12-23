"""The Server icon card and the Discord webhook help link, in a real
browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_server_icon.py
"""
import os
import struct
import subprocess
from pathlib import Path

import pytest

from test_server_icon import png

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_icon_card_and_the_webhook_link(hub_env, tmp_path):
    hub, client = hub_env
    picture = tmp_path / "wide.png"
    picture.write_bytes(png(100, 50))
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_server_icon.cjs")),
                             client.base, str(picture)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    saved = (hub.get("alpha").m.server_dir / "server-icon.png").read_bytes()
    assert saved.startswith(b"\x89PNG") and struct.unpack(">II", saved[16:24]) == (64, 64)
