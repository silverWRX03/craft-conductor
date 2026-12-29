"""The Backups page's list of what's in the cloud shows a copy that has just finished, without a reload, in a
real browser (#512: the page stopped asking once nothing was copying, so the list kept the copies from
before). Optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_cloud_list_after_copy.py
"""
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import backup, cloud
from test_cloud import FakeRclone, connect_s3, tools_with_rclone

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


def test_the_backups_here_dont_wait_for_the_cloud(hub_env, tmp_path, monkeypatch):
    """#843: without the internet, the page showed no backup at all until the cloud's list was given up, minutes later."""
    import threading
    hub, client = hub_env
    fake, answers = FakeRclone(), threading.Event()
    tools = tools_with_rclone(tmp_path / "tools")
    c = hub._cloud = cloud.Cloud(hub.state_dir, lambda: tools, hub.http, run=fake.run, popen=fake.popen, get=fake.get)
    connect_s3(c)
    d = hub.get("alpha")
    d.m.config.backups.cloud = True
    backup.create(d.m.config.root, d.m.config.backups.dir, "nightly", [])
    name = next(p.name for p in d.m.config.backups.dir.glob("*.tar.gz"))

    def slow(root, fresh=False):
        assert answers.wait(100)
        raise cloud.CloudError("the cloud didn't answer in time")
    monkeypatch.setattr(c, "backups", slow)
    page = subprocess.Popen([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_cloud_is_slow.cjs")), client.base, name],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    try:
        said = page.stdout.readline()
        assert said.strip() == "looking", said + page.stdout.read()
        answers.set()
        page.stdin.write("answered\n")
        page.stdin.close()
        out = page.stdout.read()
        assert page.wait(timeout=120) == 0, out
    finally:
        answers.set()
        if page.poll() is None:
            page.kill()


def test_a_finished_copy_shows_in_the_cloud_list(hub_env, tmp_path):
    hub, client = hub_env
    fake = FakeRclone()
    tools = tools_with_rclone(tmp_path / "tools")
    c = hub._cloud = cloud.Cloud(hub.state_dir, lambda: tools, hub.http, run=fake.run, popen=fake.popen, get=fake.get)
    connect_s3(c)
    d = hub.get("alpha")
    d.m.config.backups.cloud, d.m.config.backups.cloud_keep = True, 2
    folder = d.m.config.backups.dir
    backup.create(d.m.config.root, folder, "nightly", [])
    name = next(p.name for p in folder.glob("*.tar.gz"))
    key = (str(d.m.config.root), name)
    c.status[key] = {"state": "uploading", "pct": 45}
    page = subprocess.Popen([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_cloud_list_after_copy.cjs")), client.base, name],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        said = page.stdout.readline()
        assert said.strip() == "uploading", said + page.stdout.read()
        # The copy finishes: it's in the cloud now, and nothing is copying any more.
        fake.files[f"my-bucket/{cloud.FOLDER}/{cloud.safe_name(d.m.config.root.name)}/{name}"] = (folder / name).read_bytes()
        c.status[key] = {"state": "done", "time": 0}
        c._lists.pop(str(d.m.config.root), None)  # (as a finished copy does: the cloud's list is asked again)
        page.stdin.write("done\n")
        page.stdin.close()
        out = page.stdout.read()
        assert page.wait(timeout=120) == 0, out
    finally:
        if page.poll() is None:
            page.kill()
