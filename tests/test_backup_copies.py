"""The copies of backups, in the second folder and the cloud, and backups that come back: whose they are after the servers
folder is moved (#707), a full drive (#708), their details (#702), and one downloaded from the cloud (#711)."""
import errno
import json
import os
import shutil
import time

import pytest

from craft_conductor import backup, cloud, config as configmod, snapshots, uninstall
from craft_conductor.daemon import Daemon

from test_cloud import FakeRclone, a_backup, connect_s3, make_cloud, tools_with_rclone
from test_hub import login
from test_locations import moved
from test_rehearsal import installed
from test_web import wait_for


def names(folder, pattern="*.tar.gz"):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob(pattern))


# ------------------------------------------------------------------ the second folder
def test_a_copy_has_the_backups_details_and_both_are_cleaned_up(tmp_path, make_config, http, modrinth):
    cfg, m = installed(make_config, http, modrinth)
    cfg.backups.copy_to, cfg.backups.copy_keep = tmp_path / "usb", 1
    cfg.backups.copy_to.mkdir()
    d = Daemon(m, autostart=False)
    d.backup_now("first")
    copy = next(cfg.backups.copy_to.rglob("*first.tar.gz"))
    assert snapshots.load(copy) == snapshots.load(cfg.backups.dir / copy.name) and snapshots.load(copy)["minecraft"] == "1.21.1"
    d.backup_now("second")
    assert [n.split("-", 2)[2] for n in names(cfg.backups.copy_to, "*.tar.gz*")] == ["second.tar.gz", "second.tar.gz.json"]


@pytest.fixture
def usb(tmp_path, monkeypatch):
    """A drive to copy to: ``full.append(1)`` and it takes half a file, then no more."""
    full, real = [], shutil.copyfile

    def copyfile(src, dst, **kw):
        if full and str(tmp_path / "usb") in str(dst):
            with open(dst, "wb") as f:
                f.write(b"half")
            raise OSError(errno.ENOSPC, "No space left on device", str(dst))
        return real(src, dst, **kw)
    monkeypatch.setattr(shutil, "copyfile", copyfile)
    (tmp_path / "usb").mkdir()
    return tmp_path / "usb", full


def test_a_full_drive_keeps_no_half_copies_and_the_owner_is_told(usb, make_config, http, modrinth, monkeypatch):
    folder, full = usb
    cfg, m = installed(make_config, http, modrinth)
    cfg.backups.copy_to = folder
    told = []
    monkeypatch.setattr(m.notifier, "send", told.append)
    d = Daemon(m, autostart=False)
    assert "copied to" in d.backup_now("a")
    full.append(1)
    said = d.backup_now("b")
    assert said.splitlines()[1:] == ["couldn't be copied to its second folder: the drive is full"] and str(folder) not in said
    d.backup_now("c")
    assert names(folder, "*.part") == []
    told = [x for x in told if "second folder" in x]
    assert len(told) == 1 and "b.tar.gz couldn't be copied" in told[0] and str(folder) not in told[0]  # (once, not each time)
    full.clear()
    assert "couldn't" not in d.backup_now("d")
    folder.rename(folder.with_name("unplugged"))
    assert d.backup_now("e").endswith("the folder isn't there (is the drive plugged in?)")


@pytest.mark.parametrize("there", [False, True])
def test_details_without_their_backup_dont_stay(tmp_path, monkeypatch, there):
    """Only the copy's last step fails. A copy of that backup that's there already keeps its details."""
    folder, archive = tmp_path / "usb", a_backup(tmp_path / "b")
    folder.mkdir()
    backup._note(archive).write_text("{}", encoding="utf-8")
    if there:
        assert backup.copy_out(archive, folder, tmp_path / "alpha") is not None
    real = type(archive).replace

    def replace(self, target):
        if str(target).endswith(".tar.gz"):
            raise PermissionError(13, "in use")
        return real(self, target)
    monkeypatch.setattr(type(archive), "replace", replace)
    assert backup.copy_out(archive, folder, tmp_path / "alpha") is None
    want = [f"alpha/{archive.name}", f"alpha/{archive.name}.json"] if there else []
    assert names(folder, "*.tar.gz*") == want


def test_half_copies_an_earlier_version_left_are_removed(tmp_path):
    folder, archive = tmp_path / "usb", a_backup(tmp_path / "b")
    (folder / "alpha").mkdir(parents=True)
    old, fresh = folder / "alpha" / "20260101-000000-x.tar.gz.part", folder / "alpha" / "20260102-000000-x.tar.gz.part"
    for p in (old, fresh):
        p.write_bytes(b"half")
    os.utime(old, (time.time() - 7200,) * 2)
    assert backup.copy_out(archive, folder, tmp_path / "alpha") is not None
    assert names(folder, "*.part") == [f"alpha/{fresh.name}"]  # (that one may still be written)


# ------------------------------------------------------------------ one that came back from the cloud
def test_a_downloaded_backup_isnt_cleaned_up_at_once(tmp_path):
    c, _ = make_cloud(tmp_path)
    connect_s3(c)
    root, folder = tmp_path / "alpha", tmp_path / "alpha" / "backups"
    root.mkdir()
    old = a_backup(tmp_path / "elsewhere", "20260901-100000-before-the-dragon.tar.gz")
    c.upload(root, old, 50)
    for i in range(3):
        a_backup(folder, f"20261220-10000{i}-manual.tar.gz")
    got = c.fetch(root, old.name, folder)
    assert backup.prune(folder, 3) == [] and got.is_file()
    a_backup(folder, "29990101-000000-manual.tar.gz")  # (made after the download; the page's own are cleaned up as ever)
    assert [p.name for p in backup.prune(folder, 3)] == ["20261220-100000-manual.tar.gz"] and got.is_file()
    for i in (1, 2):
        a_backup(folder, f"29990101-00000{i}-manual.tar.gz")
    assert got in backup.prune(folder, 3)  # (as many newer ones as are kept: its turn)
    got = c.fetch(root, old.name, folder)
    assert backup.prune(folder, 3, asked=True) == [got]  # ("Delete old backups (keep the newest 3)" means it)
    assert all(p in uninstall._backup_files(folder) for p in folder.iterdir())


# ------------------------------------------------------------------ after the servers folder is moved
@pytest.fixture
def copying(hub_env, tmp_path):
    """alpha copies its backups to a cloud and a second folder, two in each: the hub, a client, the cloud's files, the folder."""
    hub, c = hub_env
    login(c)
    fake, tools = FakeRclone(), tools_with_rclone(tmp_path / "tools")
    hub._cloud = cloud.Cloud(hub.state_dir, lambda: tools, hub.http, run=fake.run, popen=fake.popen, get=fake.get)
    connect_s3(hub._cloud)
    usb = tmp_path / "usb"
    usb.mkdir()
    copies_on(hub.get("alpha"), usb)
    return hub, c, fake, usb


def copies_on(d, usb):
    for key, value in {"cloud": "true", "cloud_keep": "2", "copy_keep": "2", "copy_to": json.dumps(str(usb))}.items():
        configmod.set_value(d.m.config.path, "backups", key, value)
    d.m.reload_config()


def make(hub, d, label):
    d.backup_now(label)
    root = d.m.config.root
    wait_for(lambda: all(s.get("state") in ("done", "pruned") for s in hub.cloud.statuses(root).values()), timeout=20)


def in_the_cloud(fake):
    return sorted(n.split("backups/")[1] for n in fake.files if n.endswith(".tar.gz"))


def labels(paths):
    return [p.split("/")[0] + ":" + p.rsplit("-", 1)[1].removesuffix(".tar.gz") for p in paths]


def move(hub, c, to):
    status, r, _ = c.post("/api/hub/locations", {"servers": str(to), "go": True})
    assert status == 200, r
    return moved(c)["move"]


def another_alpha(hub, root, usb):
    """Another server in a folder of the same name, added by hand."""
    shutil.copytree(hub.get("alpha").m.config.root, root, ignore=shutil.ignore_patterns(".craft-conductor", "backups"))
    m = hub.make_manager(configmod.load(root))
    d = Daemon(m, autostart=False)
    copies_on(d, usb)
    return d


def test_a_moved_server_keeps_its_copies_and_one_made_in_the_old_place_gets_its_own(copying, tmp_path):
    hub, c, fake, usb = copying
    old = hub.get("alpha").m.config.root
    # (v1 to v4: the cloud tells backups of the same second by their names)
    make(hub, hub.get("alpha"), "v1")
    make(hub, hub.get("alpha"), "v2")
    assert move(hub, c, tmp_path / "My servers")["ok"]
    d = hub.get("alpha")
    assert d.m.config.root == tmp_path / "My servers" / "alpha"
    assert labels(["x/" + b["name"] for b in hub.cloud.backups(d.m.config.root)]) == ["x:v2", "x:v1"]
    assert [s["state"] for s in hub.cloud.statuses(d.m.config.root).values()] == ["done", "done"]
    second = another_alpha(hub, old, usb)  # (in the place alpha was, before alpha copies anything again)
    make(hub, second, "other")
    assert hub.cloud.backups(old, fresh=True)[0]["name"].endswith("other.tar.gz")
    make(hub, d, "v3")
    want = ["alpha-2:other", "alpha:v2", "alpha:v3"]
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == want
    # Moved again, and back to where it was first (the other one is gone): still its own.
    shutil.rmtree(old)
    assert move(hub, c, tmp_path / "Third")["ok"]
    assert move(hub, c, old.parent)["ok"]
    make(hub, hub.get("alpha"), "v4")
    want = ["alpha-2:other", "alpha:v3", "alpha:v4"]
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == want


def test_a_copy_that_waits_while_the_server_is_moved_goes_to_its_own_folder(copying, tmp_path):
    hub, c, fake, usb = copying
    old, new, kept = tmp_path / "old" / "alpha", tmp_path / "new" / "alpha", tmp_path / "kept" / "b.tar.gz"
    one = hub.cloud
    for archive in (old / "backups" / "a.tar.gz", kept):  # (neither is there yet, so both wait)
        one.queue(old, archive, 5)
    one.servers_moved([(old, new)])
    waiting = {"a.tar.gz": {"state": "waiting"}, "b.tar.gz": {"state": "waiting"}}
    after = cloud.Cloud(hub.state_dir, one.tools, None)  # (Craft Conductor opened again: it's on disk too, #754)
    for c in (one, after):
        assert [(x.root, x.archive) for x in c._copies] == [(new, new / "backups" / "a.tar.gz"), (new, kept)]
        assert c.statuses(new) == waiting and c.statuses(old) == {}
    for archive in (new / "backups" / "a.tar.gz", kept):
        a_backup(archive.parent, archive.name)
    one._wake.set()  # (it looks again)
    wait_for(lambda: all(st["state"] == "done" for st in one.statuses(new).values()))
    assert in_the_cloud(fake) == ["alpha/a.tar.gz", "alpha/b.tar.gz"]


def test_a_move_thats_undone_leaves_the_copies_their_owner(copying, tmp_path, monkeypatch):
    hub, c, fake, usb = copying
    root = hub.get("alpha").m.config.root
    before = backup.copy_owner(root)

    def fails(*a, **kw):
        raise OSError("the settings can't be written")
    with monkeypatch.context() as mp:  # (once everything is in its new place)
        mp.setattr(hub, "_save_locations", fails)
        assert move(hub, c, tmp_path / "My servers")["ok"] is False
    assert root.is_dir() and backup.copy_owner(root) == before
    # (cut off at any of its steps: test_move_cut_off.py)


def test_uninstalling_after_a_move_lists_only_each_servers_own_copies(copying, tmp_path):
    """It deletes for good: another server's copies in the same folder are never taken for this one's."""
    hub, c, fake, usb = copying
    old = hub.get("alpha").m.config.root
    make(hub, hub.get("alpha"), "one")
    elsewhere = another_alpha(hub, tmp_path / "elsewhere" / "alpha", usb)  # (the same name, not on the list)
    make(hub, elsewhere, "not-ours")
    assert move(hub, c, tmp_path / "My servers")["ok"]
    make(hub, another_alpha(hub, old, usb), "later")  # (made later in the old place)
    new = tmp_path / "My servers" / "alpha"
    assert labels(names(usb)) == ["alpha-2:ours", "alpha-3:later", "alpha:one"]

    def copies(root, before=False):
        hub._update_hub_file(lambda data: data.update(extra=[] if root == new else [str(root)]))
        inv = uninstall._inventory(hub.home, uninstall.Choices(), dict(os.environ), None)
        sid = next(s for s, r in inv.servers.items() if r.resolve() == root.resolve())
        return [p.name for p in inv.copies_of(sid, before)]
    assert copies(new) == ["alpha"] and copies(new, before=True) == []
    assert copies(old) == ["alpha-3"] and copies(old, before=True) == []
    assert copies(elsewhere.m.config.root) == ["alpha-2"] and copies(elsewhere.m.config.root, before=True) == []


# ------------------------------------------------------------------ a new server with a deleted one's name (#761)
def a_new_alpha(hub, usb):
    """alpha is deleted with everything, and a server is made (or imported) with its name."""
    from craft_conductor import setup as setupmod
    from craft_conductor.daemon import Daemon as D
    real, D.run_setup = D.run_setup, lambda self, spec: "set up"
    try:
        sid = hub.create(setupmod.SetupSpec.from_dict({"loader": "fabric", "minecraft": "1.21.1", "motd": "alpha", "accept_eula": True}))
        d = hub.get(sid)
        wait_for(lambda: not d.job)
    finally:
        D.run_setup = real
    assert sid == "alpha"
    copies_on(d, usb)
    return d


def test_a_new_server_with_a_deleted_ones_name_gets_folders_of_its_own(copying):
    hub, c, fake, usb = copying
    root = hub.get("alpha").m.config.root
    make(hub, hub.get("alpha"), "old1")
    make(hub, hub.get("alpha"), "old2")
    assert len(hub.cloud.backups(root)) == 2
    assert c.get("/api/hub/copies?id=alpha")[1] == {"places": [str(usb / "alpha"), hub.cloud.label()]}
    assert c.post("/api/hub/delete", {"id": "alpha", "delete_files": True})[0] == 200
    assert c.get("/api/hub/copies?id=alpha")[1] == {"places": []}
    d = a_new_alpha(hub, usb)
    assert d.m.config.root == root and hub.cloud.backups(root) == [] and c.get("/api/hub/copies?id=alpha")[1] == {"places": []}
    for label in ("new1", "new2", "new3"):
        make(hub, d, label)
    want = ["alpha-2:new2", "alpha-2:new3", "alpha:old1", "alpha:old2"]
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == want
    # And one after that one.
    hub.delete("alpha", True)
    make(hub, a_new_alpha(hub, usb), "third")
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == sorted([*want, "alpha-3:third"])


def installed_again(hub):
    """Craft Conductor is installed again over the same servers: its own settings are new, the servers' folders are as they were."""
    from craft_conductor import hub as hubmod
    (hub.state_dir / hubmod.HUB_FILE).unlink()
    if hub._cloud is not None:
        hub.cloud.servers_moved([])


def test_the_new_server_goes_on_in_its_folder(copying, tmp_path):
    """After its folder is moved, after Craft Conductor is installed again, and after both."""
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "old")
    old = hub.get("alpha").m.config.root
    hub.delete("alpha", True)
    make(hub, a_new_alpha(hub, usb), "new1")
    mine = backup.copy_owner(old)
    installed_again(hub)
    assert backup.copy_owner(old) == mine
    make(hub, hub.get("alpha"), "new2")
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == ["alpha-2:new1", "alpha-2:new2", "alpha:old"]
    assert move(hub, c, tmp_path / "My servers")["ok"]
    new = hub.get("alpha").m.config.root
    assert new != old and backup.copy_owner(new) == mine
    installed_again(hub)
    assert backup.copy_owner(new) == mine
    inv = uninstall._inventory(hub.home, uninstall.Choices(), dict(os.environ), None)
    assert all(sid != "alpha" or r != old for sid, r in inv.servers.items())
    # A copy of its folder made by hand is another server.
    shutil.copytree(new, tmp_path / "elsewhere" / "alpha")
    assert backup.copy_owner(tmp_path / "elsewhere" / "alpha") not in (mine, backup.copy_owner(old))


@pytest.mark.parametrize("imported", [False, True])
def test_a_server_made_again_after_the_disk_died_finds_its_copies(copying, tmp_path, imported):
    """Craft Conductor's own settings are new, the server is made (or imported) again with its name in the same place: what
    was copied is what it's there for."""
    from craft_conductor import transfer
    hub, c, fake, usb = copying
    d = hub.get("alpha")
    root = d.m.config.root
    make(hub, d, "old")
    archive = transfer.export(d.m, tmp_path / "alpha.craft-conductor.zip")
    with hub._lock:  # (not on the list while its folder goes)
        hub.daemons.pop("alpha").stop_requested.set()
        hub._threads.pop("alpha").join(30)
        shutil.rmtree(root)
    installed_again(hub)
    if imported:
        assert hub.import_archive(archive, name="alpha")[0] == "alpha"
        copies_on(hub.get("alpha"), usb)
    else:
        a_new_alpha(hub, usb)
    assert [x["name"].endswith("-old.tar.gz") for x in hub.cloud.backups(root)] == [True] and c.get("/api/hub/copies?id=alpha")[1] == {"places": [str(usb / "alpha"), hub.cloud.label()]}
    make(hub, hub.get("alpha"), "new")
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == ["alpha:new", "alpha:old"]


def test_no_server_gets_the_mark_of_a_deleted_one_that_was_moved(copying, tmp_path):
    """Deleted after its folder was moved, or followed by one that's moved: a server in the first place is another one."""
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "old")
    first, theirs = hub.get("alpha").m.config.root, backup.copy_owner(hub.get("alpha").m.config.root)
    assert move(hub, c, tmp_path / "My servers")["ok"]
    hub.delete("alpha", True)
    assert backup.copy_owner(first) != theirs
    second = a_new_alpha(hub, usb).m.config.root
    assert second != first and backup.copy_owner(second) != theirs
    assert move(hub, c, tmp_path / "Third")["ok"]
    assert len({theirs, backup.copy_owner(first), backup.copy_owner(second), backup.copy_owner(hub.get("alpha").m.config.root)}) == 4


def test_a_moved_server_and_one_in_its_old_place_stay_apart(copying, tmp_path):
    """Also after Craft Conductor is installed again: the second one's mark isn't by where it is either."""
    hub, c, fake, usb = copying
    first = hub.get("alpha").m.config.root
    assert move(hub, c, tmp_path / "My servers")["ok"]
    moved = hub.get("alpha").m.config.root
    shutil.copytree(moved, first)  # (put there by hand)
    backup.keep_owner(first)
    marks = [backup.copy_owner(moved), backup.copy_owner(first)]
    assert marks[0] != marks[1]
    installed_again(hub)
    assert [backup.copy_owner(moved), backup.copy_owner(first)] == marks


def test_a_server_from_before_keeps_its_folder(copying, tmp_path):
    """One that exists already has the mark 0.31.4 gives it, before and after Craft Conductor is installed again, and
    when it was moved once, it keeps the one it had."""
    import hashlib
    hub, c, fake, usb = copying
    root = hub.get("alpha").m.config.root
    as_0314 = hashlib.sha256(os.path.normcase(str(root.resolve())).encode("utf-8")).hexdigest()[:32]
    make(hub, hub.get("alpha"), "one")
    assert backup.copy_owner(root) == as_0314 == (usb / "alpha" / backup.COPY_OWNER).read_text(encoding="utf-8")
    hub.scan()
    assert not (root / ".craft-conductor" / backup.OWNER_KEPT).exists()
    assert move(hub, c, tmp_path / "My servers")["ok"]
    installed_again(hub)
    make(hub, hub.get("alpha"), "two")
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == ["alpha:one", "alpha:two"]


def test_an_imported_server_with_a_deleted_ones_name_gets_a_folder_of_its_own(copying, tmp_path):
    from craft_conductor import transfer
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "old")
    archive = transfer.export(hub.get("alpha").m, tmp_path / "alpha.craft-conductor.zip")
    hub.delete("alpha", True)
    sid, _ = hub.import_archive(archive, name="alpha")
    assert sid == "alpha"
    copies_on(hub.get(sid), usb)
    make(hub, hub.get(sid), "new")
    assert sorted(labels(names(usb))) == sorted(labels(in_the_cloud(fake))) == ["alpha-2:new", "alpha:old"]


def test_uninstalling_leaves_a_deleted_servers_copies(copying):
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "old")
    hub.delete("alpha", True)
    make(hub, a_new_alpha(hub, usb), "new")
    for again in (False, True):
        if again:
            installed_again(hub)
        inv = uninstall._inventory(hub.home, uninstall.Choices(), dict(os.environ), None)
        assert [p.name for p in inv.copies_of("alpha")] == ["alpha-2"] and inv.copies_of("alpha", before=True) == []


def test_copies_that_cant_be_looked_for_arent_named_before_a_delete(copying, monkeypatch):
    hub, c, fake, usb = copying
    make(hub, hub.get("alpha"), "one")
    shutil.rmtree(usb)

    def no_answer(*a, **k):
        raise cloud.CloudError("no answer")
    monkeypatch.setattr(hub.cloud, "backups", no_answer)
    assert c.get("/api/hub/copies?id=alpha") [:2] == (200, {"places": []}) == c.get("/api/hub/copies?id=nothere")[:2]
