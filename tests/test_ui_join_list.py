"""Every server in Servers you've joined gets its answer (#778). The page itself in a real browser (optional, like
test_ui_browser.py):

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_list.py
"""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest

from craft_conductor import clipboard, join, joinui

from test_friends import pack
from test_web import Client


@pytest.fixture
def ui(tmp_path, http, monkeypatch):
    """Twenty servers: as many as are kept, and shown."""
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    mc = tmp_path / ".minecraft"
    for n in range(20):
        invite = join.Invite(f"s{n}.example.com", 8766, "C" * 24, "F" * 43)
        http.json[f"{invite.url}/pack.json"] = pack(name=f"S{n}")
        joinui.remember(mc, f"S{n}", invite.code, joinui.pack_digest(pack(name=f"S{n}")), None, ["prism"])
    ui = joinui.JoinUI(None, mc_dir=mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    yield ui
    ui.stop()


def test_every_server_shown_is_asked(ui, http, monkeypatch):
    now, most, lock, get = 0, 0, threading.Lock(), http.get_json

    def slow(*a, **k):
        nonlocal now, most
        with lock:
            now += 1
            most = max(most, now)
        time.sleep(0.02)
        with lock:
            now -= 1
        return get(*a, **k)
    monkeypatch.setattr(http, "get_json", slow)
    c = Client(ui.start().rstrip("/"))
    shown = [x["code"] for x in c.get("/api/info")[1]["remembered"]]
    parts = [c.get(f"/api/remembered/check?from={n}")[1]["servers"] for n in (0, 10, 20)]
    assert [len(x) for x in parts] == [10, 10, 0]
    assert [s["code"] for x in parts for s in x] == shown and len(shown) == 20
    assert all(s["changed"] is False for x in parts for s in x) and most <= 4
    assert len(c.get("/api/remembered/check?from=x")[1]["servers"]) == 10
    assert len(ui.check_remembered()) == 20


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")), reason="optional browser verification")
def test_no_server_stays_at_checking(ui):
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_list.cjs")), ui.start()],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout) == ["up to date"] * 20
