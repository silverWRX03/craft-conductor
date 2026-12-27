"""Moving the servers' or the backups' folder, cut off or with a full disk at any of its steps (#751): afterwards the list and
the folders agree, wherever the files are, and what's said is true."""
import builtins
import errno
import io
import json
import os
import shutil

import pytest

from craft_conductor import backup, config as configmod, locations as locmod, transfer
from craft_conductor.hub import Hub, put_tomls
from craft_conductor.properties import write_properties

from test_manager import manager
from test_rehearsal import installed


class Off(BaseException):
    """The computer goes off here: nothing after it runs."""


class Steps:
    """Counts what's changed on disk, and stops at the ``at``-th: "off" (nothing more happens), or "full" (from then on
    nothing new can be written; renaming and deleting still work)."""

    def __init__(self, monkeypatch, how: str, at: int):
        self.n, self.how, self.at, self.saved = 0, how, at, 0
        for name in ("rename", "replace", "unlink", "rmdir", "mkdir"):
            self.wrap(monkeypatch, os, name, lambda a, kw: True, room=name == "mkdir")
        self.wrap(monkeypatch, os, "open", lambda a, kw: a[1] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT), room=True)
        for where in (io, builtins):
            self.wrap(monkeypatch, where, "open", lambda a, kw: set(str(a[1] if len(a) > 1 else kw.get("mode", "r"))) & set("wax+"), room=True)

    def wrap(self, monkeypatch, where, name, changes, room):
        real = getattr(where, name)

        def call(*a, **kw):
            if changes(a, kw):
                self.n += 1
                if name == "replace" and str(a[1]).endswith("hub.json"):
                    self.saved = self.n  # (the new place)
                if self.at and self.n >= self.at:
                    if self.how == "off":
                        raise Off
                    if room:
                        raise OSError(errno.ENOSPC, "No space left on device")
            return real(*a, **kw)
        monkeypatch.setattr(where, name, call)


@pytest.fixture
def two(tmp_path, make_config, http, modrinth, monkeypatch):
    """Two servers with a backup each, one with a backups folder of its own: ``fresh()`` opens Craft Conductor on a new copy."""
    cfg, _ = installed(make_config, http, modrinth)
    keep, work = tmp_path / "keep", tmp_path / "work"
    for sid in ("one", "two"):
        root = keep / "home" / "servers" / sid
        shutil.copytree(cfg.root, root)
        write_properties(root / "server" / "server.properties", {"motd": sid})
        shutil.rmtree(root / "backups", ignore_errors=True)
        (root / "backups").mkdir()
        (root / "backups" / "20260101-000000-x.tar.gz").write_text(sid)

    def opened():
        hub = Hub(work / "home", make_manager=lambda c: manager(c, http, ["1.21.1"]), http=http, tick=0.1)
        hub._friends_download_on = lambda *a: None

        def attach(sid, root):  # (without its manager running)
            from craft_conductor.daemon import Daemon
            hub.daemons[sid] = Daemon(manager(configmod.load(root), http, ["1.21.1"]), autostart=False, server_id=sid, hub_managed=True)
        hub._attach = attach
        return hub

    def fresh():
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(keep, work)
        hub = opened()
        hub.scan()
        return hub
    return work, fresh, opened


def move(hub, wanted, monkeypatch, how="", at=0, other_drive=False):
    """What the page is told, or None when it was cut off; and its steps."""
    p = hub.plan_locations(wanted)
    if other_drive:
        for plan in p["plans"]:
            for item in plan.items:
                item.how = "copy"
    hub._move = {"running": True, "left": [], "changes": []}
    with monkeypatch.context() as mp:
        if other_drive:
            mp.setattr(locmod, "_same_drive", lambda a, b: False)
        steps = Steps(mp, how, at)
        try:
            hub._run_moves(p)
        except Off:
            return None, steps
    return hub._move, steps


def agrees(hub):
    """Every server is on the list with its files and its backup, and the copies of its backups are still its own."""
    found = hub.discover()
    assert sorted(found) == ["one", "two"], found
    for sid, root in found.items():
        cfg = configmod.load(root)
        assert f"motd={sid}" in (cfg.server.dir / "server.properties").read_text(), (sid, root)
        assert [p.read_text() for p in cfg.backups.dir.glob("*.tar.gz")] == [sid], (sid, cfg.backups.dir)
    return {sid: backup.copy_owner(root) for sid, root in found.items()}


@pytest.mark.parametrize("other_drive", [False, True], ids=["same drive", "other drive"])
@pytest.mark.parametrize("what", ["servers", "backups", "backups back"])
@pytest.mark.parametrize("how", ["off", "full"])
def test_at_any_step(two, monkeypatch, how, what, other_drive):
    work, fresh, opened = two

    def start():
        hub = fresh()
        if what == "backups back":
            assert move(hub, {"backups": str(work / "new")}, monkeypatch)[0]["ok"]
            hub = opened()
            hub.scan()
        return hub, agrees(hub)
    wanted = {"backups": ""} if what == "backups back" else {what: str(work / "new")}
    hub, _ = start()
    said, all_of_it = move(hub, wanted, monkeypatch, other_drive=other_drive)
    total, saved = all_of_it.n, all_of_it.saved
    assert said["ok"] and total > saved > 5
    agrees(opened())
    went = {False: 0, True: 0}
    # (every step where it's decided, and a sample of the others)
    for at in sorted({*range(1, total + 1, max(1, total // 8)), *range(max(1, saved - 8), min(total, saved + 7) + 1), total}):
        hub, owners = start()
        old = {k: hub.locations()[k] for k in ("servers", "backups")}
        said, _ = move(hub, wanted, monkeypatch, how, at, other_drive)
        now = opened()
        told = now.recover_move()
        assert agrees(now) == owners, at
        moved = {k: now.locations()[k] for k in old} != old
        assert not (now.state_dir / locmod.JOURNAL).exists()
        assert told is None or ("had finished" if moved else "everything was put back") in told, (at, told)
        if said is not None:
            assert said["ok"] is moved and (moved or "No space left" in said["message"]), (at, said)
        went[moved] += 1
    assert went[False] and went[True]


def test_a_folder_that_cant_be_put_back_yet(two, monkeypatch):
    """Another program has a file in it open: it isn't said that all is back, and the next start tries again."""
    work, fresh, opened = two
    hub = fresh()
    real, held = locmod.removal.rename, [True]

    def rename(src, dst, wait=0):
        if held[0]:
            raise PermissionError(13, "Access is denied", str(src))
        real(src, dst)
    monkeypatch.setattr(locmod.removal, "rename", rename)

    def full(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as mp:
        mp.setattr(hub, "_save_locations", full)
        said, _ = move(hub, {"servers": str(work / "new")}, monkeypatch)
    assert not said["ok"] and said["message"] == locmod.NOT_BACK
    now = opened()
    assert now.recover_move() == locmod.NOT_BACK and now.moving()["message"] == locmod.NOT_BACK
    with pytest.raises(locmod.LocationError, match="could be put back yet"):  # (its note is still needed)
        locmod.Mover(locmod.Plan("exports", None, None), now.state_dir).run(lambda: None)
    held[0] = False
    now = opened()
    assert "everything was put back" in now.recover_move()
    agrees(now)


def test_a_server_that_couldnt_be_told_where_its_backups_are(two, monkeypatch):
    """Its settings file was held by another program at that moment: the next start does it."""
    work, fresh, opened = two
    hub = fresh()
    real = configmod._put_in_place

    def held(tmp, target):
        if target.parent.name == "two":
            tmp.unlink()
            raise PermissionError(13, "Access is denied", str(target))
        real(tmp, target)
    with monkeypatch.context() as mp:
        mp.setattr(configmod, "_put_in_place", held)
        assert move(hub, {"backups": str(work / "new")}, monkeypatch)[0]["ok"]
    now = opened()
    assert now.recover_move() is None
    agrees(now)
    assert not (now.state_dir / locmod.JOURNAL).exists()


def test_a_note_of_an_earlier_version(two):
    """It set each server's backups folder, then saved the place; its note doesn't say how far that was."""
    work, fresh, opened = two
    for saved in (False, True):
        hub = fresh()
        roots = {sid: d.m.config.root for sid, d in hub.daemons.items()}
        new = work / "new"
        new.mkdir()
        for sid, root in roots.items():
            os.rename(root / "backups", new / sid)
            configmod.set_value(root / configmod.CONFIG_NAME, "backups", "dir", configmod.toml_string(str(new / sid)))
        if saved:
            hub._save_locations({**hub.locations(), "backups": new})
        hub.state_dir.mkdir(exist_ok=True)
        (hub.state_dir / locmod.JOURNAL).write_text(json.dumps({
            "kind": "backups", "old": None, "new": str(new), "phase": "moving",
            "extra": {"tomls": {str(root / configmod.CONFIG_NAME): "backups" for root in roots.values()}},
            "items": [{"src": str(root / "backups"), "dst": str(new / sid), "how": "rename", "done": True} for sid, root in roots.items()]}))
        now = opened()
        told = now.recover_move()
        assert (told is None) is saved
        agrees(now)


def test_settings_that_are_as_they_should_be_arent_written(two, monkeypatch):
    work, fresh, _ = two
    hub = fresh()
    path = hub.daemons["one"].m.config.path
    configmod.set_value(path, "backups", "dir", '"there"')
    monkeypatch.setattr(configmod, "write_text", lambda *a: pytest.fail("written"))
    assert put_tomls({str(path): "there", str(work / "gone.toml"): "x"}) is True


def test_values_ready_before_theyre_used(tmp_path):
    tmp_path = tmp_path / "files"
    tmp_path.mkdir()
    a, b = tmp_path / "a.toml", tmp_path / "b.toml"
    a.write_text("[backups]\nkeep = 5\n")
    b.write_text("[backups]\ndir = 'x'  # mine\n")
    with configmod.ready_values({a: '"new"', b: None}, "backups", "dir") as put:
        assert '"new"' not in a.read_text() and len(list(tmp_path.iterdir())) == 4
        configmod.set_value(a, "backups", "keep", "7")  # (meanwhile, on another page)
        assert put() == []
    assert configmod.read_text(a).count("7") == 1 and '"new"' in a.read_text() and "dir" not in b.read_text()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.toml", "b.toml"]
    with configmod.ready_values({a: '"other"'}, "backups", "dir"):
        pass  # (never used)
    assert "other" not in a.read_text() and len(list(tmp_path.iterdir())) == 2


@pytest.mark.parametrize("how", ["off", "full"])
def test_an_import_whose_backups_move_to_the_chosen_folder(tmp_path, make_config, http, modrinth, monkeypatch, how):
    """Cut off at any step once it's a server: its settings name the folder its backups are in."""
    _, m = installed(make_config, http, modrinth)
    m.config.backups.dir.mkdir(exist_ok=True)
    for p in m.config.backups.dir.iterdir():
        p.unlink()
    (m.config.backups.dir / "20260101-000000-x.tar.gz").write_text("mine")
    write_properties(m.server_dir / "server.properties", {"motd": "mine"})
    export = transfer.export(m, tmp_path / "x.craft-conductor.zip", include_backups=True)
    work = tmp_path / "work"

    def opened():
        hub = Hub(work / "home", make_manager=lambda c: manager(c, http, ["1.21.1"]), http=http, tick=0.1)
        hub._attach = lambda sid, root: None
        return hub
    places, at, total = set(), 0, 1
    while at <= total:
        shutil.rmtree(work, ignore_errors=True)
        hub = opened()
        hub._save_locations({**hub.locations(), "backups": work / "chosen"})
        real, seen = hub._imported_backups, []

        def backups(root, sid):
            with monkeypatch.context() as mp:
                steps = Steps(mp, how, at)
                try:
                    real(root, sid)
                finally:
                    seen.append(steps.n)
        hub._imported_backups = backups
        try:
            hub.import_archive(export)
        except Off:
            pass
        if not at:
            total = seen[0]
        now = opened()
        now.recover_move()
        (sid, root), = now.discover().items()
        cfg = configmod.load(root)
        assert [p.read_text() for p in cfg.backups.dir.glob("*.tar.gz")] == ["mine"], (at, cfg.backups.dir)
        assert not (now.state_dir / locmod.JOURNAL).exists()
        places.add(cfg.backups.dir)
        at += 1
    assert total > 5 and places == {work / "chosen" / sid, root / "backups"}
