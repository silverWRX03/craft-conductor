"""The friend's page for a single-player game (+ New single-player game, then Install..., Put it in my launcher)
talks about a game, not a server (#400), in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_singleplayer.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import joinui

from test_friends import pack

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_single_player_games_page_talks_about_a_game(tmp_path, http):
    mc = tmp_path / ".minecraft"
    mc.mkdir()
    game = pack(name="Sky Islands", address="", singleplayer=True)
    ui = joinui.JoinUI(None, pack=game, mc_dir=mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    ui.joiner.run_targets = lambda p, targets, **kw: [{"launcher": t, "ok": True} for t in targets]
    url = ui.start()
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_singleplayer.cjs")), url],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        ui.stop()
