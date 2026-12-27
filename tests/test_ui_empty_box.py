"""A box left empty never removes what's saved, in a real browser (optional, like test_ui_browser.py; #762).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_empty_box.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from test_access import owner_ready
from test_discord import TOKEN, fake_discord
from test_remote import STRONG

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
ROLE = "888888888888888888"


def test_a_box_left_empty_asks_for_what_goes_in_it(hub_env):
    hub, c = hub_env
    owner_ready(hub, c)
    fake_discord(hub.http)
    saved = {"token": TOKEN, "bot": {"id": "999999999999999999", "name": "Stand-in bot"}, "whitelist": {"enabled": False, "mode": "allow", "role": ROLE}}
    hub._update_hub_file(lambda d: d.update(discord=saved, curseforge_api_key="x" * 40))
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_empty_box.cjs")), c.base, STRONG],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    out = json.loads(r.stdout)
    first = "Paste the bot token first."
    assert out["token"] == {"said": first, "focus": "Bot token", "spaces": first, "sent": []}
    assert out["key"] == {"said": "Paste your CurseForge API key first.", "sent": []}
    # (the role that was picked stays, or anyone in that Discord server would be let in)
    assert out["role"]["picked"] == "The role you picked before"
    assert out["role"]["sent"] == [["/api/hub/discord/whitelist", {"enabled": True, "mode": "allow", "role": ROLE}]]
    now = hub._hub_file()
    assert now["discord"] == saved and now["curseforge_api_key"] == "x" * 40
