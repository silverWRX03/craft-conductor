"""A failed setup opened again at its Setup page shows what it was made with (#359), in a real browser
(optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_reopened.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor.properties import write_properties

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_failed_setup_opened_again_keeps_its_files_and_name(hub_env):
    hub, client = hub_env
    m = hub.get("main").m  # (the unfinished server)
    m.mods_dir.mkdir(parents=True, exist_ok=True)
    (m.mods_dir / "my-own-mod-1.0.jar").write_bytes(b"PK")  # (Local files, put in by the first try)
    write_properties(m.server_dir / "server.properties", {"motd": "Weekend Survival"})
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_reopened.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    asked = json.loads(result.stdout.strip().splitlines()[-1])
    assert asked["remove_local"] == ["my-own-mod-1.0.jar"] and asked["local_mods"] == []  # (taken out on retry, never re-sent)
    assert asked["motd"] == "Weekend Survival"
