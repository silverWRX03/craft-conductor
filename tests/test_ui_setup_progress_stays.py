"""The setup page keeps showing that the server is being made, whatever answer comes in late (#690), in a real browser
(optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_setup_progress_stays.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor.daemon import Daemon
from craft_conductor.manager import UpgradeError

from test_access import STRONG, owner_ready
from test_remote import PERSON_PASSWORD, invite
from test_setup_again import pack, setup  # noqa: F401 (the fixture)
from test_web import wait_for

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


FAILS = ("another window", "fails at once", "the button's answer late", "the first look late", "the end beside the job", "another job after it",
         "without the form")


@pytest.mark.parametrize("what", ["the first answer", "the next one lost", "opened again", "the lists", "no job known", *FAILS])
def test_the_progress_stays_until_its_done(setup, http, modrinth, monkeypatch, tmp_path, what):  # noqa: F811
    owner_ready(setup.hub, setup.c)
    setup.first_try("late", **(pack(http, modrinth) if what == "the lists" else {"port": 25599}))
    go, check = tmp_path / "go", Daemon.check_only

    def held(d):  # (it takes as long as the page needs)
        wait_for(go.exists, 60)
        if what in FAILS:  # (that try fails as well, with words of its own)
            raise UpgradeError("the second try broke")
        return check(d)
    monkeypatch.setattr(Daemon, "check_only", held)
    if what in ("fails at once", "the button's answer late"):
        go.touch()
    if what == "without the form":
        invite(setup.hub, setup.c, "Sam", {setup.sid: ["status.view", "mods.manage"]})
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_progress_stays.cjs")), setup.c.base, setup.sid,
                             STRONG, str(go), what, PERSON_PASSWORD],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    assert setup.wait()["ok"] is (what not in FAILS)
