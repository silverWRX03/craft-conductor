"""An import is a server only once it's whole (#745): cut off, it was half a server on the list, with the original's folders."""
import errno
import json
import os
import shutil
import threading
from pathlib import Path

import pytest

from craft_conductor import config as configmod, locations as locmod, removal, safearchive, transfer
from craft_conductor.hub import Hub
from craft_conductor.properties import read_properties, write_properties

from test_manager import manager
from test_rehearsal import installed
from test_web import wait_for


class Off(BaseException):
    """The computer goes off here: nothing after it runs."""


@pytest.fixture
def original(tmp_path, make_config, http, modrinth):
    """A server with its server folder and its backups in places of their own, on port 25570, and an export of it with its
    backups: ``new_hub()`` opens Craft Conductor on another home."""
    cfg, m = installed(make_config, http, modrinth)
    far, own = tmp_path / "far", tmp_path / "own backups"
    cfg.server.dir.rename(far)
    write_properties(far / "server.properties", {"motd": "Survival", "server-port": "25570"})
    for section, value in {"server": far, "backups": own}.items():
        configmod.set_value(cfg.path, section, "dir", configmod.toml_string(str(value)))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    own.mkdir(exist_ok=True)
    (own / "20260101-000000-x.tar.gz").write_bytes(b"a backup")
    export = transfer.export(m, tmp_path / "x.craft-conductor.zip", include_backups=True)
    home = tmp_path / "home"
    (home / "servers").mkdir(parents=True)

    def new_hub():
        hub = Hub(home, make_manager=lambda c: manager(c, http, ["1.21.1"]), http=http, tick=0.1)
        hub._attach = lambda sid, root: attached.append(sid)
        return hub
    attached: list[str] = []
    return new_hub, export, home, attached


def opened_again(new_hub):
    """The next start, as Hub.run does it."""
    hub = new_hub()
    hub.recover_move()
    hub.drop_unfinished()
    wait_for(lambda: not any(t.name == "imports-clean" for t in threading.enumerate()))
    return hub


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


STEPS = {"while it unpacks": (safearchive, "open_new", 9), "at its settings": (transfer, "_new_rcon_password", 1),
         "at its name and port": (Hub, "_fit_import", 1), "just before it's a server": (removal, "rename", 1)}


@pytest.mark.parametrize("step", STEPS)
def test_an_import_thats_cut_off_is_gone(original, monkeypatch, step):
    new_hub, export, home, _ = original
    where, name, nth = STEPS[step]
    real, calls = getattr(where, name), []

    def off(*a, **kw):
        calls.append(1)
        if len(calls) == nth:
            raise Off
        return real(*a, **kw)
    with monkeypatch.context() as mp:
        mp.setattr(where, name, off)
        with pytest.raises(Off):
            new_hub().import_archive(export)
    assert new_hub().discover() == {}  # (not even before it's cleaned up)
    assert any((home / "servers").iterdir())
    hub = opened_again(new_hub)
    assert list((home / "servers").iterdir()) == []
    sid, _ = hub.import_archive(export)
    assert list(hub.discover()) == [sid] == ["survival"]


@pytest.mark.parametrize("backups", [False, True])
@pytest.mark.parametrize("when", ["copying", "switching", "after"])
def test_cut_off_at_its_backups_its_a_whole_server(original, tmp_path, monkeypatch, backups, when):
    new_hub, export, home, _ = original
    hub = new_hub()
    if backups:
        hub._save_locations({**hub.locations(), "backups": tmp_path / "all backups"})
    want = files_of_a_whole_import(new_hub, export, home, tmp_path)

    def off(*a, **kw):
        raise Off
    with monkeypatch.context() as mp:
        if when == "after":
            mp.setattr(hub, "_attach", off)
        elif when == "switching":
            real = hub.set_server_backups
            mp.setattr(hub, "set_server_backups", lambda cfg, sid, loc: off() if (cfg.root / "backups").parent.parent == home / "servers"
                       and loc is not None else real(cfg, sid, loc))
        else:
            mp.setattr(locmod.Mover, "run", off)
        if backups or when == "after":
            with pytest.raises(Off):
                hub.import_archive(export)
        else:
            hub.import_archive(export)
    hub = opened_again(new_hub)
    (sid, root), = hub.discover().items()
    cfg = configmod.load(root)
    assert files(root / "server") == want
    assert cfg.server.dir == root / "server" and cfg.backups.dir in (root / "backups", tmp_path / "all backups" / sid)
    assert [p.name for p in cfg.backups.dir.glob("*.tar.gz")] == ["20260101-000000-x.tar.gz"]  # (its settings and its files agree)


def files_of_a_whole_import(new_hub, export, home, tmp_path):
    hub = new_hub()
    sid, _ = hub.import_archive(export)
    found = files(home / "servers" / sid / "server")
    shutil.rmtree(home / "servers" / sid)
    shutil.rmtree(tmp_path / "all backups", ignore_errors=True)
    return found


def test_a_full_disk_in_the_last_steps_leaves_nothing(original, monkeypatch):
    """The page said that the import had failed, and the next time it was on the list, with the original's name and port."""
    new_hub, export, home, attached = original
    hub = new_hub()

    def full(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as mp:
        mp.setattr(configmod, "unset_value", full)
        with pytest.raises(transfer.TransferError, match="couldn't import it: .*No space left"):
            hub.import_archive(export)
        mp.undo()
        for where, name in ((hub, "_starts_clean"), (locmod.os, "fsync")):  # (the last step, and the first)
            mp.setattr(where, name, full)
            with pytest.raises(transfer.TransferError, match="No space left"):
                hub.import_archive(export)
            mp.undo()
    assert list((home / "servers").iterdir()) == [] and attached == []


def test_what_goes_wrong_once_its_listed_isnt_a_failed_import(original, monkeypatch, tmp_path):
    new_hub, export, home, _ = original
    hub = new_hub()
    hub._save_locations({**hub.locations(), "backups": tmp_path / "all backups"})

    def fails(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(locmod.Mover, "_note", fails)
    monkeypatch.setattr(hub, "_attach", fails)
    sid, _ = hub.import_archive(export)
    assert configmod.load(hub.discover()[sid]).backups.dir == home / "servers" / sid / "backups"


def test_a_whole_import_is_as_it_was(original, tmp_path):
    """Its folders, and a name and a port that are taken."""
    new_hub, export, home, attached = original
    hub = new_hub()
    hub._save_locations({**hub.locations(), "backups": tmp_path / "all backups"})
    first, _ = hub.import_archive(export)
    assert first == "survival" and attached == [first]
    root = home / "servers" / first
    assert sorted(p.name for p in (home / "servers").iterdir()) == [first]
    cfg = configmod.load(root)
    assert (cfg.server.dir, cfg.backups.dir) == (root / "server", tmp_path / "all backups" / first)
    assert files(tmp_path / "all backups" / first) == ["20260101-000000-x.tar.gz"] and not (root / "backups").exists()
    assert cfg.backups.copy_to is None and "backups" in cfg.path.read_text(encoding="utf-8")
    again = Hub(home, make_manager=hub.make_manager, http=hub.http, tick=0.1)
    again.scan()
    try:
        second, _ = again.import_archive(export)
        props = read_properties(home / "servers" / second / "server" / "server.properties")
        assert second == "survival-2" and props["motd"] == "Survival (2)" and props["server-port"] != "25570" and second in again.daemons
        # (a copy to try a beta: its name, and its settings changed before it's listed)
        seen = []
        third, _ = again.import_archive(export, "A beta", lambda r: seen.append((r, sorted(again.discover()))))
        assert third == "a-beta" and seen[0][1] == sorted([first, second]) and not seen[0][0].exists()
    finally:
        for d in again.daemons.values():
            d.stop_requested.set()


def test_a_scanner_that_holds_a_file_for_a_moment(original, monkeypatch):
    new_hub, export, home, _ = original
    hub, real, tries = new_hub(), Path.rename, []

    def held(self, target):
        tries.append(1)
        if self.parent.name.startswith(locmod.UNFINISHED) and (len(tries) < 4 or forever):
            raise PermissionError(13, "Access is denied", str(self), 5, str(target))
        return real(self, target)
    monkeypatch.setattr(Path, "rename", held)
    forever = False
    sid, _ = hub.import_archive(export)
    assert sid in hub.discover() and len(tries) == 4
    forever, wait = True, removal.rename.__defaults__
    monkeypatch.setattr(removal.rename, "__defaults__", (0.5,))
    with pytest.raises(transfer.TransferError, match="couldn't import it"):
        hub.import_archive(export)
    assert wait == (60.0,) and list(hub.discover()) == [sid]
    assert [p.name for p in (home / "servers").iterdir()] == [sid]


def test_a_path_isnt_longer_while_it_unpacks(original, monkeypatch):
    """Windows has a longest path: what fits where the server ends up has to fit before that too."""
    new_hub, export, home, _ = original
    real, seen = transfer.import_into, []

    def import_into(archive, root, **kw):
        seen.append(len(str(root)))
        return real(archive, root, **kw)
    monkeypatch.setattr(transfer, "import_into", import_into)
    sid, _ = new_hub().import_archive(export)
    assert seen == [len(str(home / "servers" / sid))]


def test_only_what_this_craft_conductor_made_is_cleaned_up(original, tmp_path):
    new_hub, export, home, _ = original
    servers = home / "servers"
    mine = locmod.start_unfinished(servers, home / configmod.STATE_DIR, "survival")
    mine.mkdir()
    (mine / "craft-conductor.toml").write_text("[server]\n")
    another = locmod.start_unfinished(servers, tmp_path / "another", "survival")
    another.mkdir()
    (servers / ".new3").mkdir()
    (servers / ".new3" / "world").mkdir()     # (a folder of somebody's own, without the note)
    odd = servers / ".new4"
    (odd / "world").mkdir(parents=True)       # (a note that names something else)
    (odd / locmod.UNFINISHED_NOTE).write_text(json.dumps({"for": locmod._norm(home / configmod.STATE_DIR), "folder": "../survival"}))
    (servers / "survival").mkdir()
    with_more = locmod.start_unfinished(servers, home / configmod.STATE_DIR, "survival")
    with_more.mkdir()
    (with_more.parent / "notes.txt").write_text("mine")
    opened_again(new_hub)
    assert not mine.parent.exists() and another.is_dir() and (servers / ".new3" / "world").is_dir()
    assert (odd / "world").is_dir() and (servers / "survival").is_dir()
    assert [p.name for p in with_more.parent.iterdir()] == ["notes.txt"]


@pytest.mark.parametrize("note", [False, True])
def test_one_thats_only_begun_goes_too(original, note):
    new_hub, export, home, _ = original
    (home / "servers" / ".new").mkdir()
    (home / "servers" / ".newer").mkdir()  # (somebody's own)
    if note:
        (home / "servers" / ".new" / locmod.UNFINISHED_NOTE).touch()
    opened_again(new_hub)
    assert [p.name for p in (home / "servers").iterdir()] == [".newer"]


def test_the_next_start_cleans_up_by_itself(original):
    new_hub, export, home, _ = original
    half = locmod.start_unfinished(home / "servers", home / configmod.STATE_DIR, "survival")
    half.mkdir()
    hub = new_hub()
    hub._web.port = 0
    t = threading.Thread(target=hub.run, daemon=True)
    t.start()
    try:
        wait_for(lambda: not half.parent.exists(), timeout=30)
    finally:
        hub.stop_requested.set()
        t.join(30)
