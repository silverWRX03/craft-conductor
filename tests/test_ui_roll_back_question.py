"""The question before a roll back says what the backup doesn't hold, and what that can do (#704; optional browser check,
like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_roll_back_question.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import backup, snapshots

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_question_says_what_isnt_in_the_backup(hub_env):
    hub, client = hub_env
    m = hub.get("alpha").m
    (m.server_dir / "world").mkdir(exist_ok=True)
    (m.server_dir / "world" / "level.dat").write_bytes(b"world")
    for label, holds in (("whole", None), ("noworld", ["mods", "configs", "maps"])):
        path = backup.create(m.server_dir, m.config.backups.dir, label, [], holds)
        snapshots.record(path, m)
        note = json.loads(snapshots.note_path(path).read_text(encoding="utf-8"))
        note["minecraft"] = "1.20.1"  # (as if made before an update)
        note["configs"], note["toml"] = {"config/lithium.properties": "0" * 40}, "# other settings\n"
        snapshots.note_path(path).write_text(json.dumps(note), encoding="utf-8")
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_roll_back_question.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
