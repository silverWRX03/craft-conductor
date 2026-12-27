"""The backups' copies to the cloud, after Craft Conductor was closed, ended by force, or the power went (#754): what waited
goes on, what failed still says so. With a stand-in for rclone (test_cloud.py)."""
import json
import shutil
import subprocess
import sys
import threading
import time

import pytest

from craft_conductor import cloud, daemon, private

from test_cloud import FakeRclone, a_backup, connect_s3, make_cloud
from test_web import wait_for

NAMES = [f"20261130-10000{i}-test.tar.gz" for i in range(4)]


@pytest.fixture(autouse=True)
def at_once(monkeypatch):
    monkeypatch.setattr(cloud.Cloud, "RESUME_AFTER", 0)
    monkeypatch.setattr(cloud.Cloud, "LOOK_AGAIN", 0.05)


class Held(FakeRclone):
    """rclone that's still copying a backup until it's let go (``go``), or ended."""

    def __init__(self):
        super().__init__()
        self.go, self.going, self.copied = threading.Event(), [], []

    def popen(self, argv, **kw):
        proc = super().popen(argv, **kw)
        if proc.on_wait is None:   # (it fails at once)
            return proc
        copy, kill, ended = proc.on_wait, proc.kill, threading.Event()

        def wait():
            while not self.go.is_set() and not ended.is_set():
                time.sleep(0.01)
            if ended.is_set():
                proc.code = 1
            else:
                copy()
                self.copied.append(argv[5].replace("\\", "/").rsplit("/", 1)[1])

        def end():
            ended.set()
            kill()
        proc.on_wait, proc.kill = wait, end
        self.going.append(proc)
        return proc


def backups_of(root, names=NAMES):
    root.mkdir(exist_ok=True)
    out = []
    for name in names:
        out.append(a_backup(root / "backups", name))
        out[-1].with_name(name + ".json").write_text("{}")
    return out


def states(c, root):
    return {name: st["state"] for name, st in sorted(c.statuses(root).items())}


def in_the_cloud(fake):
    return sorted(p.rsplit("/", 1)[1] for p in fake.files if p.endswith((".tar.gz", ".json")))


@pytest.mark.parametrize("how", ["quit", "by force"])
def test_what_waited_goes_on_and_what_failed_still_says_so(tmp_path, how):
    fake, root = Held(), tmp_path / "s"
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    archives = backups_of(root)
    fake.fail["copyto"] = "quota exceeded"
    c.queue(root, archives[0], 10)
    wait_for(lambda: states(c, root) == {NAMES[0]: "failed"})
    fake.fail.clear()
    for a in archives[1:]:
        c.queue(root, a, 10)
        c.queue(root, a, 10)   # (asked for twice, with Copy now: it's copied once)
    wait_for(lambda: c.statuses(root)[NAMES[1]]["state"] == "uploading")
    if how == "quit":
        started = time.monotonic()
        c.close()
        assert time.monotonic() - started < 1 and fake.going[-1].killed
        wait_for(lambda: c._worker is None)
        c.queue(root, archives[1], 10)   # (nothing begins any more)
        assert c._worker is None

    after, _ = make_cloud(tmp_path, fake=fake)
    want = {NAMES[0]: "failed", NAMES[1]: "waiting", NAMES[2]: "waiting", NAMES[3]: "waiting"}
    assert states(after, root) == want and after.statuses(root)[NAMES[0]]["error"] == "quota exceeded"
    c.close()   # (by force: that one is gone)
    fake.copied.clear()
    fake.go.set()
    after.resume()
    wait_for(lambda: states(after, root) == {NAMES[0]: "failed", **{n: "done" for n in NAMES[1:]}})
    assert fake.copied == NAMES[1:]   # (each once, in their order, whole: with its details)
    assert in_the_cloud(fake) == sorted(NAMES[1:] + [n + ".json" for n in NAMES[1:]])
    wait_for(lambda: after._worker is None)  # ("done" is said a moment before it's written down)
    # Opened once more: only the failed one is left to say; Try again copies it, and nothing is noted any more.
    last, _ = make_cloud(tmp_path, fake=fake)
    assert states(last, root) == {NAMES[0]: "failed"}
    last.resume()
    assert last._worker is None
    last.queue(root, archives[0], 10)
    wait_for(lambda: states(last, root) == {NAMES[0]: "done"})
    assert not (last.dir / cloud.COPIES).exists() and not (last.dir / cloud.RCLONE_PID).exists()


def test_the_power_going_while_its_noted_loses_nothing(tmp_path, monkeypatch):
    fake, root = Held(), tmp_path / "s"
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    archives = backups_of(root)
    c.queue(root, archives[0], 10)
    with monkeypatch.context() as off:   # (off before the new list is in place)
        def gone(src, dest):
            raise OSError("off")
        off.setattr(private, "replace", gone)
        c.queue(root, archives[1], 10)   # (never an error of the backup's)
    c.close()
    path = c.dir / cloud.COPIES
    path.with_name(path.name + ".tmp").write_text('{"copies": [{"ro')
    assert states(make_cloud(tmp_path, fake=fake)[0], root) == {NAMES[0]: "waiting"}
    good = json.loads(path.read_text())["copies"][0]
    huge = json.dumps({"copies": [{**good, "keep": 77}]}).replace("77", "1e999")
    for damaged in ("", "\0" * 40, "[1]", '{"copies": 5}', huge, "[" * 100_000, json.dumps({"copies": [3, {}, {**good, "keep": "x"}, {**good, "archive": "a.tar.gz"},
                                                                                {**good, "archive": str(tmp_path / "secret.txt")}]})):
        path.write_text(damaged)
        again, _ = make_cloud(tmp_path, fake=fake)
        assert again.statuses(root) == {}
    again.queue(root, archives[2], 10)
    assert [x["archive"] for x in json.loads(path.read_text())["copies"]] == [str(archives[2])]
    again.close()


def test_a_server_thats_away_waits_and_a_deleted_backup_is_forgotten(tmp_path, monkeypatch):
    from craft_conductor import config as configmod
    fake, root, away = Held(), tmp_path / "s", tmp_path / "away"
    notes = []
    c, _ = make_cloud(tmp_path, fake=fake, notes=notes)
    connect_s3(c)
    archives = backups_of(root)
    (root / "craft-conductor.toml").write_text(configmod.render_template("fabric", "1.21.1"))
    for a in archives[:2]:
        c.queue(root, a, 10)
    c.close()
    fake.go.set()
    root.rename(away)   # (its drive isn't plugged in)
    c, _ = make_cloud(tmp_path, fake=fake, notes=notes)
    c.resume()
    other = tmp_path / "other"
    c.queue(other, *backups_of(other, NAMES[3:]), 10)
    wait_for(lambda: states(c, other) == {NAMES[3]: "done"})   # (the others' go on)
    assert states(c, root) == {NAMES[0]: "waiting", NAMES[1]: "waiting"} and fake.copied == [NAMES[3]]
    c.close()
    c, _ = make_cloud(tmp_path, fake=fake, notes=notes)
    c.resume()
    (away / "backups" / NAMES[0]).unlink()   # (deleted meanwhile, and the drive is back)
    away.rename(root)
    wait_for(lambda: states(c, root) == {NAMES[0]: "waiting", NAMES[1]: "done"})
    monkeypatch.setattr(cloud.Cloud, "DELETED_AFTER", 0)   # (a day later)
    wait_for(lambda: states(c, root) == {NAMES[1]: "done"} and c._worker is None)
    assert not (c.dir / cloud.COPIES).exists() and not notes and not c.problem


def test_backups_that_moved_and_the_number_to_keep_are_as_the_settings_say_now(tmp_path):
    from craft_conductor import config as configmod
    fake, root = Held(), tmp_path / "s"
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    archives = backups_of(root)
    toml = root / "craft-conductor.toml"
    toml.write_text(configmod.render_template("fabric", "1.21.1"))
    for a in archives:
        c.queue(root, a, 1)
    c.close()
    (root / "backups").rename(tmp_path / "elsewhere")
    configmod.set_value(toml, "backups", "dir", json.dumps(str(tmp_path / "elsewhere")))
    configmod.set_value(toml, "backups", "cloud_keep", "2")
    fake.go.set()
    c, _ = make_cloud(tmp_path, fake=fake)
    c.resume()
    wait_for(lambda: states(c, root) == dict(zip(NAMES, ("pruned", "pruned", "done", "done"))))
    assert [n for n in in_the_cloud(fake) if n.endswith(".gz")] == NAMES[2:]


@pytest.mark.parametrize("how", ["disconnected", "another one"])
def test_what_waited_for_one_cloud_never_goes_to_the_next(tmp_path, how):
    fake, root, notes = Held(), tmp_path / "s", []
    c, _ = make_cloud(tmp_path, fake=fake, notes=notes)
    connect_s3(c)
    for a in backups_of(root):
        c.queue(root, a, 10)
    wait_for(lambda: c.statuses(root)[NAMES[0]]["state"] == "uploading")
    if how == "disconnected":
        c.disconnect()
        assert not (c.dir / cloud.COPIES).exists()
    c.connect_s3("Other", "https://s3.example.test", "", "another-bucket", "TESTKEYID", "test-secret-value")
    assert fake.going[-1].killed and c.statuses(root) == {}
    fake.go.set()
    wait_for(lambda: c._worker is None)
    assert c.statuses(root) == {} and not notes and not c.problem and not in_the_cloud(fake)
    assert make_cloud(tmp_path, fake=fake)[0].statuses(root) == {}


def test_signing_in_again_lets_the_waiting_ones_go_and_the_failed_ones_wait_for_try_again(tmp_path):
    """(#710: as the page and the manual say)"""
    fake, root = Held(), tmp_path / "s"
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    archives = backups_of(root)
    fake.fail["copyto"] = "couldn't fetch token: invalid_grant"
    c.queue(root, archives[0], 10)
    wait_for(lambda: states(c, root) == {NAMES[0]: "failed"})
    fake.fail.clear()
    c.queue(root, archives[1], 10)
    c.close()
    fake.go.set()
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    wait_for(lambda: states(c, root) == {NAMES[0]: "failed", NAMES[1]: "done"})
    assert c.statuses(root)[NAMES[0]]["error"] == cloud.SIGNED_OUT


def test_the_note_holds_no_keys(tmp_path):
    fake, root = Held(), tmp_path / "s"
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    fake.fail["copyto"] = 'Post "https://s3.example.test/my/file?X-Signature=not-to-be-kept": connection reset'
    c.upload(root, backups_of(root)[0], 10)
    text = (c.dir / cloud.COPIES).read_text()
    assert json.loads(text)["copies"][0]["error"] == 'Post "https://s3.example.test/my/file": connection reset'
    assert not any(x in text for x in ("not-to-be-kept", "TESTKEYID", "test-secret-value"))


def test_an_rclone_left_from_before_is_ended_and_no_other_program(tmp_path):
    fake, root = Held(), tmp_path / "s"
    fake.go.set()
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    a = backups_of(root)[0]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    left, other = (subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=flags) for _ in range(2))
    try:
        path = c.dir / cloud.RCLONE_PID
        daemon.note_pid(path, left.pid)
        c.queue(root, a, 10)
        wait_for(lambda: states(c, root) == {NAMES[0]: "done"} and c._worker is None)
        assert left.wait(10) is not None and not path.exists()
        daemon.note_pid(path, other.pid)   # (its number is another program's by now)
        mark = daemon._mark_path(path)
        said = json.loads(mark.read_text())
        mark.write_text(json.dumps({**said, "mark": "windows 1.0" if sys.platform == "win32" else "x 1 2 3 4 5"}))
        c.queue(root, a, 10)
        wait_for(lambda: states(c, root) == {NAMES[0]: "done"} and c._worker is None)
        assert other.poll() is None and not path.exists()
    finally:
        for p in (left, other):
            p.kill()
            p.wait()


def test_a_download_thats_under_way_ends_with_craft_conductor(tmp_path):
    fake, root = Held(), tmp_path / "s"
    fake.go.set()
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    a = backups_of(root)[0]
    c.upload(root, a, 10)
    shutil.rmtree(root / "backups")
    fake.go.clear()
    errors = []

    def fetch():
        try:
            c.fetch(root, NAMES[0], root / "backups")
        except cloud.CloudError as e:
            errors.append(e)
    t = threading.Thread(target=fetch)
    t.start()
    wait_for(lambda: c._running)
    c.close()
    t.join(10)
    assert errors and not list((root / "backups").iterdir())


def test_craft_conductor_goes_on_with_them_as_it_opens(hub_env, monkeypatch):
    hub, _ = hub_env
    assert hub._cloud is None   # (no cloud is used: none is made)
    calls = []
    monkeypatch.setattr(cloud.Cloud, "resume", lambda self: calls.append("on") or 1 / 0)
    hub._resume_copies()
    assert calls == [] and hub._cloud is None
    folder = hub.state_dir / "cloud"
    folder.mkdir()
    (folder / cloud.COPIES).write_text("damaged")
    hub._resume_copies()   # (whatever goes wrong, it opens)
    assert calls == ["on"]
    hub.stop_requested.set()
    wait_for(lambda: hub.cloud._closing.is_set())
