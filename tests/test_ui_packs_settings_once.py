"""Which settings a modpack has its own of is said when the server is next opened, once, to who pressed Create my server and left
the setup page (#658), in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_packs_settings_once.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import access
from craft_conductor.daemon import Daemon

from test_access import STRONG, owner_ready
from test_remote import invite
from test_setup_again import MINE, SAID, THEIRS, pack, setup  # noqa: F401 (the fixture)
from test_web import wait_for

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("what", ["left", "open in a tab"])
def test_what_a_modpack_set_is_said_once(setup, http, modrinth, monkeypatch, tmp_path, what):  # noqa: F811
    owner_ready(setup.hub, setup.c)
    mine = {**MINE, "properties": {k: v for k, v in MINE["properties"].items() if k != "white-list"}}  # (off, it'd be asked about)
    setup.first_try("late", **{**pack(http, modrinth, **{"server.properties": THEIRS + "server-ip=10.9.8.7\na-mods.token=not-a-real-one\n"}), **mine})
    viewer, _ = invite(setup.hub, setup.c, "Vivian", {setup.sid: sorted(access.PRESETS["viewer"])})
    go, check = tmp_path / "go", Daemon.check_only

    def held(d):  # (it takes as long as the page needs to be left)
        wait_for(go.exists, 60)
        return check(d)
    monkeypatch.setattr(Daemon, "check_only", held)
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_packs_settings_once.cjs")), setup.c.base, setup.sid,
                             STRONG, str(go), what, viewer.cookie],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == [
        *SAID, "server-ip: the modpack has 10.9.8.7, an address that this computer doesn't have, so it's left out.",
        "a-mods.token: the modpack has its own."]  # (no page has these, #731, #820)
