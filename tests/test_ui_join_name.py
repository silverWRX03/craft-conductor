"""The friend's page asks for a name when a server of the same name is set up here already (#306, #355),
in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_name.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import join, joinui

from test_friends import pack
from test_web import wait_for

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_friend_names_a_second_server_of_the_same_name(tmp_path, http):
    mc = tmp_path / ".minecraft"
    joinui.remember(mc, "A Minecraft Server", join.Invite("one.example.com", 8766, "G" * 24, "F" * 43).code, "", "server-one")
    second = join.Invite("two.example.com", 8766, "H" * 24, "F" * 43)
    http.json["https://two.example.com:8766/join/" + "H" * 24 + "/pack.json"] = pack(name="A Minecraft Server", server_id="server-two")
    ui = joinui.JoinUI(second, mc_dir=mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    installed = []
    ui.joiner.run_targets = lambda p, targets, **kw: installed.append(p["name"]) or [{"launcher": t, "ok": True} for t in targets]
    url = ui.start()
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_name.cjs")), url],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        assert result.returncode == 0, result.stdout + result.stderr
        wait_for(lambda: installed)
    finally:
        ui.stop()
    assert installed == ["Sam's server"]
