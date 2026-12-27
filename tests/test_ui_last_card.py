"""New server, Quick start: only the last card pressed counts, however late the first one's answers come (#787). Optional
browser check, like test_ui_browser.py.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_last_card.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
SMOOTH = ["ferrite-core", "krypton", "lithium"]


def test_only_the_last_card_counts(hub_env):
    hub, client = hub_env
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_last_card.cjs")), client.base],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    out = json.loads(r.stdout)
    started = lambda name: [f"Starting point: {name}."]  # noqa: E731
    two = {"card": "Smooth survival", "loader": "fabric", "minecraft": "latest", "memory": 3, "mods": SMOOTH, "said": started("Smooth survival")}
    assert out["mods, then mods"] == two
    assert out["the newest Minecraft, then mods"] == two
    assert out["mods, then none"] == {"card": "Vanilla Minecraft with friends", "loader": "vanilla", "minecraft": "latest", "memory": 3,
                                      "mods": [], "said": started("Vanilla Minecraft with friends")}
    assert out["the same card twice"] == two
    # What's chosen by hand after the card stays, and the card's own mods are all there at once.
    assert out["at once"] == SMOOTH
    assert out["by hand"] == {**two, "minecraft": "26.2", "mods": ["ferrite-core", "lithium", "mine"]}
    assert out["another type by hand"] == {**two, "card": None, "loader": "vanilla", "mods": [], "said": []}
    assert out["the page left"] == two
    assert out["a modpack"] == {**two, "card": None, "minecraft": "26.3", "mods": [], "pack": "Big Pack", "said": ["Modpack loaded: Big Pack"]}
