"""A request that gets no answer, in a real browser (#559): the note says Craft Conductor didn't answer, in the page's
language, not the browser's own "Failed to fetch"; and reloading the page while one is on its way says nothing.
Optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_no_answer.py
"""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_no_answer_is_said_in_the_language_and_leaving_says_nothing(hub_env):
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_no_answer.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_friends_page_says_that_the_links_are_on_the_way(hub_env):
    """After a big modpack's setup they took half a minute, and the page said nothing (#833)."""
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_links_on_the_way.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr


def test_no_answer_at_all_is_said_and_a_slow_one_waited_for(hub_env):
    """With a VPN on, a phone without a connection gets no answer and no error either (#567). And a cloud sign-in
    that ran out of time says so (#565)."""
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_no_answer_at_all.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
