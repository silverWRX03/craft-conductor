"""The first-time guide (roadmap 43): shown by itself once, dismissible, started again later; the
guided server made, then the Friends page's hints, the last of which ends it."""

import json

from test_hub import login


def test_the_first_time_guide(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    # Shown by itself only while there's no server yet: someone who has one doesn't need it.
    assert c.get("/api/hub")[1]["guide"] == {"asked": True, "active": False, "made": False, "hints": []}
    from craft_conductor.daemon import Daemon
    with monkeypatch.context() as m:
        m.setattr(Daemon, "setup_pending", property(lambda self: True))
        assert c.get("/api/hub")[1]["guide"]["asked"] is False  # (the page shows it)
    # Show all options: off, and not shown again.
    g = c.post("/api/hub/guide", {"action": "skip"})[1]
    assert g["asked"] and not g["active"]
    # Started again (Help or the Servers page): from the beginning.
    g = c.post("/api/hub/guide", {"action": "start"})[1]
    assert g == {"asked": True, "active": True, "made": False, "hints": []}
    assert c.post("/api/hub/guide", {"action": "made"})[1]["made"] is True
    # The Friends page's hints, each until Got it; the last ends the guide.
    g = c.post("/api/hub/guide", {"action": "hint", "hint": "network"})[1]
    assert g["hints"] == ["network"] and g["active"]
    assert c.post("/api/hub/guide", {"action": "hint", "hint": "nope"})[0] == 400
    g = c.post("/api/hub/guide", {"action": "hint", "hint": "invite"})[1]
    assert g["hints"] == ["invite", "network"] and g["active"]
    g = c.post("/api/hub/guide", {"action": "hint", "hint": "help"})[1]  # (Help, or F1, for the page on show)
    assert g["hints"] == ["help", "invite", "network"] and not g["active"]
    assert c.get("/api/hub/guide")[1] == g
    assert c.post("/api/hub/guide", {"action": "tick", "step": "invite"})[0] == 400  # (the old checklist's)


def test_got_it_on_the_hints_at_once_keeps_each(hub_env, monkeypatch):
    """Got it on the Friends page's three hints, pressed in quick succession, came in at once: each read the saved
    hints, added its own and saved, so the last one's list left the others out and the guide didn't end (#544)."""
    import threading
    import time
    from craft_conductor import guide, hub as hubmod
    hub, _ = hub_env
    guide.act(hub, "start")
    guide.act(hub, "made")
    read = hubmod.read_hub_file

    def slow(*args, **kwargs):  # (a busy computer: the three requests overlap)
        data = read(*args, **kwargs)
        time.sleep(0.2)
        return data
    monkeypatch.setattr(hubmod, "read_hub_file", slow)
    threads = [threading.Thread(target=guide.act, args=(hub, "hint", h)) for h in guide.HINTS]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    monkeypatch.undo()
    g = guide.state(hub)
    assert g["hints"] == ["help", "invite", "network"] and not g["active"], g


def test_a_damaged_or_old_guide_in_hub_json_is_read_as_new(hub_env):
    """hub.json's guide that isn't one, or the old checklist's (ticked steps, players who joined)."""
    from craft_conductor import guide, hub as hubmod
    hub, c = hub_env
    path = hub.state_dir / hubmod.HUB_FILE
    data = json.loads(path.read_text())
    for value in (5, {"hints": 5}, {"hints": [{"a": 1}, "nope", "invite"]}, {"asked": True, "ticked": ["invite"], "joined": 3}):
        path.write_text(json.dumps({**data, "guide": value}))
        g = guide.state(hub)
        assert set(g) == {"asked", "active", "made", "hints"} and g["hints"] in ([], ["invite"])


def test_the_guide_in_a_real_browser(hub_env):
    """New server one section at a time, Show all options, and the Friends page's hints (optional,
    like test_ui_browser.py)."""
    import os
    import subprocess
    from pathlib import Path
    import pytest
    if not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")):
        pytest.skip("optional browser verification")
    hub, c = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_guide.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
