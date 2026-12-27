"""Deleting a server offers to remove its Windows Firewall rule, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_firewall_delete.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import config as configmod, firewall
from craft_conductor.properties import write_properties

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_rule_is_offered_after_a_delete(hub_env, monkeypatch, tmp_path):
    hub, client = hub_env
    write_properties(hub.get("alpha").m.server_dir / "server.properties", {"server-port": "25599"})
    (tmp_path / "usb").mkdir()
    configmod.set_value(hub.get("alpha").m.config.path, "backups", "copy_to", json.dumps(str(tmp_path / "usb")))
    hub.get("alpha").m.reload_config()
    hub.get("alpha").backup_now("one")  # (its copy stays when it's deleted: said in the window, #761)
    name = "Craft Conductor: Alpha (TCP 25599)"
    rule = {"action": 2, "profile": 0, "program": "Any", "protocol": "TCP", "ports": ["25599"], "package": "", "service": "Any",
            "group": "Craft Conductor", "name": name}
    removed = []
    monkeypatch.setattr(firewall, "available", lambda: True)
    monkeypatch.setattr(firewall, "read", lambda timeout=30, fresh=False: {"profiles": [], "networks": [], "rules": [rule]})
    monkeypatch.setattr(firewall, "remove", lambda names, timeout=300: removed.append(names))
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_firewall_delete.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert removed == [[name]]
    assert "alpha" not in hub.daemons
