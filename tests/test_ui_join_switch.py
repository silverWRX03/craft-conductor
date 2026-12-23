"""The friend's page, going from one server to another in the same page (#475, #476), in a real browser
(optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_switch.py

A second server is set up with a name typed for it, then Servers you've joined, then Update on the first
server: its own name heads the page and the Progress box holds only its own setup. Updating the second one
again starts with the launchers it was set up with ticked.
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import clipboard, join, joinui

from test_friends import pack
from test_web import wait_for

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_another_server_in_the_same_page_has_its_own_name_log_and_launchers(tmp_path, http, monkeypatch):
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    mc = tmp_path / ".minecraft"
    one = join.Invite("one.example.com", 8766, "G" * 24, "F" * 43)
    two = join.Invite("two.example.com", 8766, "H" * 24, "F" * 43)
    joinui.remember(mc, "A Minecraft Server", one.code, "", "server-one")
    http.json["https://one.example.com:8766/join/" + "G" * 24 + "/pack.json"] = pack(name="A Minecraft Server", server_id="server-one")
    http.json["https://two.example.com:8766/join/" + "H" * 24 + "/pack.json"] = pack(name="A Minecraft Server", server_id="server-two")
    installed = []

    def fake_targets(self, p, targets, **kw):
        installed.append((p["name"], sorted(targets)))
        return [{"launcher": t, "label": t, "ok": True, "message": "ok"} for t in targets]
    monkeypatch.setattr(join.Joiner, "run_targets", fake_targets)
    ui = joinui.JoinUI(two, mc_dir=mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    url = ui.start()
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_switch.cjs")), url],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        assert result.returncode == 0, result.stdout + result.stderr
        wait_for(lambda: len(installed) >= 2)
    finally:
        ui.stop()
    assert installed[0] == ("A Minecraft Server (2)", ["minecraft"])
    assert installed[1][0] == "A Minecraft Server"


def test_progress_lines_belong_to_one_setup_and_the_launchers_are_remembered(tmp_path, http, monkeypatch):
    """The Progress box shows the current setup only, also after a reload (#475); what a server was set up
    with is remembered for its Update (#476)."""
    from craft_conductor import clipboard as _c
    monkeypatch.setattr(_c, "invite", lambda: None)
    mc = tmp_path / ".minecraft"
    inv = join.Invite("one.example.com", 8766, "G" * 24, "F" * 43)
    http.json["https://one.example.com:8766/join/" + "G" * 24 + "/pack.json"] = pack(name="Alpha", server_id="server-one")
    monkeypatch.setattr(join.Joiner, "run_targets", lambda self, p, targets, **kw: [{"launcher": t, "ok": True} for t in targets])
    ui = joinui.JoinUI(inv, mc_dir=mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.load_pack()
    assert ui.setup_launchers() == []  # (never set up here: the usual default)
    ui.setup(["minecraft"], name="Alpha")
    wait_for(lambda: not ui.running and ui.lines and ui.lines[-1] == "Finished.")
    first_run, first = ui.run_id, list(ui.lines)
    assert any("Alpha" in x for x in first)
    ui.setup(["minecraft"], name="Alpha")
    wait_for(lambda: not ui.running and ui.run_id == first_run + 1 and ui.lines and ui.lines[-1] == "Finished.")
    assert len(ui.lines) == len(first)  # (not the first setup's lines and its own)
    assert joinui.remembered(mc)[0]["launchers"] == ["minecraft"]
    assert ui.info()["setup_launchers"] == ["minecraft"]
