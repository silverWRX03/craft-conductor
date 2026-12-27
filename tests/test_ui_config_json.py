"""A mod's .json file in the config editor, in a real browser (optional, like test_ui_browser.py; #775).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_config_json.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from test_access import owner_ready
from test_remote import STRONG

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_one_with_comments_is_saved_and_a_broken_one_isnt(hub_env):
    hub, c = hub_env
    owner_ready(hub, c)
    file = hub.get("alpha").m.server_dir / "config" / "goodmod.json"
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(b'// a comment\n{"a": 1,}\n')
    good, broken = '// a comment\n{"a": 2, /* more */ "b": [1, 2,],}\n', '// a comment\n{"a" 3}\n'
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_config_json.cjs")), c.base, STRONG, good, broken],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    out = json.loads(r.stdout)
    assert "JSON problem" not in out["opened"] and "JSON problem" not in out["good"]["status"]
    assert out["good"]["said"].startswith("Saved.") and out["good"]["questions"] == 0
    assert out["broken"]["status"].startswith("JSON problem: ") and out["broken"]["questions"] == 0
    assert out["broken"]["said"].startswith("that isn't valid JSON: ") and "line 2 column 6" in out["broken"]["said"]
    assert out["broken"]["kept"] == broken  # (what was typed is still in the editor)
    assert file.read_bytes() == good.encode()
