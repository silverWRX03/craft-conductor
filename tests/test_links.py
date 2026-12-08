"""A link inside a folder Craft Conductor copies or deletes (safearchive.is_link) is never followed."""
import os
import sys

import pytest

from craft_conductor import safearchive


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows' own")
def test_a_junction_is_a_link_on_every_python(tmp_path, monkeypatch):
    """On Python 3.11 (no os.path.isjunction) a junction wasn't taken for a link: a backup or an
    uninstall could go into the folder it points to."""
    import _winapi
    target = tmp_path / "elsewhere"
    target.mkdir()
    junction = tmp_path / "server" / "world-link"
    junction.parent.mkdir()
    _winapi.CreateJunction(str(target), str(junction))
    monkeypatch.delattr(os.path, "isjunction", raising=False)  # (as on Python 3.11)
    monkeypatch.setattr(safearchive, "_isjunction", lambda path: False, raising=False)
    assert safearchive.is_link(junction)
    assert not safearchive.is_link(target) and not safearchive.is_link(tmp_path / "missing")


def test_a_symlink_is_a_link(tmp_path):
    (tmp_path / "file").write_text("x")
    try:
        (tmp_path / "link").symlink_to(tmp_path / "file")
    except OSError:
        pytest.skip("this account can't make symbolic links")
    assert safearchive.is_link(tmp_path / "link") and not safearchive.is_link(tmp_path / "file")
