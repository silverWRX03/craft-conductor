"""What the friend's page says to do next is true for each launcher (#780), in a real browser (optional, like
test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_next.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import clipboard, join, joinui, launchers

from test_friends import pack

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
ITSELF, LISTED = "Minecraft joins the server by itself.", "Then choose Multiplayer: Alpha is in the list."


@pytest.mark.parametrize("minecraft, used, failed, says", [
    ("1.21.1", ["minecraft", "prism"], [], ITSELF),
    ("1.21.1", ["modrinth"], [], LISTED),
    ("1.21.1", ["curseforge"], [], LISTED),
    ("1.21.1", ["prism", "modrinth", "curseforge"], [], "With Prism Launcher, Minecraft joins the server by itself. "
     "With Modrinth App, CurseForge, choose Multiplayer: Alpha is in the list."),
    ("1.21.1", ["prism", "modrinth"], ["prism"], LISTED),
    ("1.19.2", ["minecraft"], [], LISTED),
    ("1.19.2", ["prism"], [], ITSELF)])
def test_what_to_do_next_is_true_for_each_launcher(tmp_path, http, monkeypatch, minecraft, used, failed, says):
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    monkeypatch.setattr(join.Joiner, "run_targets", lambda self, p, targets, **kw: [
        {"launcher": t, "label": launchers.LABELS[t], "ok": t not in failed, "message": "ok"} for t in launchers.KEYS if t in targets])
    invite = join.Invite("one.example.com", 8766, "G" * 24, "F" * 43)
    http.json[f"{invite.url}/pack.json"] = pack(name="Alpha", minecraft=minecraft)
    joinui.remember(tmp_path / ".minecraft", "Alpha", invite.code, "", None, used)
    ui = joinui.JoinUI(invite, mc_dir=tmp_path / ".minecraft", http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    try:
        r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_next.cjs")), ui.start()],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        ui.stop()
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout).partition("press Play. ")[2].partition(" If the server updates later")[0] == says
