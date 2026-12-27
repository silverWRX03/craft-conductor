"""A modpack's own files (configs, scripts) for friends: All the Mods 11's friends got its mods but not
its KubeGroovy scripts, and the server refused them ("registries with unknown keys", #288)."""

import hashlib
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, curseforgepack, join, launchers, packfiles
from craft_conductor.mods import curseforge as cf
from craft_conductor.mods.modrinth import API as MODRINTH

from test_friends import pack
from test_friends_app import mod

CF_URL = "https://edge.forgecdn.net/files/9001/big-pack-1.0.zip"
MR_URL = "https://cdn.modrinth.com/data/PACK/versions/V1/big-pack-1.0.mrpack"


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def cf_pack(version="1", extra=None) -> bytes:
    files = {"manifest.json": json.dumps({"manifestType": "minecraftModpack", "manifestVersion": 1, "overrides": "Over",
                                          "minecraft": {"version": "1.21.1", "modLoaders": [{"id": "neoforge-21.1.1"}]},
                                          "files": []}),
             "Over/kubegroovy/startup_scripts/items.groovy": f"items v{version}",
             "Over/config/pack.toml": f"v = {version}",
             "Over/options.txt": "guiScale:2",
             "Over/servers.dat": "the pack's own list",
             "Over/../escape.txt": "no",
             "outside.txt": "not an override"}
    files.update(extra or {})
    return _zip(files)


def info_for(http, data: bytes, url: str = CF_URL, kind: str = "curseforge") -> dict:
    http.files[url] = data
    return {"kind": kind, "name": "Big Pack 1.0", "url": url, "sha1": hashlib.sha1(data).hexdigest(), "size": len(data)}


def joiner(http, tmp_path):
    return join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http,
                       say=lambda s: None)


def test_the_server_names_its_modpack_file(http, tmp_path):
    """CurseForge: the pack's file by CurseForge's API (its download and checksum); Modrinth: the version's
    primary file. Nothing is named for an author who keeps the pack to CurseForge's own app."""
    data = cf_pack()
    http.posts[f"{cf.API}/mods/files"] = lambda body: {"data": [{"id": 9001, "downloadUrl": CF_URL, "fileLength": len(data),
                                                                  "hashes": [{"value": hashlib.sha1(data).hexdigest(), "algo": 1}]}]}
    packfiles._known.clear()
    curseforgepack._previews.clear()  # (another test's pack with the same ids, and what it lists)
    m = SimpleNamespace(config=SimpleNamespace(modpack=configmod.Modpack("curseforge", "500", "9001", "Big Pack 1.0"), state_dir=tmp_path),
                        loader=SimpleNamespace(mods_folder="mods"), http=http,
                        providers={"curseforge": SimpleNamespace(api_key="test-key-not-real")})
    assert packfiles.describe(m) == {"kind": "curseforge", "name": "Big Pack 1.0", "url": CF_URL,
                                     "sha1": hashlib.sha1(data).hexdigest(), "size": len(data)}
    http.json[f"{MODRINTH}/version/V1"] = {"files": [{"primary": True, "url": MR_URL, "size": 5, "hashes": {"sha1": "b" * 40}}]}
    m.config.modpack = configmod.Modpack("modrinth", "PACK", "V1", "Big Pack 1.0")
    assert packfiles.describe(m)["url"] == MR_URL
    m.config.modpack = configmod.Modpack("curseforge", "500", "9002", "Blocked")  # (no downloadUrl)
    http.posts[f"{cf.API}/mods/files"] = lambda body: {"data": [{"id": 9002, "downloadUrl": None, "hashes": []}]}
    assert packfiles.describe(m) is None
    m.config.modpack = None
    assert packfiles.describe(m) is None


def test_a_friend_gets_the_packs_configs_and_scripts(tmp_path, http):
    game = tmp_path / "game"
    j = joiner(http, tmp_path)
    info = info_for(http, cf_pack("1"))
    j.sync_mods(join.validate_pack(pack(pack_files=info)), game)
    assert (game / "kubegroovy" / "startup_scripts" / "items.groovy").read_text() == "items v1"
    assert (game / "config" / "pack.toml").read_text() == "v = 1"
    assert (game / "options.txt").read_text() == "guiScale:2"  # (none yet: the pack's)
    assert not (tmp_path / "escape.txt").exists() and not (game / "outside.txt").exists()
    # Up to date: not downloaded again
    (game / "options.txt").write_text("guiScale:4")  # (the friend's own from now on)
    downloads = len(http.downloads)
    j.sync_mods(join.validate_pack(pack(pack_files=info)), game)
    assert len(http.downloads) == downloads
    # The pack's next version: its files replace these, one it dropped is removed, the friend's settings stay
    data2 = _zip({"manifest.json": json.dumps({"overrides": "Over", "minecraft": {"version": "1.21.1"}, "files": []}),
                  "Over/config/pack.toml": "v = 2", "Over/options.txt": "guiScale:2"})
    newer = info_for(http, data2, "https://edge.forgecdn.net/files/9003/big-pack-2.0.zip")
    j.sync_mods(join.validate_pack(pack(pack_files=newer)), game)
    assert (game / "config" / "pack.toml").read_text() == "v = 2"
    assert not (game / "kubegroovy" / "startup_scripts" / "items.groovy").exists()
    assert (game / "options.txt").read_text() == "guiScale:4"
    # The server isn't on a pack any more: the pack's files go
    j.sync_mods(join.validate_pack(pack()), game)
    assert not (game / "config" / "pack.toml").exists() and (game / "options.txt").read_text() == "guiScale:4"
    assert "pack_files" not in json.loads((game / join.MANIFEST).read_text())


@pytest.mark.parametrize("name", ["core.jar", "Core.jar"], ids=["same name", "other capitals"])
@pytest.mark.parametrize("version", ["1.0", "2.0"], ids=["same file", "a newer one"])
@pytest.mark.parametrize("then", ["next version", "no pack"])
def test_a_packs_own_mod_that_is_a_listed_one_now_stays(tmp_path, http, name, version, then):
    """It was downloaded, and then taken away as the pack's old file (#783)."""
    game, j = tmp_path / "game", joiner(http, tmp_path)
    j.sync_mods(join.validate_pack(pack(pack_files=info_for(http, cf_pack("1", {"Over/mods/core.jar": "AAA 1.0"})))), game)
    assert (game / "mods" / "core.jar").read_text() == "AAA 1.0"
    listed = [{**mod(http, "AAA", version), "filename": name}]
    newer = info_for(http, cf_pack("2"), CF_URL.replace("9001", "9002")) if then == "next version" else None
    for _ in range(2):
        j.sync_mods(join.validate_pack(pack(mods=listed, pack_files=newer)), game)
        assert [(p.name.lower(), p.read_text()) for p in (game / "mods").iterdir()] == [("core.jar", f"AAA {version}")]
    j.sync_mods(join.validate_pack(pack(pack_files=newer)), game)  # (and it goes when the server drops it)
    assert not list((game / "mods").iterdir())


@pytest.mark.parametrize("own", ["AAA 1.0", "changed"])
def test_a_listed_mod_that_is_a_file_of_the_packs_own_now_stays(tmp_path, http, own):
    game, j = tmp_path / "game", joiner(http, tmp_path)
    j.sync_mods(join.validate_pack(pack(mods=[{**mod(http, "AAA", "1.0"), "filename": "core.jar"}], pack_files=info_for(http, cf_pack("1")))), game)
    newer = info_for(http, cf_pack("2", {"Over/mods/core.jar": own}), CF_URL.replace("9001", "9002"))
    for _ in range(2):
        j.sync_mods(join.validate_pack(pack(pack_files=newer)), game)
        assert {p.name: p.read_text() for p in (game / "mods").iterdir()} == {"core.jar": own}
    j.sync_mods(join.validate_pack(pack(pack_files=info_for(http, cf_pack("3"), CF_URL.replace("9001", "9003")))), game)
    assert not list((game / "mods").iterdir())


def test_a_modrinth_packs_players_files_win(tmp_path, http):
    game = tmp_path / "game"
    data = _zip({"modrinth.index.json": "{}", "overrides/config/a.toml": "server and players",
                 "client-overrides/config/a.toml": "players", "server-overrides/config/s.toml": "server only"})
    j = joiner(http, tmp_path)
    j.sync_mods(join.validate_pack(pack(pack_files=info_for(http, data, MR_URL, "modrinth"))), game)
    assert (game / "config" / "a.toml").read_text() == "players" and not (game / "config" / "s.toml").exists()


def test_a_damaged_or_odd_pack_file_is_refused(tmp_path, http):
    j = joiner(http, tmp_path)
    info = info_for(http, cf_pack())
    for bad in ({**info, "url": "https://example.com/pack.zip"}, {**info, "url": CF_URL.replace("https", "http")},
                {**info, "sha1": "x"}, {**info, "kind": "ftb"}, "a pack"):
        with pytest.raises(join.JoinError):
            join.validate_pack(pack(pack_files=bad))
    http.files[CF_URL] = b"something else"  # (not the file CurseForge's checksum is for)
    with pytest.raises(join.JoinError, match="checksum"):
        j.sync_mods(join.validate_pack(pack(pack_files=info)), tmp_path / "game")
    assert not (tmp_path / "game" / "config").exists()


def test_a_modrinth_packs_players_files_win_in_a_launchers_file(tmp_path, http):
    """The Modrinth App and CurseForge got the server's one of a file that the pack has for both (#784)."""
    data = _zip({"modrinth.index.json": "{}", "overrides/config/a.toml": "server and players", "overrides/config/b.toml": "b",
                 "client-overrides/config/a.toml": "players", "overrides/mods/core.jar": "the pack's",
                 "client-overrides/mods/core.jar": "the pack's too", "client-overrides/servers.dat": "the pack's own list"})
    listed = [{**mod(http, "AAA", "1.0"), "filename": "core.jar", "url": "https://edge.forgecdn.net/files/1/2/core.jar"}]
    http.files[listed[0]["url"]] = b"AAA 1.0"
    p = join.validate_pack(pack(mods=listed, pack_files=info_for(http, data, MR_URL, "modrinth")))
    for build in (launchers.build_mrpack, launchers.build_curseforge):
        with zipfile.ZipFile(build(joiner(http, tmp_path), p, tmp_path)) as z:
            assert len(set(z.namelist())) == len(z.namelist())
            assert (z.read("overrides/config/a.toml"), z.read("overrides/config/b.toml")) == (b"players", b"b")
            assert z.read("overrides/mods/core.jar") == b"AAA 1.0" and z.read("overrides/servers.dat") != b"the pack's own list"


def test_launcher_imports_carry_the_packs_files(tmp_path, http):
    """Modrinth App and CurseForge app: in the modpack zip made for them (servers.dat stays the server's)."""
    j = joiner(http, tmp_path)
    p = join.validate_pack(pack(pack_files=info_for(http, cf_pack())))
    for build in (launchers.build_mrpack, launchers.build_curseforge):
        with zipfile.ZipFile(build(j, p, tmp_path)) as z:
            names = z.namelist()
            assert "overrides/kubegroovy/startup_scripts/items.groovy" in names and "overrides/config/pack.toml" in names
            assert names.count("overrides/servers.dat") == 1 and z.read("overrides/servers.dat") != b"the pack's own list"


def test_the_packs_settings_are_in_a_launchers_file_once(tmp_path, http):
    """With a resource pack or shader of the friend's, options.txt was in there twice: the pack's, and one with only
    the friend's own in it (#773). It's one now, the same as Prism's."""
    data = cf_pack(extra={"Over/options.txt": 'guiScale:2\nlang:nl_nl\nresourcePacks:["vanilla","file/Theirs.zip"]\n',
                          "Over/config/iris.properties": "shaderPack=\nmaxShadowRenderDistance=16\n"})
    extras = []
    for kind, name in (("resourcepacks", "Faithful.zip"), ("shaderpacks", "BSL.zip")):
        url = f"https://cdn.modrinth.com/data/X/versions/1/{name}"
        http.files[url] = name.encode()
        extras.append({"name": name, "filename": name, "folder": kind, "url": url, "sha1": hashlib.sha1(name.encode()).hexdigest(), "side": "client", "extra": True})
    j = joiner(http, tmp_path)
    j.sync_mods({**join.validate_pack(pack(pack_files=info_for(http, data))), "mods": extras}, tmp_path / "game")
    names = ("options.txt", "config/iris.properties")
    prism = [(tmp_path / "game" / n).read_text() for n in names]
    assert "lang:nl_nl" in prism[0] and '["vanilla","file/Theirs.zip","file/Faithful.zip"]' in prism[0]
    assert "maxShadowRenderDistance=16" in prism[1] and "shaderPack=BSL.zip" in prism[1]
    for build in (launchers.build_mrpack, launchers.build_curseforge):
        for mods in (extras, []):  # (without any, they're the pack's own)
            p = {**join.validate_pack(pack(pack_files=info_for(http, data))), "mods": mods}
            with zipfile.ZipFile(build(j, p, tmp_path)) as z:
                assert [z.namelist().count("overrides/" + n) for n in names] == [1, 1]
                got = [z.read("overrides/" + n).decode().replace("\r\n", "\n") for n in names]
                assert got == prism if mods else "Faithful" not in got[0] and "shaderPack=\n" in got[1]
                assert "overrides/config/pack.toml" in z.namelist()
    # A Modrinth pack can have such a file twice itself: for everyone, and for players.
    both = info_for(http, _zip({"overrides/options.txt": "guiScale:2\nlang:de_de\n", "client-overrides/options.txt": "guiScale:3\nlang:nl_nl\n",
                                "modrinth.index.json": "{}"}), MR_URL, "modrinth")
    with zipfile.ZipFile(launchers.build_mrpack(j, {**join.validate_pack(pack(pack_files=both)), "mods": extras}, tmp_path)) as z:
        assert z.namelist().count("overrides/options.txt") == 1
        options = z.read("overrides/options.txt").decode().split()
        assert options[:2] in (["guiScale:2", "lang:de_de"], ["guiScale:3", "lang:nl_nl"]) and options[2:] == ['resourcePacks:["vanilla","file/Faithful.zip"]']
