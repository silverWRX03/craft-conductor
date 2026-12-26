"""Resource packs and shaders among a modpack's downloads reach friends (#715)."""

import hashlib
import json
import zipfile

import pytest

from craft_conductor import config as configmod, curseforgepack, join, launchers, packfiles
from craft_conductor.http import HashMismatch, HttpError
from craft_conductor.mods import curseforge as cf
from craft_conductor.mods.curseforge import CurseForgeProvider

from test_curseforgepack import fresh_cache, serve_pack  # noqa: F401  (fresh_cache: the fixture)
from test_manager import manager
from test_pack_friends import build, friends, move_to, server
from test_pack_files import _zip, info_for, joiner


def line(http, path: str, site: str = "https://cdn.modrinth.com/data/RESRPACK/versions/RESV0001/", server: str = "unsupported",
         client: str = "required") -> dict:
    """A line of a Modrinth pack's index for a file that isn't a mod."""
    data = path.encode() * 3
    url = site + path.rsplit("/", 1)[1].replace(" ", "%20")
    http.files[url] = data
    return {"path": path, "downloads": [url], "env": {"server": server, "client": client},
            "hashes": {"sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest()}}


def there(game) -> set[str]:
    return {p.relative_to(game).as_posix() for p in game.rglob("*.zip")}


def get(http, tmp_path, pack: dict) -> tuple[set[str], list[str]]:
    """What a friend's Craft Conductor puts in their game folder for this answer of the server, and what it says."""
    said: list[str] = []
    j = join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http, say=said.append)
    game = tmp_path / "game"
    j.sync_mods(join.validate_pack(json.loads(json.dumps(pack))), game)
    return there(game), said


@pytest.mark.parametrize("side", ["unsupported", "required"])
def test_a_modrinth_packs_ones(make_config, http, modrinth, tmp_path, side):
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    m = server(http, make_config, [
        good, line(http, "resourcepacks/Shiny Textures.zip", server=side), line(http, "shaderpacks/y.zip", server=side),
        line(http, "resourcepacks/server only.zip", server="required", client="unsupported"),
        line(http, "resourcepacks/hub.zip", "https://github.com/someone/x/releases/download/1/")])
    pack = friends(m)
    assert all(x["filename"].endswith(".jar") for x in pack["mods"])  # (an older friend's app refuses a list with others)
    got, said = get(http, tmp_path, pack)
    assert got == {"resourcepacks/Shiny Textures.zip", "shaderpacks/y.zip"}
    assert "  download hub.zip yourself and put it in resourcepacks: https://github.com/someone/x/releases/download/1/hub.zip" in said
    assert get(http, tmp_path, pack) == (got, [])  # (nothing to do the second time)

    # The pack's next version has another one: the old one goes.
    move_to(m, http, "PACKV002", [good, line(http, "shaderpacks/z.zip")])
    assert get(http, tmp_path, friends(m))[0] == {"shaderpacks/z.zip"}


def test_a_curseforge_packs_ones(make_config, http, modrinth, tmp_path):
    http.json["https://api.modrinth.com/v2/search"] = {"hits": [], "total_hits": 0}
    serve_pack(http, server_pack=False)
    files, mods = http.posts[f"{cf.API}/mods/files"], http.posts[f"{cf.API}/mods"]
    textures, url = b"shiny", "https://edge.forgecdn.net/files/333/shiny textures.zip"
    http.files[url.replace(" ", "%20")] = textures

    def with_download(body):
        out = files(body)
        for f in out["data"]:
            if f["id"] == 333:
                f.update(downloadUrl=url, hashes=[{"value": hashlib.sha1(textures).hexdigest(), "algo": 1}])
        return out
    http.posts[f"{cf.API}/mods/files"] = with_download
    packfiles._known.clear()
    info = curseforgepack.preview(http, "key", "curseforge:9001")
    assert info["listed"] == [{"path": "resourcepacks/shiny-textures.zip", "url": url, "sha1": hashlib.sha1(textures).hexdigest()}]
    cfg = make_config()
    curseforgepack.apply(cfg.root, "curseforge:9001", http, "key")
    m = manager(configmod.load(cfg.root), http, ["1.20.1"])
    m.providers["curseforge"] = CurseForgeProvider(http, "key")
    pack_files = packfiles.describe(m)
    game, said = tmp_path / "game", []
    game.mkdir()
    packfiles.sync(http, packfiles.checked(pack_files), game, {}, said.append)
    assert (game / "resourcepacks" / "shiny-textures.zip").read_bytes() == textures

    # Its author wants it downloaded from the page: that's said, with the page.
    curseforgepack._previews.clear()
    http.posts[f"{cf.API}/mods"] = lambda body: {"data": [{**x, "allowModDistribution": x["id"] != 33} for x in mods(body)["data"]]}
    assert curseforgepack.preview(http, "key", "curseforge:9001")["listed"][0]["url"] == f"{cf.WEBSITE}/shiny"


def test_friends_who_have_the_pack_already_get_them_with_the_next_update(http, tmp_path):
    """From before 0.31.5, or while they couldn't be looked up. The friend's own changes to the pack's settings stay."""
    info, state, game = info_for(http, _zip({"manifest.json": json.dumps({
        "minecraft": {"version": "1.21.1"}, "files": [], "overrides": "Over"}), "Over/config/a.txt": "one"})), {}, tmp_path / "game"
    game.mkdir()
    assert packfiles.sync(http, packfiles.checked(info), game, state, lambda s: None) == 1
    (game / "config" / "a.txt").write_text("mine")
    f = line(http, "resourcepacks/x.zip")
    info["listed"] = [{"path": f["path"], "url": f["downloads"][0], "sha1": f["hashes"]["sha1"]}]
    assert packfiles.sync(http, packfiles.checked(info), game, state, lambda s: None) == 1
    assert there(game) == {"resourcepacks/x.zip"} and (game / "config" / "a.txt").read_text() == "mine"
    del info["listed"]  # (the server can't look them up now: they stay)
    assert packfiles.sync(http, packfiles.checked(info), game, state, lambda s: None) == 0 and there(game) == {"resourcepacks/x.zip"}
    assert packfiles.sync(http, None, game, state, lambda s: None) == 0 and there(game) == set()  # (not on a pack any more)


def test_one_thats_gone_doesnt_stop_the_rest(http, tmp_path):
    f, lost = line(http, "resourcepacks/x.zip"), line(http, "shaderpacks/lost.zip")
    del http.files[lost["downloads"][0]]
    listed = [{"path": x["path"], "url": x["downloads"][0], "sha1": x["hashes"]["sha1"]} for x in (lost, f)]
    info, said, game = packfiles.checked({**info_for(http, _zip({"modrinth.index.json": "{}"}), kind="modrinth"), "listed": listed}), [], tmp_path / "game"
    game.mkdir()
    packfiles.sync(http, info, game, {}, said.append)
    assert there(game) == {"resourcepacks/x.zip"} and "  lost.zip is gone from its site: you get the rest without it" in said
    http.files[f["downloads"][0]] = b"something else"
    (game / "resourcepacks" / "x.zip").unlink()
    with pytest.raises((HashMismatch, HttpError)):
        packfiles.sync(http, info, game, {}, said.append)


@pytest.mark.parametrize("path", ["mods/x.jar", "../x.zip", "resourcepacks/../../x.zip", "resourcepacks/..", "resourcepacks/a/b.zip",
                                  "resourcepacks/a\\b.zip", "resourcepacks/NUL.zip", "/resourcepacks/x.zip", "resourcepacks", "C:/x.zip", "options.txt"])
def test_only_plain_files_in_these_two_folders(http, path):
    info = info_for(http, b"zip")
    url = "https://cdn.modrinth.com/data/A/x.zip"
    assert packfiles.checked({**info, "listed": [{"path": path, "url": url, "sha1": "a" * 40}]})["listed"] == []


def test_only_from_the_mod_sites(http):
    info = info_for(http, b"zip")
    ask = lambda url, sha1="a" * 40: packfiles.checked({**info, "listed": [{"path": "resourcepacks/x.zip", "url": url, "sha1": sha1}]})["listed"]  # noqa: E731
    assert ask("https://cdn.modrinth.com/x.zip")[0]["sha1"] == "a" * 40
    assert ask("https://example.com/x.zip")[0]["sha1"] == "" and ask("https://cdn.modrinth.com/x.zip", "")[0]["sha1"] == ""  # (named, never downloaded)
    assert ask("http://cdn.modrinth.com/x.zip") == [] and ask("file:///x.zip") == [] and ask("https://a/\n  x") == []
    assert packfiles.checked({**info, "listed": ["x", None, {"path": 1}]})["listed"] == [] and "listed" not in packfiles.checked({**info, "listed": "x"})


def test_they_are_in_a_file_for_a_launcher(http, tmp_path):
    f = line(http, "shaderpacks/y.zip")
    info = packfiles.checked({**info_for(http, _zip({"modrinth.index.json": "{}", "overrides/config/a.txt": "one"}), kind="modrinth"),
                              "listed": [{"path": f["path"], "url": f["downloads"][0], "sha1": f["hashes"]["sha1"]}]})
    with zipfile.ZipFile(tmp_path / "out.zip", "w") as z:
        launchers.pack_files_into(joiner(http, tmp_path), {"pack_files": info}, z)
    with zipfile.ZipFile(tmp_path / "out.zip") as z:
        assert z.read("overrides/shaderpacks/y.zip") == b"shaderpacks/y.zip" * 3 and "overrides/config/a.txt" in z.namelist()


def test_they_are_looked_up_once_for_a_version(make_config, http, modrinth, monkeypatch):
    m = server(http, make_config, [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), line(http, "shaderpacks/y.zip")])
    first = packfiles.describe(m)
    assert [f["path"] for f in first["listed"]] == ["shaderpacks/y.zip"]
    packfiles._known.clear()
    monkeypatch.setattr(packfiles, "_listed", lambda *a: pytest.fail("looked up again"))
    assert packfiles.describe(m) == first
