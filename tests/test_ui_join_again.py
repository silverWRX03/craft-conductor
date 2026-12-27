"""The friend's page in a real browser (optional, like test_ui_browser.py): when a setup fails, its button can be pressed
again, and the list of extras shows what the friend said yes to.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_again.py
"""
import os
import subprocess
import time
from pathlib import Path

import pytest

from craft_conductor import clipboard, join, joinui, launchers

from test_friends import pack

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_setup_that_failed_can_be_tried_again(tmp_path, http, monkeypatch):
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    tries = []

    def run_targets(self, p, targets, **kw):  # (the game is open at the first try, and closed at the second)
        tries.append(targets)
        time.sleep(1 if len(tries) == 1 else 3)
        return [{"launcher": x, "label": launchers.LABELS[x], "ok": len(tries) > 1, "message": "ok" if len(tries) > 1 else str(join.InUse())}
                for x in targets]
    monkeypatch.setattr(join.Joiner, "run_targets", run_targets)

    def resolve(self, data):  # (the mod site is slow at the second try: time to press another button)
        time.sleep(2 if tries else 0)
        return [], [{"id": x["id"], "name": x["name"], "kind": x["kind"], "reason": "no version for it"} for x in data["items"] if x.get("enabled", True)]
    monkeypatch.setattr(joinui.JoinUI, "_resolve", resolve)
    invite = join.Invite("one.example.com", 8766, "G" * 24, "F" * 43)
    http.json[f"{invite.url}/pack.json"] = pack(name="Alpha")
    joinui.remember(tmp_path / ".minecraft", "Alpha", invite.code, "", None, ["prism"])
    ui = joinui.JoinUI(invite, mc_dir=tmp_path / ".minecraft", http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    try:
        link = ui.start()
        ui.load_pack()
        ui.store().add("resourcepack", "FAN", "faithful", "Faithful")
        ui.store().add("mod", "MAP", "mini-map", "Mini Map")
        r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_again.cjs")), link],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        ui.stop()
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(tries) == 2
