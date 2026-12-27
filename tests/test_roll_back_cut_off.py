"""A roll back that's cut off once the backup's files are in, or that can't write the settings or the list then (#744):
the files, the settings, the list and the modpack's record go back together, or none of them does, and it's said."""

import errno
import json
import os
import shutil
from pathlib import Path

import pytest

from craft_conductor import backup, config as configmod, lock as lockmod, manager as managermod, private, removal, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.manager import UpgradeError

from test_manager import manager, update
from test_restore_cut_off import Off, put

PARTS = ["mods", "configs", "players", "maps"]
CHANGES = ("rename", "replace", "unlink", "rmdir", "mkdir")
DONE, NOTE = "done.json", "note.json"  # (in .craft-conductor/roll-back)
PACK = f"{configmod.STATE_DIR}/modpack.json"


def fresh(root, http):
    return manager(configmod.load(root), http, ["1.21.1", "1.21.2"])


def is_now(root: Path) -> dict[str, bytes]:
    """All that a roll back changes: the server folder, the settings, the list, the pack's record and the players' files."""
    out = {}
    for name in ("server", "client-mods", configmod.CONFIG_NAME, lockmod.LOCK_NAME, PACK):
        for p in ([root / name] if (root / name).is_file() else (root / name).rglob("*")):
            if p.is_file():
                out[p.relative_to(root).as_posix()] = p.read_bytes()
    return out


def beside(root: Path) -> list[str]:
    left = [p.name for p in root.iterdir() if p.name.startswith(("server.", ".craft-conductor.")) or p.name.endswith(".rollback")]
    return sorted(left + [p.name for p in (root / configmod.STATE_DIR).glob("roll-back*")])


@pytest.fixture
def root(make_config, http, modrinth):
    """A server that was updated to another Minecraft after its backups: one of all of it, one without its world, and one
    without details. Since then its pack has another record, its difficulty changed, and two mod files changed sides."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    root = cfg.root
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    put(root, {"server/world/level.dat": b"then", "server/config/good.toml": b"then", "server/mods/was-the-servers.jar": b"one",
               "client-mods/was-theirs.jar": b"two", PACK: b'{"files": {}, "version": "1"}'})
    configmod.set_value(cfg.path, "curseforge", "api_key", '"a key then"')
    m.reload_config()
    for label, holds in (("whole", None), ("without", PARTS), ("nodetails", None)):
        archive = backup.create(m.server_dir, cfg.backups.dir, label, [], holds)
        if label != "nodetails":
            snapshots.record(archive, m, holds)
    modrinth.version("AAA", "1.1", ["1.21.2"])
    for name in ("server/mods/was-the-servers.jar", "client-mods/was-theirs.jar"):  # (an unknown mod holds a new Minecraft back)
        (root / name).unlink()
    m = fresh(root, http)
    assert update(m).ok and m.lock.minecraft == "1.21.2"
    put(root, {"server/world/level.dat": b"played on", "server/config/good.toml": b"now", PACK: b'{"files": {}, "version": "2"}'})
    put(root, {"client-mods/was-the-servers.jar": b"one", "server/mods/was-theirs.jar": b"two"})
    configmod.set_value(cfg.path, "curseforge", "api_key", '"a key now"')
    return root


def archive(root: Path, label: str) -> Path:
    return next((root / "backups").glob(f"*-{label}.tar.gz"))


def page(m, label="whole"):
    return snapshots.roll_back(archive(m.config.root, label), m)


def command(m, label="whole"):
    return snapshots.restore_files(archive(m.config.root, label), m)[1]


WAYS = {"the page": (page, "whole"), "without the world": (page, "without"), "without details": (page, "nodetails"),
        "the command": (command, "whole")}


class Cut:
    """The power goes at the ``at``th change under ``root``: that one and all later ones don't happen."""

    def __init__(self, monkeypatch, root: Path, at: int):
        self.seen, self.what, self.at, self.root, self.mp = 0, "", at, str(root), monkeypatch

    def __enter__(self):
        self.context = self.mp.context()
        mp = self.context.__enter__()
        for name in CHANGES:
            mp.setattr(os, name, self.counted(name, getattr(os, name)))
        return self

    def __exit__(self, *e):
        self.context.__exit__(*e)

    def counted(self, name, real):
        def act(path, *a, **k):
            if self.root in str(path) or not os.path.isabs(str(path)):  # (Linux: a name in a folder that's being deleted)
                self.seen += 1
                if self.at and self.seen >= self.at:
                    self.what = self.what or f"{name} {path}"
                    raise Off
            return real(path, *a, **k)
        return act


class Again:
    """The same server, as often as it takes."""

    def __init__(self, root: Path, keep: Path):
        self.root, self.keep = root, keep
        shutil.copytree(root, keep)

    def __call__(self):
        for p in list(self.root.parent.iterdir()):
            if p.name == self.root.name:
                shutil.rmtree(p)
        shutil.copytree(self.keep, self.root)


@pytest.mark.parametrize("way", WAYS)
def test_cut_off_at_every_change(root, http, tmp_path, monkeypatch, way):
    job, label = WAYS[way]
    before, again = is_now(root), Again(root, tmp_path / "kept")
    with Cut(monkeypatch, root, 0) as count:
        job(fresh(root, http), label)
    after, name = is_now(root), archive(root, label).name
    assert before != after and not beside(root)
    undone = finished = 0
    for at in range(1, count.seen + 1):
        again()
        m = fresh(root, http)
        with Cut(monkeypatch, root, at) as cut, pytest.raises(Off):
            job(m, label)
        m = fresh(root, http)
        m.recover()
        said, now = (m.recovered or {}).get("message", ""), is_now(root)
        assert now in (before, after), cut.what
        if f"the roll back to {name} was interrupted, so everything was put back as it was before it" in said:
            undone += 1
            assert now == before and not beside(root), cut.what
        elif f"the roll back to {name} had finished" in said:
            finished += 1
            assert now == after and not beside(root), cut.what
        assert m.lock.to_dict() == lockmod.load(root).to_dict() and m.config.curseforge_api_key in (root / configmod.CONFIG_NAME).read_text()
        fresh(root, http).recover()
        assert is_now(root) == now and not beside(root), cut.what
    assert undone > 5 and finished > 5


@pytest.mark.parametrize("way", ["the page", "without the world"])
def test_cut_off_again_while_its_undone(root, http, tmp_path, monkeypatch, way):
    """Each step of the undo can be done again; when nothing is left of it, it's said all the same."""
    job, label = WAYS[way]
    before, real = is_now(root), private.replace

    with monkeypatch.context() as mp:
        mp.setattr(private, "replace", lambda a, b: (_ for _ in ()).throw(Off) if Path(b).name == DONE else real(a, b))
        with pytest.raises(Off):
            job(fresh(root, http), label)
    assert is_now(root) != before
    again = Again(root, tmp_path / "kept")
    with Cut(monkeypatch, root, 0) as count:
        assert "was interrupted" in fresh(root, http).recover()
    assert is_now(root) == before and count.seen > 10
    for at in range(1, count.seen + 1):
        again()
        m = fresh(root, http)
        with Cut(monkeypatch, root, at) as cut, pytest.raises(Off):
            m.recover()
        fresh(root, http).recover()
        assert is_now(root) == before, cut.what
        fresh(root, http).recover()
        assert is_now(root) == before and not beside(root), cut.what


def full(path):
    return OSError(errno.ENOSPC, "No space left on device", str(path))


def held(path):
    return PermissionError(13, "The process cannot access the file because it is being used by another process", str(path) + ".x", 32, str(path))


def failing(mp, name: str, error, times: int = 99):
    """Writing the file ``name`` goes wrong."""
    left = [times]

    def wrap(real):
        def replace(a, b, *x, **k):
            if Path(b).name == name and left[0]:
                left[0] -= 1
                raise error(b)
            return real(a, b, *x, **k)
        return replace
    mp.setattr(os, "replace", wrap(os.replace))
    mp.setattr(private, "_BUSY_WAITS", ())
    mp.setattr(configmod.time, "sleep", lambda s: None)


@pytest.mark.parametrize("error, why", [
    (full, "the disk is full"),
    (held, "{name} is open in another program (or Windows won't let Craft Conductor change it): close it and try again")])
@pytest.mark.parametrize("way, name", [*((w, n) for w in ("the page", "without the world") for n in (
    configmod.CONFIG_NAME, lockmod.LOCK_NAME, "modpack.json")), ("without details", lockmod.LOCK_NAME), ("the command", lockmod.LOCK_NAME)])
def test_a_file_that_cant_be_written(root, http, monkeypatch, way, name, error, why):
    job, label = WAYS[way]
    before, m = is_now(root), fresh(root, http)
    with monkeypatch.context() as mp:
        failing(mp, name, error)
        with pytest.raises(backup.RestoreError) as e:
            job(m, label)
    assert str(e.value) == (f"the backup {archive(root, label).name} can't be restored: {why.format(name=name)}. "
                            "The server was left as it was")
    assert is_now(root) == before and not beside(root) and fresh(root, http).recover() is None
    assert m.lock.minecraft == "1.21.2" and m.config.curseforge_api_key == "a key now"
    job(m, label)
    assert m.lock.loader_version is None if way == "without details" else m.lock.minecraft == "1.21.1"
    assert not beside(root)


@pytest.mark.parametrize("way", ["the page", "the command"])
def test_a_full_disk_while_the_players_get_their_file_back(root, http, monkeypatch, way):
    """Half a mod file isn't left for them."""
    job, label = WAYS[way]
    before, real = is_now(root), shutil.copy2

    def copy2(src, dst, **k):
        if Path(dst).parent.name == "client-mods":
            Path(dst).write_bytes(b"t")
            raise full(dst)
        return real(src, dst, **k)
    with monkeypatch.context() as mp:
        mp.setattr(shutil, "copy2", copy2)
        with pytest.raises(backup.RestoreError, match="the disk is full. The server was left as it was$"):
            job(fresh(root, http), label)
    assert is_now(root) == before and not beside(root)


def test_when_undoing_it_fails_too(root, http, monkeypatch):
    """The settings are held open when they're to go back: that's said, the server doesn't start like that, and the next start undoes it."""
    before, m = is_now(root), fresh(root, http)
    name, started, d = archive(root, "whole").name, [], Daemon(m, autostart=False)
    monkeypatch.setattr(m, "start_server", lambda *a, **k: started.append(1))
    with monkeypatch.context() as mp:
        real, seen = os.replace, []

        def replace(a, b, *x, **k):
            if Path(b).name == lockmod.LOCK_NAME or Path(b).name == configmod.CONFIG_NAME and seen:
                seen.append(1)
                raise held(b)
            return real(a, b, *x, **k)
        mp.setattr(os, "replace", replace)
        mp.setattr(private, "_BUSY_WAITS", ())
        with pytest.raises(backup.RestoreError) as e:
            page(m)
        assert str(e.value).startswith(f"the roll back to {name} failed: {lockmod.LOCK_NAME} is open in another program")
        assert f"failed too: {configmod.CONFIG_NAME} is open" in str(e.value) and str(e.value).endswith("tried again when the server starts")
        with pytest.raises(UpgradeError, match=f"in the middle of a roll back to {name}, and putting everything back as it was before failed: "):
            d.start_server()
        assert not started
    d.start_server()
    assert is_now(root) == before and not beside(root) and started


def test_when_only_the_folder_cant_go_back(root, http, monkeypatch):
    """A file in the server's folder is held open while a roll back on a full disk is undone. What the page saves until the
    next start is saved from what was there before, so that start ends with the folder and the list the same."""
    before, m = is_now(root), fresh(root, http)
    was, d = m.lock.minecraft, Daemon(m, autostart=False)
    archive(root, "whole")
    monkeypatch.setattr(m, "start_server", lambda *a, **k: None)
    with monkeypatch.context() as mp:
        real, rename, seen = private.replace, removal.rename, []

        def full(a, b):
            if Path(b).name == DONE:
                seen.append(1)
                raise OSError(errno.ENOSPC, "No space left on device", str(b))
            return real(a, b)

        def in_use(a, b, *x, **k):
            if Path(a) == m.server_dir and seen:
                raise held(a)
            return rename(a, b, *x, **k)
        mp.setattr(private, "replace", full)
        mp.setattr(removal, "rename", in_use)
        with pytest.raises(backup.RestoreError, match="failed too"):
            page(m)
    assert m.lock.minecraft == was == lockmod.load(root).minecraft
    lockmod.save(root, m.lock, touch=False)  # (a note about a mod, say)
    d.start_server()
    assert is_now(root) == before and not beside(root)


def cut_before_its_done(root, http, monkeypatch, job=page):
    real = private.replace
    with monkeypatch.context() as mp:
        mp.setattr(private, "replace", lambda a, b: (_ for _ in ()).throw(Off) if Path(b).name == DONE else real(a, b))
        with pytest.raises(Off):
            job(fresh(root, http))


def test_a_new_roll_back_after_one_that_was_cut_off(root, http, monkeypatch):
    """The secrets, folders and link it keeps are the ones from before the first."""
    cut_before_its_done(root, http, monkeypatch)
    m = fresh(root, http)
    command(m)
    assert m.config.curseforge_api_key == "a key now" and m.lock.minecraft == "1.21.1" and not beside(root)


def test_after_an_older_version_was_opened(root, http, monkeypatch):
    """It doesn't know the note, and went on with the server as it is: nothing is taken from it any more."""
    cut_before_its_done(root, http, monkeypatch)
    (root / "server.restoring" / backup.KEPT).unlink()  # (0.31.4's backup.recover)
    put(root, {"server/world/level.dat": b"played on with 0.31.4"})
    now = is_now(root)
    assert fresh(root, http).recover() is None
    assert is_now(root) == now and not (root / configmod.STATE_DIR / "roll-back").exists()


@pytest.mark.parametrize("what", ["server/world/region/r.9.9.mca", "server/another world/level.dat"])
def test_what_was_put_there_since_isnt_deleted(root, http, monkeypatch, what):
    before = is_now(root)
    cut_before_its_done(root, http, monkeypatch)
    put(root, {what: b"mine"})
    m = fresh(root, http)
    m.recover()
    kept, = (root / x for x in beside(root))
    assert f"the server's folder had changed since: as it was then, it's in {kept}" in m.recovered["message"]
    assert (kept / what).read_bytes() == b"mine" and is_now(root) == before
    page(m)
    assert (kept / what).read_bytes() == b"mine" and fresh(root, http).recover() is None


def test_an_interrupted_update_is_put_right_after_it(root, http, monkeypatch):
    """Rolling back had taken its note away already: it's back, or its half would stay."""
    note = root / configmod.STATE_DIR / managermod.JOURNAL
    note.write_text(json.dumps({"title": "Good Mod 1.2", "archive": None, "plan": "",
                                "lock": fresh(root, http)._lock_stamp()}))
    cut_before_its_done(root, http, monkeypatch)
    assert not note.exists()
    m = fresh(root, http)
    m.recover()
    assert "was interrupted, so everything was put back" in m.recovered["message"]
    assert "also: the interrupted install (Good Mod 1.2) starts again" in m.recovered["message"] and not note.exists()


def test_a_damaged_note(root, http, monkeypatch):
    before = is_now(root)
    cut_before_its_done(root, http, monkeypatch)
    (root / configmod.STATE_DIR / "roll-back" / NOTE).write_bytes(b"\0" * 9)
    assert "the roll back to a backup was interrupted" in fresh(root, http).recover()
    now = is_now(root)
    assert {k: v for k, v in now.items() if not k.startswith("client-mods/")} == {
        k: v for k, v in before.items() if not k.startswith("client-mods/")}
    assert before.items() <= now.items()  # (a copy the players got stays: nothing says that they hadn't it)
