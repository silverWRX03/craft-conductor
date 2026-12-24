"""The question before a library's Remove takes other mods with it, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_remove_library.py

With CRAFT_UI_SHOTS=<folder> it saves pictures.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

import craft_conductor
from test_removed_mods import BUG, server  # noqa: F401 (a fixture)

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
QUESTION = "{name} is needed by {names}, so removing it removes those mods too. Continue?"


@pytest.mark.parametrize("lang", ["en", "de"])
def test_it_asks_before_other_mods_go(server, lang):  # noqa: F811
    words = {} if lang == "en" else json.loads(
        (Path(craft_conductor.__file__).parent / "webui" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    question = words.get(QUESTION, QUESTION).replace("{names}", "Bad Mod, Good Mod").replace("{name}", "Shared Library")
    (server.d.m.server_dir / "blame.txt").write_text(f"sharedlib-1.0.jar|{BUG}")
    assert server.start()["problem"]
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_remove_library.cjs")), server.c.base, lang,
                             question, words.get("Remove", "Remove"), words.get("Cancel", "Cancel"), os.environ.get("CRAFT_UI_SHOTS", "")],
                            capture_output=True, text=True, encoding="utf-8", timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
