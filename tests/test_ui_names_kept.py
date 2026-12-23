"""A server's name is shown as it is in other languages, even one that is also a text the page translates
(a server called "A Minecraft server", the setup's default name), in a real browser (#509), on every page (#553); and the Servers
page's closing-tab note is all in that language (#510). Optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_names_kept.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor.properties import write_properties

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_a_server_called_like_a_text_keeps_its_name(hub_env):
    hub, client = hub_env
    write_properties(hub.get("alpha").m.server_dir / "server.properties", {"motd": "A Minecraft server"})
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_names_kept.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "alpha" in hub.daemons  # (the window was only looked at)


def test_the_pages_say_it_in_the_language_and_keep_names(hub_env):
    """In Spanish: the sign-in page's help line (#539), a job on a server's card (#537), the server's name in
    Settings → Connections (#540), About & updates' licenses and services (#533, #534), the Help page's "or"
    (#536), a mod's own description in the mod browser (#538), and a server's notice in the bell (#549): see
    ui_translated_pages.cjs."""
    import time
    from craft_conductor.mods.modrinth import API
    hub, client = hub_env
    write_properties(hub.get("alpha").m.server_dir / "server.properties", {"motd": "A Minecraft server"})
    hub.http.json[f"{API}/search"] = {"total_hits": 1, "hits": [
        {"project_id": "MENU", "slug": "modmenu", "title": "Mod Menu", "author": "Prospector",
         "description": "Adds a mod menu to view the list of mods you have installed.",
         "project_type": "mod", "downloads": 100, "server_side": "optional", "client_side": "required"}]}
    d = hub.get("alpha")
    # (what hub.whitelist_when_reachable sends, through the server's notifier to the bell)
    d.m.notifier.send("The whitelist of A Minecraft server is now on, because it can be reached from the internet "
                      "(playit.gg is chosen for friends outside). Add your friends on the Players page.")
    assert d.ops.acquire(blocking=False)  # (busy with a backup, as far as the pages can tell)
    d.job = {"name": "backup", "started": time.time()}
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_translated_pages.cjs")),
                                 client.base], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    finally:
        d.job = None
        d.ops.release()
    assert result.returncode == 0, result.stdout + result.stderr

