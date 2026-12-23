"""The Dashboard's box when mods are missing, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_missing_mods.py

With CRAFT_UI_SHOTS=<folder> it saves pictures.
"""
import os
import subprocess
from pathlib import Path

import pytest

from test_missing_mods import jar, server  # noqa: F401 (a fixture)

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("which, needs", [("all", ["balm", "shogi"]), ("left", ["balm", "nowhere"])])
def test_the_box_names_and_adds_every_missing_mod(server, which, needs):  # noqa: F811
    (server.mods / "waystones.jar").write_bytes(jar("waystones", "Waystones", needs=needs))
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_missing_mods.cjs")), server.c.base, which,
                             os.environ.get("CRAFT_UI_SHOTS", "")],
                            capture_output=True, text=True, encoding="utf-8", timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
