"""Cloud backups (roadmap 40) in a real browser (optional, like test_ui_browser.py), on a pretend cloud
(test_cloud.FakeRclone): connecting in Craft Conductor settings → Folders (the services, the S3 form, signing in
with the link and the address pasted back), then a server's Backups page with each copy's state, the backups
in the cloud with Download, the cloud in Backup settings, and a sign-in that stopped working.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_cloud.py

CRAFT_UI_SHOTS=<folder> keeps its pictures there (to look at, not part of the manual's).
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import cloud
from test_cloud import FakeRclone, tools_with_rclone

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def browse(client, phase):
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_cloud.cjs")), client.base, phase],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr


def test_cloud_backups_in_the_browser(hub_env, tmp_path):
    hub, client = hub_env
    fake = FakeRclone()
    tools = tools_with_rclone(tmp_path / "tools")
    c = hub._cloud = cloud.Cloud(hub.state_dir, lambda: tools, hub.http, run=fake.run, popen=fake.popen, get=fake.get)

    # Connecting: Google Drive, signed in from "another device" (the address pasted back).
    browse(client, "connect")
    assert c.connected() and c.label() == "Google Drive" and c.signin.token == ""
    # The page the browser ends on is Craft Conductor's, in the page's language, with a button back to it (#530)
    page = (c.dir / cloud.END_PAGE).read_text(encoding="utf-8")
    assert 'lang="en"' in page and f'<a id="back" href="{client.base.rstrip("/")}/">' in page

    # A server copying there: four backups here, each copy in another state, and two only in the cloud.
    d = hub.get("alpha")
    from craft_conductor import backup
    folder = d.m.config.backups.dir
    for label in ("nightly", "before mod updates", "scheduled", "before the castle"):
        backup.create(d.m.config.root, folder, label, [])
    names = sorted((p.name for p in folder.glob("*.tar.gz")), reverse=True)
    assert len(names) == 4
    root = str(d.m.config.root)
    c.status[(root, names[0])] = {"state": "uploading", "pct": 45}
    c.status[(root, names[1])] = {"state": "done", "time": 0}
    c.status[(root, names[2])] = {"state": "waiting"}
    c.status[(root, names[3])] = {"state": "failed", "error": "Google Drive is full: free up space or lower Copies to keep there"}
    there = f"{cloud.FOLDER}/{cloud.safe_name(d.m.config.root.name)}"
    fake.files[f"{there}/{names[1]}"] = (folder / names[1]).read_bytes()
    fake.files[f"{there}/20261118-041700-before-nether-hub.tar.gz"] = b"x" * 15_400_000
    fake.files[f"{there}/20261110-041700-scheduled.tar.gz"] = b"y" * 14_100_000
    c.space = {"total": 15_000_000_000, "used": 1_400_000_000, "free": 13_600_000_000}
    browse(client, "backups")
    assert d.m.config.backups.cloud and d.m.config.backups.cloud_keep == 12
    assert (folder / "20261118-041700-before-nether-hub.tar.gz").is_file()  # (Download)

    # The sign-in stopped working: Paused, Sign in again.
    c.problem = "Google Drive: the sign-in stopped working."
    browse(client, "paused")
