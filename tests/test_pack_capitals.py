"""A file whose name only got other capitals in a modpack's next version is one file on Windows and most Macs: it stays, by
its new name, on the server and at a friend's (#776). On a disk that tells the two apart they're two files, as ever."""

import json
import os

import pytest

from craft_conductor import config as configmod, join, modpack, packfiles, packupdate
from craft_conductor.clientpack import client_dir

from test_friends import pack
from test_friends_app import by_hand, mod
from test_manager import manager, update
from test_pack_files import CF_URL, MR_URL, _zip, cf_pack, info_for, joiner
from test_pack_update import build, daemon_of, publish

NEXT_URL = "https://edge.forgecdn.net/files/9002/big-pack-2.0.zip"


@pytest.fixture
def one(tmp_path) -> bool:
    """Whether this computer's disk takes both names for one file."""
    (tmp_path / "Asked.txt").write_text("")
    return (tmp_path / "asked.txt").exists()


def files(folder) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.read_text() for p in folder.rglob("*") if p.is_file()}


# ------------------------------------------------------------------ the server
@pytest.fixture
def server(make_config, http, modrinth):
    """A server from a pack with a mod file and a config of its own; ``to``: updates it to a version with these."""
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good],
            {"overrides/mods/Foo.jar": "old jar", "overrides/config/Foo.toml": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok

    def to(nr: int, own: dict[str, str], also=()) -> str:
        publish(http, f"PACKV00{nr}", f"Test Pack 1.{nr}", f"2026-0{nr}-01T00:00:00Z", [good, *also],
                {f"overrides/{rel}": text for rel, text in own.items()})
        return packupdate.run(daemon_of(m), f"PACKV00{nr}")
    m.to = to
    return m


def mine(m) -> dict[str, str]:
    return {k: v for k, v in files(m.mods_dir).items() if not k.startswith("GoodMod")}


@pytest.mark.parametrize("text", ["old jar", "new jar"])
def test_the_servers_mod_stays_by_its_new_name(server, one, text):
    m = server
    said = m.to(2, {"mods/foo.jar": text, "config/foo.toml": "two"})
    assert mine(m) == {"foo.jar": text}
    assert files(m.server_dir / "config") == ({"foo.toml": "two"} if one else {"Foo.toml": "one", "foo.toml": "two"})
    assert "backup" not in said and "kept" not in said  # (nothing of yours was in it)
    assert m.unmanaged_jars() == ["foo.jar"] and packupdate.ownfiles.own_files(m) == []
    # The version after it has it still, and so has the one that has the first name again.
    assert "left out" not in m.to(3, {"mods/foo.jar": text, "config/foo.toml": "three"})
    assert mine(m) == {"foo.jar": text} and (m.server_dir / "config" / "foo.toml").read_text() == "three"
    said = m.to(4, {"mods/Foo.jar": "newest", "config/Foo.toml": "four"})
    assert mine(m) == {"Foo.jar": "newest"} and (m.server_dir / "config" / "Foo.toml").read_text() == "four"
    assert not one or "kept" not in said
    m.to(5, {})
    assert mine(m) == {}  # (and it goes when the pack drops it)


def test_a_config_you_changed_stays_yours(server, one):
    m = server
    (m.server_dir / "config" / "Foo.toml").write_text("mine")
    said = m.to(2, {"mods/Foo.jar": "old jar", "config/foo.toml": "two"})
    assert files(m.server_dir / "config") == ({"foo.toml": "mine"} if one else {"Foo.toml": "mine", "foo.toml": "two"})
    assert ("kept your changes to config/foo.toml" in said) == one


@pytest.mark.parametrize("text", ["old jar", "new jar"])
@pytest.mark.parametrize("how, there", [("disable", True), ("remove", False)])
def test_one_you_switched_off_or_removed_stays_so(server, text, how, there):
    m = server
    m.set_jar("Foo.jar", how)
    said = m.to(2, {"mods/foo.jar": text})
    assert mine(m) == ({"foo.jar.disabled": text} if there else {})
    assert ("switched off as before: foo.jar" if there else "left out as before: foo.jar") in said.splitlines()
    assert packupdate.ownfiles.own_files(m) == []


@pytest.mark.parametrize("text", ["old jar", "new jar"])
def test_an_update_that_fails_puts_it_back(server, monkeypatch, http, modrinth, text):
    m, start = server, server.start_server

    def stops(lock=None):
        if lock is not None:
            raise RuntimeError("it stopped")
        return start()
    monkeypatch.setattr(m, "start_server", stops)
    more = build(http, modrinth, "MOREMODA", "MOREV001", "More Mod")
    with pytest.raises(modpack.ModpackError, match="rolled back") as e:
        m.to(2, {"mods/foo.jar": text, "config/foo.toml": "two"}, [more])
    assert mine(m) == {"Foo.jar": "old jar"} and files(m.server_dir / "config") == {"Foo.toml": "one"}
    assert "switched off" not in str(e.value) and packupdate.ownfiles.own_files(m) == []
    monkeypatch.undo()
    m.to(2, {"mods/foo.jar": text, "config/foo.toml": "two"}, [more])
    assert {k: v for k, v in mine(m).items() if "More" not in k} == {"foo.jar": text}


def test_a_listed_mod_that_becomes_the_packs_own_file(server, http, modrinth, one):
    """Its project went from the list: the file the pack has now has that mod's name, in small letters."""
    m = server
    more = build(http, modrinth, "MOREMODA", "MOREV001", "More Mod")
    m.to(2, {}, [more])
    assert mine(m) == {"MoreMod-MOREV001.jar": "More Mod MOREV001"}
    m.to(3, {"mods/moremod-morev001.jar": "the pack's"})
    assert mine(m) == {"moremod-morev001.jar": "the pack's"}


def test_a_listed_mod_that_becomes_the_packs_own_file_on_a_mac(server, http, modrinth, one, monkeypatch):
    """A Mac's disk keeps the name that's there when another file takes its place: it was the owner's own mod then."""
    if not one:
        pytest.skip("two files here")
    replace = os.replace

    def as_a_mac(src, dst):
        there = next((x for x in os.listdir(os.path.dirname(dst)) if x.lower() == os.path.basename(dst).lower()), None)
        same = there and os.path.samefile(src, os.path.join(os.path.dirname(dst), there))
        return replace(src, dst if there is None or same else os.path.join(os.path.dirname(dst), there))
    m, more = server, build(http, modrinth, "MOREMODA", "MOREV001", "More Mod")
    m.to(2, {}, [more])
    monkeypatch.setattr(os, "replace", as_a_mac)
    m.to(3, {"mods/moremod-morev001.jar": "the pack's"})
    assert mine(m) == {"moremod-morev001.jar": "the pack's"} and packupdate.ownfiles.own_files(m) == []


@pytest.mark.parametrize("own", ["the same file", "another one"])
def test_a_mod_that_moves_between_the_packs_own_files_and_its_list(server, http, modrinth, own):
    """By the same name, on the server: it's there after each update (#783)."""
    m, more = server, build(http, modrinth, "MOREMODA", "MOREV001", "More Mod")
    name, listed = "MoreMod-MOREV001.jar", "More Mod MOREV001"
    own = listed if own == "the same file" else own
    for nr, (files_, also, there) in enumerate([({f"mods/{name}": own}, [], own), ({}, [more], listed), ({f"mods/{name}": own}, [], own)], 2):
        m.to(nr, files_, also)
        assert mine(m) == {name: there} and packupdate.ownfiles.own_files(m) == []
    m.to(5, {})
    assert mine(m) == {}


def test_a_pack_that_has_both_names(server, one):
    m = server
    said = m.to(2, {"config/Foo.toml": "two", "config/foo.toml": "two too"})
    said += m.to(3, {"config/Foo.toml": "three", "config/foo.toml": "three too"})
    assert files(m.server_dir / "config") == ({"Foo.toml": "three too"} if one else {"Foo.toml": "three", "foo.toml": "three too"})
    assert "yours" not in said and "your changes" not in said


def test_both_names_noted_before_this_was_mended(server, one):
    """An update by an older version noted a config by both names: only one says what's there."""
    m = server
    state = packupdate.load_state(m.config.root)
    if not one:
        pytest.skip("two files here")
    (m.server_dir / "config" / "Foo.toml").write_text("two")
    state["files"]["config/foo.toml"] = packupdate.hashlib.sha1(b"two").hexdigest()
    packupdate._save_state(m.config.root, state)
    said = m.to(3, {"mods/Foo.jar": "old jar", "config/Foo.toml": "three"})
    assert (m.server_dir / "config" / "Foo.toml").read_text() == "three" and "your changes" not in said


@pytest.mark.parametrize("text", ["old jar", "new jar"])
def test_your_copy_of_it_for_players(server, one, text):
    m, theirs = server, client_dir(server.config)
    theirs.mkdir(parents=True, exist_ok=True)
    (theirs / "Foo.jar").write_text("old jar")
    m.to(2, {"mods/foo.jar": text})
    assert (theirs / "Foo.jar").exists() == (one and text == "old jar")  # (the pack has that very file still)


# ------------------------------------------------------------------ a friend's game
@pytest.mark.parametrize("version", ["1.0", "2.0"], ids=["same content", "new content"])
def test_a_friends_files_stay_by_their_new_names(tmp_path, http, one, version):
    game, j = tmp_path / "game", joiner(http, tmp_path)

    def get(name: str, version: str, url: str, own: str):
        listed = [{**mod(http, "AAA", version), "filename": f"{name}.jar"},
                  {**mod(http, "BBB", version), "filename": f"{name}.zip", "folder": "resourcepacks", "extra": True}]
        return j.sync_mods(join.validate_pack(pack(pack_files=info_for(http, cf_pack(version, {f"Over/config/{name}.toml": own}), url)))
                           | {"mods": listed}, game)
    get("Foo", "1.0", CF_URL, "old")
    get("foo", version, NEXT_URL, "new")
    assert {p: x for p, x in files(game).items() if "oo." in p} == {
        "mods/foo.jar": f"AAA {version}", "resourcepacks/foo.zip": f"BBB {version}", "config/foo.toml": "new"}
    assert 'resourcePacks:["vanilla","file/foo.zip"]' in (game / "options.txt").read_text()
    assert get("foo", version, NEXT_URL, "new") == (0, 0)  # (nothing to do the second time)
    get("other", version, CF_URL, "x")
    assert not [p for p in files(game) if "oo." in p]


def test_both_names_noted_by_an_update_that_was_cut_off(tmp_path, http):
    game, j = tmp_path / "game", joiner(http, tmp_path)
    listed = [{**mod(http, "AAA", "2.0"), "filename": "foo.jar"}]
    (game / "mods").mkdir(parents=True)
    (game / "mods" / "Foo.jar").write_text("AAA 1.0")
    (game / join.MANIFEST).write_text(json.dumps({"mods": ["Foo.jar", "foo.jar"]}))
    j.sync_mods(pack(mods=listed), game)
    assert files(game / "mods") == {"foo.jar": "AAA 2.0"}


def test_one_downloaded_by_hand_isnt_to_be_deleted(tmp_path, http, one):
    game, j = tmp_path / "game", joiner(http, tmp_path)
    j.sync_mods(pack(manual=[by_hand("1.0a")]), game)
    (game / "mods" / "HandMod-1.0a.jar").write_text("the friend's")
    j.sync_mods(pack(manual=[by_hand("1.0A")]), game)
    assert j.old_files == ([] if one else ["HandMod-1.0a.jar"]) and (game / "mods" / "HandMod-1.0a.jar").exists()


def test_a_packs_resource_pack_isnt_taken_for_the_friends_own(tmp_path, http, one):
    game, j, said = tmp_path / "game", joiner(http, tmp_path), []
    j.say = said.append

    def listed(name):
        url = f"https://cdn.modrinth.com/data/R/versions/1/{name}"
        http.files[url] = b"textures"
        return [{"path": f"resourcepacks/{name}", "url": url, "sha1": packupdate.hashlib.sha1(b"textures").hexdigest()}]
    for name, url in (("Shiny.zip", CF_URL), ("shiny.zip", NEXT_URL)):
        info = {**info_for(http, cf_pack(name), url), "listed": listed(name)}
        j.sync_mods(join.validate_pack(pack(pack_files=info)), game)
    assert os.listdir(game / "resourcepacks") == ["shiny.zip"] and not any("already" in x for x in said)


def test_a_launchers_file_has_the_servers_own_list(tmp_path, http):
    """Of Servers.dat and servers.dat only one can be unpacked: the one with the server's address."""
    import io
    import zipfile
    info = packfiles.checked(info_for(http, _zip({"modrinth.index.json": "{}", "overrides/Servers.dat": "theirs"}), MR_URL, "modrinth"))
    with zipfile.ZipFile(io.BytesIO(), "w") as z:
        assert packfiles.add_to_zip(http, info, z, lambda s: None) == 0 and z.namelist() == []
