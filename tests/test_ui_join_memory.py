"""The friend's page starts with the memory they chose before (#772), in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_memory.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import clipboard, join, joinui

from test_friends import pack

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("own, starts", [(None, "4"), (7, "7")])
def test_the_memory_starts_at_the_friends_choice(tmp_path, http, monkeypatch, own, starts):
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    got = []
    monkeypatch.setattr(join.Joiner, "run_targets", lambda self, p, targets, **kw: got.append(p["memory_gb"]) or [
        {"launcher": t, "label": t, "ok": True, "message": "ok"} for t in targets])
    invite = join.Invite("one.example.com", 8766, "G" * 24, "F" * 43)
    http.json[f"{invite.url}/pack.json"] = pack(name="Alpha", memory_gb=4)
    joinui.remember(tmp_path / ".minecraft", "Alpha", invite.code, "", None, ["prism"], **({"memory_gb": own} if own else {}))
    ui = joinui.JoinUI(invite, mc_dir=tmp_path / ".minecraft", http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    try:
        r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_memory.cjs")), ui.start()],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        ui.stop()
    assert r.returncode == 0, r.stdout + r.stderr
    said = json.loads(r.stdout)
    assert said["starts"] == starts and said["suggested"] == "4 GB (suggested by the server)" and got == [int(starts)]
