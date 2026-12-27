"""A server's backups only ever delete the copies that this server made itself (#781): not those of the computer before
this one, whose server was in the same place, nor of another one in use that has it there too. With a stand-in for the
cloud's rclone (test_cloud.py)."""
import json
import logging
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from craft_conductor import backup, cloud, config as configmod, private, setup as setupmod, snapshots, transfer

from test_backup_copies import a_new_alpha, copies_on, copying, in_the_cloud, installed_again, labels, make, move, names  # noqa: F401
from test_cloud import FakeRclone, a_backup, connect_s3, make_cloud, tools_with_rclone
from test_web import wait_for

LIST = Path(".craft-conductor") / backup.COPIES_MADE


def both(fake, usb):
    """What's in the second folder and in the cloud, which is the same."""
    there = sorted(labels(names(usb)))
    assert sorted(labels(in_the_cloud(fake))) == there
    return there


def by_the_clock(hub, d):
    (d.m.server_dir / "world").mkdir(parents=True, exist_ok=True)
    (d.m.server_dir / "world" / f"{len(names(d.m.config.backups.dir))}.dat").write_text("played")  # (unchanged, none is made: #797)
    before, d._backup_owed = d.last_job, True   # (as when it's due: the server's own loop makes it)
    wait_for(lambda: d.last_job is not before and not d.job, timeout=30)
    assert d.last_job["ok"], d.last_job
    wait_for(lambda: all(s.get("state") in ("done", "pruned") for s in hub.cloud.statuses(d.m.config.root).values()), timeout=20)


def its_disk_dies(hub):
    root = hub.get("alpha").m.config.root
    with hub._lock:  # (not on the list while its folder goes)
        hub.daemons.pop("alpha").stop_requested.set()
        hub._threads.pop("alpha").join(30)
        shutil.rmtree(root)
    installed_again(hub)
    return root


def opened_again(hub):
    """Craft Conductor is closed and opened again, as far as alpha knows."""
    with hub._lock:
        hub.daemons.pop("alpha").stop_requested.set()
        hub._threads.pop("alpha").join(30)
        hub._attach("alpha", hub.discover()["alpha"])
    return hub.get("alpha")


# ------------------------------------------------------------------ a new computer
@pytest.mark.parametrize("how", ["made, by hand", "made, by the clock", "imported"])
def test_a_new_computer_leaves_the_old_ones_copies(copying, tmp_path, how):
    """The same place, drive and cloud, and nothing else of the old computer's is left."""
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "a1")
    make(hub, hub.get("alpha"), "a2")
    archive = transfer.export(hub.get("alpha").m, tmp_path / "alpha.craft-conductor.zip")
    root = its_disk_dies(hub)
    if how == "imported":
        assert hub.import_archive(archive, name="alpha")[0] == "alpha"
        d = hub.get("alpha")
        copies_on(d, usb)
    else:
        d = a_new_alpha(hub, usb)
    assert d.m.config.root == root
    setupmod.clear_pending(root)
    for label in ("b1", "b2", "b3"):
        by_the_clock(hub, d) if how == "made, by the clock" else make(hub, d, label)
    # (a before b: backups of the same second are told apart by their names)
    new = ["alpha:scheduled"] * 2 if how == "made, by the clock" else ["alpha:b2", "alpha:b3"]
    assert both(fake, usb) == ["alpha:a1", "alpha:a2", *new]
    # The old ones are on the Backups page, with Download.
    listed = c.get("/api/servers/alpha/backups/cloud?list=fresh")[1]["backups"]
    assert [x["own"] for x in listed] == [True, True, False, False] and labels(["x/" + x["name"] for x in listed])[2:] == ["x:a2", "x:a1"]
    assert hub.cloud.fetch(root, listed[-1]["name"], d.m.config.backups.dir).is_file()


def test_two_computers_in_turn_each_clean_up_their_own(tmp_path):
    """Both have the server in the same place, which is one after the other's here. ("scheduled": both made one then.)"""
    root, usb, fake = tmp_path / "home" / "alpha", tmp_path / "usb", FakeRclone()
    usb.mkdir()
    clouds, sent = {}, {"A": [], "B": []}
    for turn, who in enumerate("ABABABAB"):
        away = tmp_path / f"computer {who}"
        root.parent.mkdir(exist_ok=True)
        if away.exists():
            away.rename(root)
        else:
            root.mkdir()
            backup.start_copies_made(root)
            clouds[who], _ = make_cloud(tmp_path / who, fake=fake)
            connect_s3(clouds[who])
        archive = a_backup(root / "backups", f"2026113{turn // 2}-040000-scheduled.tar.gz", data=(who * (turn + 1)).encode())
        archive.with_name(archive.name + ".json").write_text(json.dumps({"of": who}))
        assert backup.copy_out(archive, usb, root, 2) is not None
        clouds[who].upload(root, archive, 2)
        assert clouds[who].statuses(root)[archive.name]["state"] == "done"
        sent[who].append((who * (turn + 1)).encode())
        root.rename(away)
    base = "my-bucket/Craft Conductor backups/alpha/"
    for there in ({p.name: p.read_bytes() for p in (usb / "alpha").iterdir()},
                  {k.removeprefix(base): v for k, v in fake.files.items() if k.startswith(base)}):
        copies = {k: v for k, v in there.items() if k.endswith(".tar.gz")}
        assert sorted(copies.values()) == sorted(sent["A"][-2:] + sent["B"][-2:])
        # The second one of a name has one of its own: a backup's everywhere, with its own details, in its order.
        assert sorted(copies) == [f"2026113{n}-040000-scheduled{x}.tar.gz" for n in (2, 3) for x in ("-2", "")]
        assert all(cloud.BACKUP_NAME.fullmatch(k) and json.loads(there[k + ".json"])["of"] == v[:1].decode() for k, v in copies.items())
    assert [p.name[:8] for p in backup.list_backups(usb / "alpha")] == ["20261132", "20261132", "20261133", "20261133"]
    got = clouds["B"].fetch(root, "20261133-040000-scheduled-2.tar.gz", tmp_path / "back")   # (Download)
    assert got.read_bytes() == sent["B"][-1] and json.loads(backup._note(got).read_text())["of"] == "B"
    assert backup.list_backups(got.parent) == [got]


# ------------------------------------------------------------------ made with 0.31.4 or older
def test_a_server_of_an_earlier_version_goes_on_as_before(copying):
    """It has no list. What goes is what 0.31.4 would have deleted, and nothing goes by the update itself."""
    hub, c, fake, usb = copying
    root = hub.get("alpha").m.config.root
    make(hub, hub.get("alpha"), "one")
    make(hub, hub.get("alpha"), "two")
    (root / LIST).unlink(missing_ok=True)
    d = opened_again(hub)
    assert both(fake, usb) == ["alpha:one", "alpha:two"] and not (root / LIST).exists()
    assert all(x.get("own", True) for x in hub.cloud.backups(root, fresh=True))
    make(hub, d, "v3")
    assert both(fake, usb) == ["alpha:two", "alpha:v3"]
    make(hub, d, "v4")
    assert both(fake, usb) == ["alpha:v3", "alpha:v4"]


def test_one_that_copied_nowhere_yet_takes_nothing_over(copying):
    """0.31.4 was put on the new computer, then updated, and only then the old one's drive and cloud are chosen."""
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "a1")
    make(hub, hub.get("alpha"), "a2")
    its_disk_dies(hub)
    d = a_new_alpha(hub, usb)
    (d.m.config.root / LIST).unlink(missing_ok=True)
    configmod.unset_value(d.m.config.path, "backups", "copy_to")
    configmod.set_value(d.m.config.path, "backups", "cloud", "false")
    d = opened_again(hub)
    copies_on(d, usb)
    for label in ("b1", "b2", "b3"):
        make(hub, d, label)
    assert both(fake, usb) == ["alpha:a1", "alpha:a2", "alpha:b2", "alpha:b3"]


# ------------------------------------------------------------------ the list
def test_the_list_goes_where_the_servers_folder_goes(copying, tmp_path):
    """Moved in the app, and Craft Conductor installed again: its old copies are still cleaned up. Not a roll back's."""
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "v1")
    make(hub, hub.get("alpha"), "v2")
    assert move(hub, c, tmp_path / "My servers")["ok"]
    installed_again(hub)
    d = hub.get("alpha")
    make(hub, d, "v3")
    assert both(fake, usb) == ["alpha:v2", "alpha:v3"]
    before = (d.m.config.root / LIST).read_bytes()
    assert all(len(x) == 3 for x in json.loads(before).values())
    first = backup.list_backups(d.m.config.backups.dir)[0]
    assert "rolled back" in snapshots.roll_back(first, d.m)
    assert (d.m.config.root / LIST).read_bytes() == before
    with tarfile.open(first) as tar:
        assert not [n for n in tar.getnames() if backup.COPIES_MADE in n]
    make(hub, d, "v4")
    assert both(fake, usb) == ["alpha:v3", "alpha:v4"]


@pytest.fixture
def copier(tmp_path):
    """A server that made two copies to a drive and a cloud where two of another computer's are: copy(day) makes one more."""
    root, usb = tmp_path / "alpha", tmp_path / "usb"
    root.mkdir()
    usb.mkdir()
    backup.start_copies_made(root)
    c, fake = make_cloud(tmp_path)
    connect_s3(c)

    def copy(day):
        archive = a_backup(root / "backups", f"202611{day:02}-100000-mine.tar.gz")
        assert backup.copy_out(archive, usb, root, 2) is not None
        c.upload(root, archive, 2)
        assert c.statuses(root)[archive.name]["state"] == "done"
    copy(11)
    for day in (1, 2):
        a_backup(usb / "alpha", name := f"202611{day:02}-100000-theirs.tar.gz")
        fake.files["my-bucket/Craft Conductor backups/alpha/" + name] = b"theirs"
    copy(12)
    return root, usb, fake, copy


def days(fake, usb):
    there = [n.rsplit("/", 1)[1][6:8] for n in names(usb)]
    assert [n.rsplit("/", 1)[1][6:8] for n in in_the_cloud(fake)] == there
    return there


def test_a_list_that_cant_be_read_or_written_deletes_nothing(copier, monkeypatch, caplog):
    root, usb, fake, copy = copier
    with monkeypatch.context() as broken:
        broken.setattr(private, "read_json", lambda path: (_ for _ in ()).throw(PermissionError(13, "in use")))
        copy(13)
    real = private.write_text
    with monkeypatch.context() as broken:
        broken.setattr(private, "write_text", lambda path, text: (_ for _ in ()).throw(OSError(28, "No space left on device"))
                       if path.name == backup.COPIES_MADE else real(path, text))
        copy(14)
    assert days(fake, usb) == ["01", "02", "11", "12", "13", "14"]
    assert len([r for r in caplog.records if r.levelno == logging.WARNING and "no old copies are deleted now" in r.message]) == 4
    copy(15)   # (all right again: its own that it knows of are cleaned up)
    assert days(fake, usb) == ["01", "02", "12", "13", "14", "15"]


@pytest.mark.parametrize("damage", ["", "{\"folder\": [", "[]", "[" * 100_000, "null"],
                         ids=["empty", "cut off", "another kind", "too deep", "null"])
def test_a_damaged_list_isnt_no_list(copier, damage, caplog):
    root, usb, fake, copy = copier
    (root / LIST).write_text(damage, encoding="utf-8")
    copy(13)
    assert days(fake, usb) == ["01", "02", "11", "12", "13"] and "is damaged" in caplog.text
    copy(14)
    copy(15)   # (it began again with the 13th's)
    assert days(fake, usb) == ["01", "02", "11", "12", "14", "15"]


def test_two_drives_in_turn_are_both_kept_tidy_and_a_copy_deleted_by_hand_is_no_matter(copier, caplog):
    root, usb, fake, copy = copier
    other = usb.with_name("the other drive")
    usb.rename(other)
    usb.mkdir()
    for day in (13, 14, 15):
        copy(day)
    assert [n[12:14] for n in names(usb)] == ["14", "15"]
    usb.rename(usb.with_name("away"))
    other.rename(usb)
    (usb / "alpha" / "20261111-100000-mine.tar.gz").unlink()
    copy(16)
    copy(17)
    assert [n[12:14] for n in names(usb)] == ["01", "02", "16", "17"] and not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_copy_that_waited_when_it_closed_is_its_own_too(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud.Cloud, "RESUME_AFTER", 0)
    root, fake = tmp_path / "alpha", FakeRclone()
    root.mkdir()
    backup.start_copies_made(root)
    c, _ = make_cloud(tmp_path, fake=fake)
    connect_s3(c)
    monkeypatch.setattr(c, "_start", lambda after=0: None)   # (it closes before anything is copied)
    c.queue(root, a_backup(root / "backups"), 2)
    assert backup.copies_made(root, "cloud") == set()   # (not before it's there)
    c.close()
    after, _ = make_cloud(tmp_path, fake=fake)
    after.resume()
    wait_for(lambda: after.statuses(root)["20261130-100000-test.tar.gz"]["state"] == "done")
    assert backup.copies_made(root, "cloud") == {"20261130-100000-test.tar.gz"}


def test_a_copy_tried_again_isnt_there_twice(tmp_path):
    """It was cut off before it was written down: it can't be told that it's this server's, so it's never deleted."""
    root = tmp_path / "alpha"
    root.mkdir()
    backup.start_copies_made(root)
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    archive = a_backup(root / "backups")
    fake.files[f"my-bucket/Craft Conductor backups/alpha/{archive.name}"] = archive.read_bytes()
    note = snapshots.note_path(archive)
    note.write_text("{}", encoding="utf-8")
    c.upload(root, archive, 2)
    assert in_the_cloud(fake) == [f"alpha/{archive.name}"] and backup.copies_made(root, "cloud") == set()
    assert c.statuses(root)[archive.name]["state"] == "done"
    assert f"my-bucket/Craft Conductor backups/alpha/{archive.name}.json" in fake.files   # (its details still go along)


@pytest.mark.parametrize("way", ["downloaded", "put in the folder by hand", "a damaged list"])
def test_copy_now_on_the_old_computers_backup_doesnt_take_its_copy_over(tmp_path, way):
    """It's there already, with its name and size: it was taken for a copy of this server's, and as the oldest it was
    deleted at once."""
    root, theirs = tmp_path / "alpha", "20260101-100000-theirs.tar.gz"
    root.mkdir()
    backup.start_copies_made(root)
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    there = "my-bucket/Craft Conductor backups/alpha/"
    fake.files[there + theirs] = b"the old computer's"
    fake.files[there + theirs + ".json"] = b'{"theirs": 1}'
    before = {k: v for k, v in fake.files.items() if theirs in k}
    if way == "put in the folder by hand":
        (root / "backups").mkdir()
        (root / "backups" / theirs).write_bytes(b"the old computer's")
    else:
        c.fetch(root, theirs, root / "backups")
    for day in (1, 2):
        c.upload(root, a_backup(root / "backups", f"202611{day:02d}-100000-mine.tar.gz"), 2)
    if way == "a damaged list":
        (root / LIST).write_text("{", encoding="utf-8")
    c.upload(root, root / "backups" / theirs, 2)
    assert c.statuses(root)[theirs]["state"] == "done" and theirs not in backup.copies_made(root, "cloud")
    for day in (3, 4, 5):
        c.upload(root, a_backup(root / "backups", f"202611{day:02d}-100000-mine.tar.gz"), 2)
    assert {k: v for k, v in fake.files.items() if theirs in k} == before
    assert in_the_cloud(fake)[-2:] == ["alpha/20261104-100000-mine.tar.gz", "alpha/20261105-100000-mine.tar.gz"]


def test_copy_now_on_a_downloaded_backup_thats_not_there_any_more_makes_a_copy_of_its_own(tmp_path):
    root, theirs = tmp_path / "alpha", ["20260101-100000-theirs.tar.gz", "20260102-100000-theirs.tar.gz"]
    root.mkdir()
    backup.start_copies_made(root)
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    there = "my-bucket/Craft Conductor backups/alpha/"
    for name in theirs:
        fake.files[there + name] = name.encode()
    c.fetch(root, theirs[1], root / "backups")
    del fake.files[there + theirs[1]]
    c.upload(root, root / "backups" / theirs[1], 2)
    assert backup.copies_made(root, "cloud") == {theirs[1]}
    for day in (1, 2):
        c.upload(root, a_backup(root / "backups", f"202611{day:02d}-100000-mine.tar.gz"), 2)
    assert in_the_cloud(fake) == [f"alpha/{x}" for x in (theirs[0], "20261101-100000-mine.tar.gz", "20261102-100000-mine.tar.gz")]


# ------------------------------------------------------------------ the Backups page
@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")), reason="needs a browser")
def test_a_copy_cleaned_up_earlier_says_not_kept_there(hub_env, tmp_path):
    """After a restart that's worked out from the oldest copy there: this server's, not another computer's older one."""
    hub, client = hub_env
    fake, tools = FakeRclone(), tools_with_rclone(tmp_path / "tools")
    c = hub._cloud = cloud.Cloud(hub.state_dir, lambda: tools, hub.http, run=fake.run, popen=fake.popen, get=fake.get)
    connect_s3(c)
    d = hub.get("alpha")
    copies_on(d, tmp_path)
    fake.files["my-bucket/Craft Conductor backups/alpha/20260101-000000-theirs.tar.gz"] = b"theirs"
    backup.start_copies_made(d.m.config.root)
    for label in ("v1", "v2", "v3"):
        make(hub, d, label)
    c.status.clear()
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_own_copies.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
