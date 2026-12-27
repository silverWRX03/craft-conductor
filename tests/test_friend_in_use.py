"""A friend presses Update while the server's game is open (#770)."""

import json
import os

import pytest

from craft_conductor import join, packfiles, removal

from test_friends import pack
from test_friends_app import mod
from test_pack_files import CF_URL, cf_pack, info_for, joiner

WORDS = "its files are in use: close Minecraft (and your launcher, if that doesn't help), then update again"
windows = pytest.mark.skipif(os.name != "nt", reason="an open file stops nothing there")


def everything(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture(params=["prism", "minecraft"])
def place(request, tmp_path, http):
    """update(pack): what came of it; the launcher's folder with all that's in it; the game's folder in it."""
    class Place:
        key = request.param
        folder = tmp_path / ("prism" if key == "prism" else "mc")
        game = folder / ("instances/craft-conductor-srv/.minecraft" if key == "prism" else "craft-conductor/srv")

        def update(self, **data):
            j = joiner(http, tmp_path)
            return j.run_targets(join.validate_pack(pack(name="Srv", loader="vanilla", loader_version=None, **data)), [self.key],
                                 open_after=False, prism_dir=tmp_path / "prism")[0]
    (tmp_path / "mc").mkdir()
    (tmp_path / "mc" / "launcher_profiles.json").write_text('{"profiles": {}}')
    (tmp_path / "prism" / "instances").mkdir(parents=True)
    return Place()


def same_name(http, version):
    return {**mod(http, "CCC", version), "filename": "ccc.jar"}


@windows
@pytest.mark.parametrize("held", ["mods/AAA-1.0.jar", "mods/ccc.jar", "mods/own.jar", "resourcepacks/Over.zip"])
def test_an_update_while_the_game_is_open_changes_nothing(place, http, held):
    old = {"Over/mods/own.jar": "1", "Over/resourcepacks/Over.zip": "1", "Over/config/more.toml": "1"}
    assert place.update(mods=[mod(http, "AAA", "1.0"), mod(http, "BBB", "1.0"), same_name(http, "1.0")],
                        pack_files=info_for(http, cf_pack("1", old)))["ok"]
    before = everything(place.folder)
    new = {"mods": [mod(http, "AAA", "2.0"), mod(http, "BBB", "1.0"), mod(http, "DDD", "1.0"), same_name(http, "2.0")], "minecraft": "1.21.2",
           "pack_files": info_for(http, cf_pack("2", {"Over/config/more.toml": "2"}), CF_URL.replace("9001", "9002"))}
    with open(place.game / held, "rb"):
        r = place.update(**new)
        assert (r["ok"], r["message"]) == (False, WORDS)
        assert everything(place.folder) == before
    assert place.update(**new)["ok"]
    assert sorted(p.name for p in (place.game / "mods").iterdir()) == ["AAA-2.0.jar", "BBB-1.0.jar", "DDD-1.0.jar", "ccc.jar"]
    assert (place.game / "mods" / "ccc.jar").read_text() == "CCC 2.0" and not (place.game / "resourcepacks" / "Over.zip").exists()


@windows
def test_a_file_that_stays_may_be_open(place, http):
    assert place.update(mods=[mod(http, "AAA", "1.0")], pack_files=info_for(http, cf_pack("1", {"Over/mods/own.jar": "1"})))["ok"]
    with open(place.game / "mods" / "AAA-1.0.jar", "rb"), open(place.game / "mods" / "own.jar", "rb"):
        assert place.update(mods=[mod(http, "AAA", "1.0"), mod(http, "BBB", "1.0")],
                            pack_files=info_for(http, cf_pack("1", {"Over/mods/own.jar": "1"})))["ok"]
    assert sorted(p.name for p in (place.game / "mods").iterdir()) == ["AAA-1.0.jar", "BBB-1.0.jar", "own.jar"]


@pytest.mark.parametrize("error", [PermissionError(13, "Access is denied", r"C:\\a\\path"), OSError(28, "No space left on device")])
@pytest.mark.parametrize("at", ["a mod", "the pack"])
def test_an_update_that_fails_halfway_is_put_back(place, http, monkeypatch, at, error):
    """The game was started meanwhile, say (or the disk is full)."""
    monkeypatch.setattr(removal, "held", lambda paths, wait=0.0: None)
    assert place.update(mods=[mod(http, "AAA", "1.0"), same_name(http, "1.0")], pack_files=info_for(http, cf_pack("1")))["ok"]
    before = everything(place.folder)
    new = {"mods": [mod(http, "AAA", "2.0"), same_name(http, "2.0"), mod(http, "DDD", "1.0")], "minecraft": "1.21.2",
           "pack_files": info_for(http, cf_pack("2", {"Over/config/more.toml": "2"}), CF_URL.replace("9001", "9002"))}
    with monkeypatch.context() as m:
        if at == "a mod":
            get = http.download

            def download(url, dest, **more):
                if dest.name.startswith("DDD"):
                    raise error
                return get(url, dest, **more)
            m.setattr(http, "download", download)
        else:
            from craft_conductor import packupdate
            copy = packupdate.copy_member

            def copy_member(z, member, base, parts):
                if parts[-1] == "more.toml":
                    raise error
                return copy(z, member, base, parts)
            m.setattr(packupdate, "copy_member", copy_member)
        r = place.update(**new)
    assert not r["ok"] and (r["message"] == WORDS) == (os.name == "nt" and isinstance(error, PermissionError))
    assert everything(place.folder) == before
    assert place.update(**new)["ok"]
    assert sorted(p.name for p in (place.game / "mods").iterdir()) == ["AAA-2.0.jar", "DDD-1.0.jar", "ccc.jar"]


def test_a_download_that_fails_keeps_what_came(place, http):
    """The next try goes on from there."""
    gone = mod(http, "DDD", "1.0")
    data = http.files.pop(gone["url"])
    assert not place.update(mods=[mod(http, "AAA", "1.0"), gone])["ok"]
    assert [p.name for p in (place.game / "mods").iterdir()] == ["AAA-1.0.jar"]
    assert json.loads((place.game / join.MANIFEST).read_text())["mods"] == ["AAA-1.0.jar"]
    http.files[gone["url"]] = data
    assert place.update(mods=[mod(http, "AAA", "1.0"), gone])["ok"]


@windows
def test_a_file_is_put_back_when_the_new_one_is_looked_at_for_a_moment(tmp_path, monkeypatch):
    """An antivirus opens a new file at once: the old one was given up then, and deleted (#770)."""
    mod, replace, tries = tmp_path / "mods" / "a.jar", os.replace, []
    mod.parent.mkdir()
    mod.write_text("old")
    undo = packfiles.Undo(tmp_path)
    undo.keep(mod, True)
    mod.write_text("new")

    def busy(src, dest):
        tries.append(dest)
        if len(tries) < 3:
            raise PermissionError(13, "Access is denied")
        replace(src, dest)
    monkeypatch.setattr(os, "replace", busy)
    undo.back()
    undo.done()
    assert mod.read_text() == "old" and len(tries) == 3
