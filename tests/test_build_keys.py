"""packaging/write_build_keys.py: the keys a release build carries (CurseForge's, and Craft Conductor's own Google
client for Drive backups, #473), from the repository's secrets; nothing without them."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import cloud

SCRIPT = Path(__file__).resolve().parents[1] / "packaging" / "write_build_keys.py"
spec = importlib.util.spec_from_file_location("write_build_keys", SCRIPT)
write_build_keys = importlib.util.module_from_spec(spec)
spec.loader.exec_module(write_build_keys)

GOOGLE = {"GOOGLE_CLIENT_ID": "123456789012-craftconductor0.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "test-not-a-secret"}
CURSEFORGE = {"CURSEFORGE_API_KEY": "test-not-a-key-$2a$10$abcdefgh"}


def written(tmp_path, env):
    target = tmp_path / "_buildkeys.py"
    write_build_keys.main(env, target)
    if not target.exists():
        return None
    values = {}
    exec(target.read_text(), values)  # (the file the build puts in the package)
    return {k: v for k, v in values.items() if k.isupper()}


def test_nothing_is_written_without_the_secrets(tmp_path):
    assert written(tmp_path, {}) is None
    assert written(tmp_path, {"GOOGLE_CLIENT_ID": " ", "GOOGLE_CLIENT_SECRET": "", "CURSEFORGE_API_KEY": ""}) is None


def test_the_keys_whose_secrets_are_set(tmp_path):
    assert written(tmp_path, {**CURSEFORGE, **GOOGLE}) == {**CURSEFORGE, **GOOGLE}
    (tmp_path / "x").mkdir()
    assert written(tmp_path / "x", GOOGLE) == GOOGLE


def test_the_written_client_is_the_one_drive_signs_in_with(tmp_path, monkeypatch):
    keys = written(tmp_path, GOOGLE)
    monkeypatch.setitem(sys.modules, "craft_conductor._buildkeys", SimpleNamespace(**keys))
    assert cloud.builtin_google_client() == (GOOGLE["GOOGLE_CLIENT_ID"], GOOGLE["GOOGLE_CLIENT_SECRET"])


@pytest.mark.parametrize("env, words", [
    ({"GOOGLE_CLIENT_ID": "nope", "GOOGLE_CLIENT_SECRET": "test-not-a-secret"}, "isn't a Google client ID"),
    ({"GOOGLE_CLIENT_ID": GOOGLE["GOOGLE_CLIENT_ID"]}, "isn't a Google client secret"),
    ({"GOOGLE_CLIENT_SECRET": "test-not-a-secret"}, "isn't a Google client ID"),
    ({"CURSEFORGE_API_KEY": "short"}, "doesn't look like a CurseForge API key"),
])
def test_a_malformed_secret_stops_the_build(tmp_path, env, words):
    with pytest.raises(SystemExit, match=words):
        write_build_keys.main(env, tmp_path / "_buildkeys.py")
    assert not (tmp_path / "_buildkeys.py").exists()


def test_the_same_shapes_as_cloud_accepts():
    assert write_build_keys.GOOGLE_ID.pattern == cloud.GOOGLE_CLIENT_ID.pattern
    assert write_build_keys.GOOGLE_SECRET.pattern == cloud.GOOGLE_CLIENT_SECRET.pattern
