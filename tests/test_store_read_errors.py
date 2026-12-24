"""A people, paired-phone, passkey or notification file that can't be read for a moment (Windows: another
program has it open) is an error, not "there are none": inviting someone, pairing a phone, adding a
passkey or turning notifications on then wrote only the new one, and everyone else's were gone."""
import ast
import json
from pathlib import Path

import pytest

from craft_conductor import passkeys, private, push, users, webauth


STORES = {"users.json", "devices.json", "passkeys.json", "push.json"}


@pytest.fixture
def locked(monkeypatch):
    """Reading the stores fails as when another program holds them (however they're read)."""
    real = Path.read_text

    def busy(self, *args, **kwargs):
        if self.name in STORES:
            raise PermissionError(13, "in use", str(self))
        return real(self, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", busy)
    monkeypatch.setattr(private, "_BUSY_WAITS", ())


def _unchanged(path: Path, before: bytes):
    assert path.read_bytes() == before


def test_people_arent_written_over(tmp_path, locked):
    store = users.Users(tmp_path)
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"format": users.FORMAT, "users": [{"id": "abc123", "name": "Sam"}]}))
    before = path.read_bytes()
    with pytest.raises(OSError):
        store.invite("Alex", {}, 0.0)
    _unchanged(path, before)


def test_paired_phones_arent_written_over(tmp_path, locked):
    path = tmp_path / "devices.json"
    path.write_text(json.dumps({"devices": [{"id": "d1", "name": "Phone"}]}))
    before = path.read_bytes()
    store = webauth.Devices(tmp_path)
    with pytest.raises(OSError):
        store.remove(device_id="nothing-here")
    _unchanged(path, before)


def test_passkeys_arent_written_over(tmp_path, locked):
    path = tmp_path / "passkeys.json"
    path.write_text(json.dumps({"passkeys": [{"id": "k1", "rp_id": "localhost", "owner": "owner"}]}))
    before = path.read_bytes()
    with pytest.raises(OSError):
        passkeys.Passkeys(tmp_path).remove("nothing-here")
    _unchanged(path, before)


def test_notification_devices_and_key_arent_written_over(tmp_path, locked):
    path = tmp_path / "push.json"
    path.write_text(json.dumps({"vapid": "1f", "subscriptions": []}))
    before = path.read_bytes()
    with pytest.raises(OSError):
        push.Push(tmp_path).public_key()
    _unchanged(path, before)


def test_no_file_yet_is_still_none(tmp_path):
    assert users.Users(tmp_path).list(0.0) == []
    assert webauth.Devices(tmp_path).list() == []
    assert passkeys.Passkeys(tmp_path).list(None) == []


#: what may replace a file without private.replace's wait, and why (#640)
WITHOUT_THE_WAIT = {
    "private.replace": "it is the wait",
    "config.write_text": "has its own, longer wait",
    "http._replace": "has its own, longer wait",
    "backup.copy_out": "a whole backup, under a name of its own",
    "backup._complete": "moved into a folder that was just unpacked",
    "backup._put_back_kept": "moved back to where there's none",
    "cloud.download": "a program",
    "cloudflare.download": "a program",
    "rollback.restore": "a program",
    "selfupdate.install_binary": "a program",
    "cloud.fetch": "a big download",
    "handdownload.take": "a big download",
    "hub.receive": "a big upload",
    "transfer._put_in_place": "a new name",
    "desktop._log_file": "the log, which another Craft Conductor has open as long as it runs",
    "world.install": "a world's folder",
    "world.replace": "a world's folder",
    "world.recover": "a world's folder",
}


def test_files_kept_and_read_again_are_replaced_with_a_wait():
    """Windows refuses to replace a file that's open anywhere: an update that had worked was undone for that (#640)."""
    found = set()

    def look(node, where):
        for x in ast.iter_child_nodes(node):
            if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "replace" and (
                    ast.unparse(x.func.value) == "os" or len(x.args) == 1 and not x.keywords):  # (or Path.replace)
                found.add(where)
            look(x, f"{where.partition('.')[0]}.{x.name}" if isinstance(x, ast.FunctionDef) else where)
    for path in Path(private.__file__).parent.rglob("*.py"):
        look(ast.parse(path.read_text(encoding="utf-8")), path.stem)
    assert found == set(WITHOUT_THE_WAIT)
