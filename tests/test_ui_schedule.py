"""The Schedule page (roadmap 45) in a real browser (optional, like test_ui_browser.py): the running hours on
a timeline, a day's sheet with drum pickers, saving, the phone's list of days, and Start outside the hours.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_schedule.py

CRAFT_UI_SHOTS=<folder> keeps its pictures there (to look at, not part of the manual's).
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_schedule_page(hub_env):
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_schedule.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    sent = json.loads(result.stdout.strip().splitlines()[-1])
    cfg = hub.get("alpha").m.config.schedule
    assert cfg.hours_on is True and "mon 18:00-23:00" in cfg.hours and "sat 10:00-24:00" in cfg.hours
    assert "sun 11:00-22:00" in cfg.hours  # (Sunday's sheet: its start moved an hour with the drum)
    assert cfg.restart == "0 4 * * 1,2,3,4,5" and cfg.backup == "0 */6 * * *"
    assert sent == {"keep": "stop"}
