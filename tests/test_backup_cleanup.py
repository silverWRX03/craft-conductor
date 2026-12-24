"""An old backup that can't be deleted (a virus scanner or a sync program has it open) doesn't turn what just worked
into a failure, and goes at the next clean-up (#623)."""

import errno
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import backup, doctor, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon

from test_hub import login
from test_manager import manager, update


@pytest.fixture
def held(monkeypatch):
    """The backups another program has open, by a part of their name: they can't be deleted, as on Windows."""
    names: set[str] = set()
    real = Path.unlink

    def unlink(self, *a, **kw):
        if self.name.endswith(backup.SUFFIX) and any(part in self.name for part in names):
            raise PermissionError(errno.EACCES, "another program has it open", str(self))
        return real(self, *a, **kw)
    monkeypatch.setattr(Path, "unlink", unlink)
    return names


def files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))


def some(folder: Path, *labels: str) -> list[Path]:
    """Backups made before today, oldest first, each with its note."""
    folder.mkdir(parents=True, exist_ok=True)
    out = [folder / f"2025010{i}-120000-{label}.tar.gz" for i, label in enumerate(labels, 1)]
    for path in out:
        path.write_bytes(b"x")
        snapshots.note_path(path).write_text("{}")
    return out


def installed(make_config, http, modrinth, **kw):
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    return manager(make_config([ModSpec("modrinth", "goodmod")], **kw), http, ["1.21.1"])


def test_a_first_install_works_when_its_own_copy_cant_be_deleted(make_config, http, modrinth, held, caplog):
    m = installed(make_config, http, modrinth)
    folder = m.config.backups.dir
    held.add("before-install")
    with caplog.at_level(logging.INFO):
        result = update(m)
    assert result.ok, result.message
    assert m.lock.installed and result.backup is None
    left = [n for n in files(folder) if n.endswith(".tar.gz")]
    assert len(left) == 1 and "before-install" in left[0]
    assert sum("isn't needed any more" in r.message for r in caplog.records) == 1
    assert not any("was removed" in r.message for r in caplog.records)
    # Never offered as a backup (restoring it would take the whole install away), and it takes no other one's place.
    assert backup.list_backups(folder) == [] and snapshots.listing(folder) == {}
    mine = some(folder, "one", "two")
    caplog.clear()
    assert backup.prune(folder, 2) == [] and all(p.exists() for p in mine)
    assert not caplog.records  # (said once, not at every clean-up)
    held.clear()
    backup.prune(folder, 2)
    assert files(folder) == sorted(n for p in mine for n in (p.name, p.name + ".json"))


def test_an_update_works_when_an_old_backup_cant_be_deleted(make_config, http, modrinth, held, caplog):
    m = installed(make_config, http, modrinth, keep=1)
    assert update(m).ok
    folder = m.config.backups.dir
    stuck, other = some(folder, "stuck", "other")
    modrinth.version("AAA", "2.0", ["1.21.1"])
    held.add("stuck")
    result = update(m)
    assert result.ok, result.message
    assert [x.version_number for x in m.lock.mods] == ["2.0"]
    assert backup.list_backups(folder) == [stuck, result.backup] and not other.exists()
    assert any("couldn't delete the old backup" in r.message and stuck.name in r.message for r in caplog.records)
    held.clear()
    backup.prune(folder, 1)
    assert files(folder) == [result.backup.name, result.backup.name + ".json"]


def test_a_backup_is_made_checked_and_copied_when_an_old_one_cant_be_deleted(make_config, http, modrinth, held, tmp_path):
    m = installed(make_config, http, modrinth, keep=1)
    assert update(m).ok
    copies = tmp_path / "usb"
    copies.mkdir()
    m.config.backups.copy_to, m.config.backups.copy_keep = copies, 1
    d = Daemon(m, autostart=False)
    said = d.backup_now("first")
    assert "(copied to" in said
    held.add("first")
    said = d.backup_now("second")
    assert "created" in said and "(copied to" in said, said  # (its copy isn't said to have failed either)
    for folder in (m.config.backups.dir, next(p for p in copies.iterdir() if p.is_dir())):
        assert [p.name.split("-", 2)[2] for p in backup.list_backups(folder)] == ["first.tar.gz", "second.tar.gz"]


def test_a_backups_folder_that_cant_be_read_fails_nothing(tmp_path, monkeypatch):
    def unreadable(self, pattern, **kw):
        raise OSError("the backups can't be read")
    monkeypatch.setattr(Path, "glob", unreadable)
    assert backup.prune(tmp_path, 3) == []
    with pytest.raises(OSError):
        backup.prune(tmp_path, 3, asked=True)


def test_deleting_old_backups_yourself_still_says_when_one_stays(hub_env, held, monkeypatch):
    hub, c = hub_env
    login(c)
    folder = hub.get("alpha").m.config.backups.dir
    stuck, second, *newest = some(folder, "stuck", "second", "a", "b", "c")
    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda path: SimpleNamespace(total=100 << 30, used=99 << 30, free=1 << 30))
    held.add("stuck")
    status, said, _ = c.post("/api/servers/alpha/doctor/fix", {"action": "prune-backups"})
    assert status == 400 and "another program has it open" in json.dumps(said), said
    assert backup.list_backups(folder) == [stuck, *newest] and not second.exists()  # (the room the others took is free)
    held.clear()
    status, said, _ = c.post("/api/servers/alpha/doctor/fix", {"action": "prune-backups"})
    assert status == 200 and "Deleted 1 old backup(s)" in said["message"], said
    assert backup.list_backups(folder) == newest
