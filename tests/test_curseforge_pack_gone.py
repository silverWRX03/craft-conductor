"""A CurseForge modpack with a mod that's gone from CurseForge: the pack goes on without it, and it's said (#727)."""

import json

import pytest

from craft_conductor import config as configmod, curseforgepack, handdownload, packupdate
from craft_conductor.modpack import ModpackError
from craft_conductor.mods import curseforge as cf
from craft_conductor.mods.curseforge import CurseForgeProvider

from cfstand import CurseForge
from test_curseforgepack import _sha1, _zip, fresh_cache  # noqa: F401  (fresh_cache: the fixture)
from test_manager import manager, update
from test_pack_update import daemon_of


def publish(site: CurseForge, fid: int, entries: list[tuple[int, int]], server_pack: list[str] | None = None) -> str:
    """A file of the pack (project 500), listing (project, file) of its mods."""
    http = site.http
    data = _zip({"manifest.json": json.dumps({
        "manifestType": "minecraftModpack", "manifestVersion": 1, "name": "Big Pack", "overrides": "overrides",
        "minecraft": {"version": "1.21.1", "modLoaders": [{"id": "fabric-0.16.0", "primary": True}]},
        "files": [{"projectID": p, "fileID": f, "required": True} for p, f in entries]}), "overrides/config/a.txt": str(fid)})
    url = f"https://edge.forgecdn.net/files/{fid}/1/big-pack-{fid}.zip"
    http.files[url] = data
    packs = http.__dict__.setdefault("cf_packs", {})
    packs[fid] = {"id": fid, "modId": 500, "displayName": f"{fid}", "fileName": f"big-pack-{fid}.zip", "downloadUrl": url,
                  "hashes": _sha1(data), "serverPackFileId": fid + 1 if server_pack is not None else None, "releaseType": 1,
                  "gameVersions": ["1.21.1"], "fileDate": f"2026-01-{fid - 9000:02d}T00:00:00Z"}
    if server_pack is not None:
        jars = _zip({f"mods/{x}": b"jar" for x in server_pack})
        http.files[url + ".server.zip"] = jars
        http.json[f"{cf.API}/mods/500/files/{fid + 1}"] = {"data": {
            "id": fid + 1, "modId": 500, "fileName": "server.zip", "downloadUrl": url + ".server.zip", "hashes": _sha1(jars)}}
    by_file = lambda i: packs.get(i) or next((f for f in site.files.values() if f["id"] == i), None)  # noqa: E731
    http.posts[f"{cf.API}/mods/files"] = lambda body: {"data": [f for i in body["fileIds"] if (f := by_file(i))]}
    http.posts[f"{cf.API}/mods"] = lambda body: {"data": [site.mods[i] for i in body["modIds"] if i in site.mods]}
    http.json[f"{cf.API}/mods/500"] = {"data": {"id": 500, "name": "Big Pack", "slug": "big-pack", "classId": 4471}}
    return f"curseforge:{fid}"


def leaves(site: CurseForge, pid: int) -> None:
    f = site.files.pop(pid)
    del site.mods[pid]
    for path in (f"{pid}", f"{pid}/files", f"{pid}/files/{f['id']}"):
        del site.http.json[f"{cf.API}/mods/{path}"]


def loses_its_name(site: CurseForge, pid: int, file: bool = False) -> None:
    """What the real CurseForge does with a mod that's taken off: it still answers, without a name, and its file has no
    address (with ``file``: it still has one)."""
    site.mods[pid].update(name=f"project-{pid}", slug=f"project-{pid}")
    if not file:
        site.files[pid]["downloadUrl"] = None


@pytest.fixture
def site(http, modrinth):
    http.json["https://api.modrinth.com/v2/search"] = {"hits": [], "total_hits": 0}
    site = CurseForge(http)
    site.add(11, "core", "Core Mod", ["1.21.1"], ["Fabric"], deps=[99])
    site.add(22, "extra", "Extra Mod", ["1.21.1"], ["Fabric"])
    site.add(99, "short", "Short Lived", ["1.21.1"], ["Fabric"])
    return site


def made(make_config, http, version: str):
    """A server made from the pack, with CurseForge switched on."""
    cfg = make_config()
    out = curseforgepack.apply(cfg.root, version, http, "key")
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    load = m.reload_config

    def reload_config(*a, **kw):
        r = load(*a, **kw)
        m.providers["curseforge"] = CurseForgeProvider(http, "key")
        m.providers["curseforge"].pins = m.config.pins
        return r
    m.reload_config = reload_config
    reload_config()
    return m, out


def jars(m) -> set[str]:
    return {p.name for p in m.mods_dir.glob("*.jar*")}


@pytest.mark.parametrize("server_pack", [None, ["core-1.0.jar"]], ids=["no server pack", "a server pack"])
def test_the_pack_goes_on_without_it(make_config, http, site, caplog, server_pack):
    leaves(site, 99)
    version = publish(site, 9001, [(11, 110), (99, 990)], server_pack)
    info = curseforgepack.preview(http, "key", version)
    assert [(x["name"], bool(x.get("gone"))) for x in info["mods"]] == [("Core Mod", False), ("CurseForge 99", True)]
    assert info["count"] == 1
    assert handdownload.needed(http, "key", "fabric", "1.21.1", [], version) == []
    m, out = made(make_config, http, version)
    assert out["unavailable"] == ["CurseForge 99"] and out["friends"] == [] and m.config.client.mods == []
    assert "CurseForge 99 isn't on CurseForge any more: the server is set up without it" in caplog.text
    assert [x.id for x in m.config.mods] == ["11"]
    assert update(m).ok and jars(m) == {"core-1.0.jar"}


@pytest.mark.parametrize("server_pack", [None, ["core-1.0.jar"]], ids=["no server pack", "a server pack"])
def test_the_real_curseforge_still_answers_for_a_gone_mod(make_config, http, site, caplog, server_pack):
    """It was asked for by hand as "project-99", with a link that leads nowhere, and the server couldn't be made (#849)."""
    loses_its_name(site, 99)
    version = publish(site, 9001, [(11, 110), (99, 990)], server_pack)
    info = curseforgepack.preview(http, "key", version)
    assert [(x["name"], bool(x.get("gone"))) for x in info["mods"]] == [("Core Mod", False), ("Short Lived 1.0", True)]
    assert handdownload.needed(http, "key", "fabric", "1.21.1", [], version) == []
    m, out = made(make_config, http, version)
    assert out["unavailable"] == ["Short Lived 1.0"] and out["friends"] == [] and m.config.client.mods == []
    assert "Short Lived 1.0 isn't on CurseForge any more: the server is set up without it" in caplog.text
    assert m.config.modpack.name == "Big Pack 9001"
    assert update(m).ok and jars(m) == {"core-1.0.jar"}


def test_a_mod_without_a_name_whose_file_is_still_there_is_installed(make_config, http, site):
    loses_its_name(site, 99, file=True)
    version = publish(site, 9001, [(11, 110), (99, 990)])
    assert [(x["name"], bool(x.get("gone"))) for x in curseforgepack.preview(http, "key", version)["mods"]] == [("Core Mod", False), ("Short Lived 1.0", False)]
    m, out = made(make_config, http, version)
    assert not out["unavailable"] and update(m).ok and jars(m) == {"core-1.0.jar", "short-1.0.jar"}


def test_one_that_must_be_fetched_by_hand_isnt_gone(http, site):
    """It has its name and page: only its maker doesn't let programs download it."""
    site.files[99]["downloadUrl"] = None
    version = publish(site, 9001, [(11, 110), (99, 990)])
    assert [(x["name"], x["manual"], bool(x.get("gone"))) for x in curseforgepack.preview(http, "key", version)["mods"]][1] == ("Short Lived", True, False)


@pytest.mark.parametrize("told", [False, True], ids=["its file gone too", "its file still told"])
def test_the_pack_keeps_its_own_name(make_config, http, site, told):
    """It was called after the mod that's gone (#774)."""
    file = {**site.files[99], "displayName": "Short Lived 3.2"}
    leaves(site, 99)
    version = publish(site, 9001, [(11, 110), (99, 990)])
    known = http.posts[f"{cf.API}/mods/files"]
    http.posts[f"{cf.API}/mods/files"] = lambda body: {"data": known(body)["data"] + ([file] if told and 990 in body["fileIds"] else [])}
    m, out = made(make_config, http, version)
    assert out["name"] == m.config.modpack.name == "Big Pack 9001"
    assert out["unavailable"] == ["Short Lived 3.2" if told else "CurseForge 99"]


def test_nothing_is_gone_when_curseforge_knows_none_of_them(http, site):
    """An empty answer says nothing about any mod."""
    version = publish(site, 9001, [(11, 110), (99, 990)])
    http.posts[f"{cf.API}/mods"] = lambda body: {"data": []}
    assert not any(x.get("gone") for x in curseforgepack.preview(http, "key", version)["mods"])


def test_a_pack_update_never_takes_it_off_the_server(make_config, http, site):
    """The mod is installed and works. The update can't look it up, so it stops and says so, and everything stays."""
    m, _ = made(make_config, http, publish(site, 9001, [(11, 110), (99, 990)]))
    assert update(m).ok and jars(m) == {"core-1.0.jar", "short-1.0.jar"}
    leaves(site, 99)
    publish(site, 9003, [(11, 110), (22, 220), (99, 999)])
    p = packupdate.plan(m, packupdate.open_version(m, "9003"))
    assert p.remove == [] and p.move == [] and p.friends_add == [] and [x.key for x in p.add] == ["curseforge:22"]
    with pytest.raises(ModpackError, match="no CurseForge mod '99'"):
        packupdate.run(daemon_of(m), "9003")
    assert jars(m) == {"core-1.0.jar", "short-1.0.jar"}
    cfg = configmod.load(m.config.root)
    assert [x.id for x in cfg.mods] == ["11", "99"] and cfg.modpack.version == "9001" and cfg.client.mods == []


@pytest.mark.parametrize("fid", [990, 999], ids=["the same file", "another file"])
def test_a_pack_update_keeps_one_that_lost_its_name(make_config, http, site, fid):
    """As the real CurseForge tells it (#849): the file that's here stays, and the rest of the update goes in."""
    m, _ = made(make_config, http, publish(site, 9001, [(11, 110), (99, 990)]))
    assert update(m).ok and jars(m) == {"core-1.0.jar", "short-1.0.jar"}
    loses_its_name(site, 99)
    publish(site, 9003, [(11, 110), (22, 220), (99, fid)])
    p = packupdate.plan(m, packupdate.open_version(m, "9003"))
    assert p.remove == [] and p.move == [] and p.friends_add == [] and [x.key for x in p.add] == ["curseforge:22"]
    packupdate.run(daemon_of(m), "9003")
    cfg = configmod.load(m.config.root)
    assert jars(m) == {"core-1.0.jar", "extra-1.0.jar", "short-1.0.jar"}
    assert cfg.modpack.version == "9003" and "99" in [x.id for x in cfg.mods]


def test_one_you_removed_stays_removed(make_config, http, site):
    m, _ = made(make_config, http, publish(site, 9001, [(11, 110), (99, 990)]))
    configmod.remove_mod(m.config.path, "curseforge", "99")
    m.reload_config()
    assert update(m).ok and jars(m) == {"core-1.0.jar"}
    f, project = site.files[99], site.mods[99]
    leaves(site, 99)
    publish(site, 9003, [(11, 110), (22, 220), (99, 990)])
    packupdate.run(daemon_of(m), "9003")
    assert jars(m) == {"core-1.0.jar", "extra-1.0.jar"} and packupdate.load_state(m.config.root)["removed"] == ["curseforge:99"]
    site.files[99], site.mods[99] = f, project  # (back on CurseForge)
    curseforgepack._previews.clear()
    publish(site, 9005, [(11, 110), (22, 220), (99, 990)])
    p = packupdate.plan(m, packupdate.open_version(m, "9005"))
    assert p.add == [] and [x.key for x in p.kept_removed] == ["curseforge:99"]


def test_one_the_server_never_had_isnt_added(make_config, http, site):
    m, _ = made(make_config, http, publish(site, 9001, [(11, 110)]))
    leaves(site, 99)
    publish(site, 9003, [(11, 110), (22, 220), (99, 990)])
    p = packupdate.plan(m, packupdate.open_version(m, "9003"))
    assert [x.key for x in p.add] == ["curseforge:22"] and p.friends_add == [] and p.remove == []
