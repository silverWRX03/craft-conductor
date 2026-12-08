"""The locked part of a backup (passwords, banned addresses), opened again when it's restored (lockbox.py)."""
import io
import os

import pytest

from craft_conductor import lockbox, private


def _locked(tmp_path):
    src = tmp_path / "secrets.tar.gz"
    src.write_bytes(b"rcon.password=hunter2\n" * 5000)
    locked = tmp_path / "locked.bin"
    lockbox.lock_file(src, locked)
    return src, locked


def test_what_is_opened_is_this_accounts_only(tmp_path, monkeypatch):
    """It was written with the folder's usual access (readable by everyone on Linux, with the usual umask)."""
    src, locked = _locked(tmp_path)
    protected = []
    real = private.protect
    monkeypatch.setattr(private, "protect", lambda p: (protected.append(p), real(p))[1])
    out = tmp_path / "opened.tar.gz"
    lockbox.unlock_file(locked, out)
    assert out.read_bytes() == src.read_bytes()
    assert out in protected
    if os.name != "nt":
        assert out.stat().st_mode & 0o077 == 0


def test_a_locked_part_cut_short_while_its_opened_is_an_error(tmp_path, monkeypatch):
    """Cut short after it was checked (and before it was read again to open it), opening it went round
    for ever."""
    _, locked = _locked(tmp_path)
    reads = {"empty": 0}

    class Shrinking(io.FileIO):
        checked = False

        def seek(self, *a):
            Shrinking.checked = True
            return super().seek(*a)

        def read(self, n=-1):
            if not Shrinking.checked:
                return super().read(n)
            reads["empty"] += 1
            if reads["empty"] > 3:
                raise RuntimeError("it went round for ever")
            return b""

    real_open = open
    monkeypatch.setattr(lockbox, "open", lambda p, mode="r", *a, **k: Shrinking(p, "rb") if p == locked
                        else real_open(p, mode, *a, **k), raising=False)
    with pytest.raises(ValueError, match="cut short"):
        lockbox.unlock_file(locked, tmp_path / "opened.tar.gz")


@pytest.mark.skipif(os.name == "nt", reason="on Windows the folder has the server folder's own access")
def test_a_restores_unpacking_folder_is_this_accounts_only(tmp_path, monkeypatch):
    from craft_conductor import backup
    server = tmp_path / "server"
    server.mkdir()
    (server / "server.properties").write_text("rcon.password=hunter2\n")
    archive = backup.create(server, tmp_path / "backups", "manual", [])
    seen = []
    real = backup._complete
    monkeypatch.setattr(backup, "_complete", lambda staging, *a: (seen.append(staging.stat().st_mode & 0o777),
                                                                  real(staging, *a))[1])
    old = os.umask(0o022)
    try:
        backup.restore(archive, server)
    finally:
        os.umask(old)
    assert seen == [0o700]
