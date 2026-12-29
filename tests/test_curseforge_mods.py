"""Mods from CurseForge: what they need on this server's loader, and whether they fit before they're added."""

import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import config as configmod
from craft_conductor.config import ModSpec
from craft_conductor.http import HttpError
from craft_conductor.mods.base import ModFile
from craft_conductor.mods.curseforge import API, CurseForgeProvider
from craft_conductor.mods.modrinth import API as MODRINTH, ModrinthProvider
from craft_conductor.web import mod_requirements

from cfstand import CurseForge
from test_hub import login
from test_planner import planner


@pytest.mark.parametrize("index", [True, False], ids=["its newest files listed", "its files looked through"])
@pytest.mark.parametrize("mine, other", [("fabric", "neoforge"), ("neoforge", "fabric")])
def test_another_loaders_library_isnt_needed(make_config, http, mine, other, index):
    """A mod with one file for two loaders lists what it needs on each; the other loader's stopped every update (#716)."""
    site = CurseForge(http)
    http.json[f"{MODRINTH}/search"] = {"hits": [], "total_hits": 0}
    site.add(700, "backpacks", "Backpacks", ["1.21.1"], ["Fabric", "NeoForge"], deps=[701, 702])
    site.add(701, "onelib", "One Loader Lib", ["1.21.1"], [other], index=index)
    site.add(702, "lib", "Lib", ["1.21.1"], ["Fabric", "NeoForge"], index=index)
    p = planner(make_config([ModSpec("curseforge", "700")]), http)
    p.providers["curseforge"] = CurseForgeProvider(http, "key")
    p.loader.mod_loaders = (mine,)
    plan = p.plan_for("1.21.1")
    assert plan.blockers == [] and [m.name for m in plan.mods] == ["Backpacks", "Lib"]
    r = mod_requirements(ModrinthProvider(http), "curseforge:700", (mine,), "1.21.1", curseforge=p.providers["curseforge"])
    assert r["compatible"] and [d["name"] for d in r["deps"]] == ["Lib"]


def test_a_library_that_cant_be_told_apart_stays_needed(http):
    """No build for this Minecraft, files that name no loader, or a site that doesn't answer: that's never a reason
    to leave a library out."""
    site, provider = CurseForge(http), CurseForgeProvider(http, "key")
    site.add(701, "oldlib", "Old Lib", ["1.20.1"], ["Fabric"], index=True)
    site.add(702, "plain", "Plain Lib", ["1.21.1"], [])
    site.add(703, "both", "Both", ["1.21.1"], ["NeoForge"], index=True)
    site.mods[703]["latestFilesIndexes"].append({"gameVersion": "1.21.1", "modLoader": None})
    site.add(704, "down", "Down", ["1.21.1"], ["NeoForge"])
    http.json[f"{API}/mods/704/files"] = HttpError("x", 503, "down")
    site.add(705, "theirs", "Theirs", ["1.21.1"], ["NeoForge"])
    site.add(700, "mod", "Mod", ["1.21.1"], ["Fabric", "NeoForge"], deps=[701, 702, 703, 704, 705, 706])
    needs = lambda **kw: provider.resolve(ModSpec("curseforge", "700", **kw), "1.21.1", ("fabric",), "release").dependencies  # noqa: E731
    assert needs() == ["701", "702", "703", "704", "706"]
    assert needs(pack=True) == ["701", "702", "703", "704", "705", "706"]   # (a modpack's: not looked up)


@pytest.mark.parametrize("index", [True, False], ids=["its newest files listed", "its files looked through"])
def test_a_librarys_old_files_without_a_loader_dont_keep_it_needed(http, index):
    """Fabric Language Kotlin: its two oldest files, for a 1.14 snapshot, name no loader, all others say Fabric; Zoomify
    couldn't be added on NeoForge because of them (#847). One for this very Minecraft could be for any loader."""
    site, provider = CurseForge(http), CurseForgeProvider(http, "key")
    site.add(700, "zoomify", "Zoomify", ["26.1.2"], ["Fabric", "NeoForge"], deps=[701])
    site.add(701, "fabric-language-kotlin", "Fabric Language Kotlin", ["26.1.2"], ["Fabric"], index=index)
    older = {"id": 9, "modId": 701, "displayName": "1.3.10", "fileName": "old.jar", "releaseType": 1, "fileDate": "2018-12-20T00:00:00Z",
             "downloadUrl": "https://edge.forgecdn.net/files/701/9/old.jar", "hashes": [], "dependencies": []}
    needs = lambda: provider.resolve(ModSpec("curseforge", "700"), "26.1.2", ("neoforge",), "release").dependencies  # noqa: E731
    for version, still in (("1.14-Snapshot", []), ("26.1.2", ["701"])):
        if index:
            site.mods[701]["latestFilesIndexes"].append({"gameVersion": version, "fileId": 9, "filename": "old.jar", "releaseType": 1})
        else:
            http.json[f"{API}/mods/701/files"] = {"data": [site.files[701], {**older, "gameVersions": [version]}]}
        assert needs() == still, version


@pytest.mark.parametrize("index", [True, False], ids=["its newest files listed", "its files looked through"])
def test_a_library_with_many_files_for_other_loaders_is_found(http, index):
    """CurseForge gives 50 files at a time: this loader's one is after 60 for another."""
    site, provider = CurseForge(http), CurseForgeProvider(http, "key")
    site.add(700, "mod", "Mod", ["1.21.1"], ["Fabric", "NeoForge"], deps=[701])
    mine = site.add(701, "biglib", "Big Lib", ["1.21.1"], ["Fabric"])
    files = [{**mine, "id": 9000 + n, "fileName": f"biglib-neo-{n}.jar", "fileDate": "2026-06-01T00:00:00Z",
              "gameVersions": ["1.21.1", "NeoForge"]} for n in range(60)] + [mine]
    if index:
        site.mods[701]["latestFilesIndexes"] = [{"gameVersion": "1.21.1", "modLoader": n} for n in (6, 4)]

    def listing(params):
        loader = {4: "Fabric", 6: "NeoForge"}.get(params.get("modLoaderType"))
        found = [f for f in files if loader is None or loader in f["gameVersions"]]
        return {"data": found[params["index"]:params["index"] + params["pageSize"]]}
    http.json[f"{API}/mods/701/files"] = listing
    assert provider.resolve(ModSpec("curseforge", "700"), "1.21.1", ("fabric",), "release").dependencies == ["701"]
    assert provider.resolve(ModSpec("curseforge", "701"), "1.21.1", ("fabric",), "release").version_id == str(mine["id"])


@pytest.fixture
def shop(hub_env, monkeypatch):
    """The test server with CurseForge switched on."""
    hub, c = hub_env
    login(c)
    m = hub.get("alpha").m
    load = m.reload_config

    def reload_config(*a, **kw):
        out = load(*a, **kw)
        m.providers["curseforge"] = CurseForgeProvider(hub.http, "key")
        m.config.curseforge_api_key = "key"
        return out
    monkeypatch.setattr(m, "reload_config", reload_config)
    reload_config()
    hub.http.json[f"{MODRINTH}/search"] = {"hits": [], "total_hits": 0}
    return hub, c, CurseForge(hub.http), m


def add(shop, mod_id: str, **more) -> dict:
    _, c, _, _ = shop
    status, r, _ = c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "curseforge", "id": mod_id, "name": "It", **more}]})
    assert status == 200, r
    return r


def listed(shop) -> list[str]:
    return [f"{x.source}:{x.id}" for x in configmod.load(shop[3].config.root).mods]


def test_a_mod_that_fits_is_added_with_what_it_needs(shop):
    _, _, site, m = shop
    site.add(700, "backpacks", "Backpacks", ["1.21.1"], ["Fabric", "NeoForge"], deps=[701, 702])
    site.add(701, "neolib", "Neo Lib", ["1.21.1"], ["NeoForge"], index=True)
    site.add(702, "lib", "Lib", ["1.21.1"], ["Fabric"])
    assert add(shop, "700")["added"] == ["Backpacks"] and "curseforge:backpacks" in listed(shop)
    assert m.planner().plan_for("1.21.1").blockers == []


def test_a_mod_that_doesnt_fit_isnt_added_and_its_said_why(shop):
    """It was added without a word, and no update went in after that (#728)."""
    hub, _, site, _ = shop
    before = listed(shop)
    site.add(700, "backpacks", "Backpacks", ["1.21.1"], ["Fabric"], deps=[701])
    site.add(701, "oldlib", "Old Lib", ["1.20.1"], ["Fabric"])
    site.add(710, "neomod", "Neo Mod", ["1.21.1"], ["NeoForge"])
    hub.http.json[f"{API}/mods/710/files"] = {"data": [site.files[710]]}  # (the site's own filter lets it through)
    site.add(720, "quiet", "Quiet Mod", ["1.21.1"], ["Fabric"])
    hub.http.json[f"{API}/mods/720/files"] = HttpError("x", 503, "down")
    for mod_id, why in (("700", "Backpacks requires Old Lib, but no compatible Old Lib release was found"),
                        ("710", "Neo Mod has no Fabric build for Minecraft 1.21.1"), ("720", "couldn't check Quiet Mod")):
        r = add(shop, mod_id)
        assert r["added"] == [] and why in r["skipped"][0]["reason"], r
    assert listed(shop) == before


def test_a_mod_with_only_early_builds_asks_first(shop):
    _, _, site, m = shop
    site.add(700, "fresh", "Fresh", ["1.21.1"], ["Fabric"], release=2)
    site.add(701, "wants", "Wants", ["1.21.1"], ["Fabric"], deps=[700])
    for mod_id in ("700", "701"):
        r = add(shop, mod_id)
        assert r["added"] == [] and r["skipped"][0]["early"] == "beta" and r["skipped"][0]["reason"].startswith("Fresh only has beta builds"), r
    assert add(shop, "700", channel="beta")["added"] == ["Fresh"]
    assert m.planner().plan_for("1.21.1").blockers == []


def test_the_mod_browser_shows_only_files_for_this_loader(shop):
    hub, c, site, _ = shop
    site.add(710, "neomod", "Neo Mod", ["1.21.1"], ["NeoForge"])
    hub.http.json[f"{API}/mods/710/files"] = {"data": [site.files[710]]}
    site.add(711, "fabmod", "Fab Mod", ["1.21.1"], ["Fabric"])
    site.add(712, "down", "Down Mod", ["1.21.1"], ["Fabric"])
    hub.http.json[f"{API}/mods/712/files"] = HttpError("x", 503, "down")
    status, r, _ = c.get("/api/servers/alpha/browse/search?type=mod&q=mod&source=curseforge")
    assert status == 200 and {x["name"]: x["channel"] for x in r["results"]} == {"Fab Mod": "release", "Down Mod": None}, r
    assert r["hidden"] == 1


@pytest.mark.parametrize("first", ["modrinth", "curseforge"])
def test_the_same_mod_from_the_other_site_isnt_added_twice(shop, modrinth, first):
    """Both files went in the mods folder (#717)."""
    _, c, site, _ = shop
    modrinth.project("JEIM", "jei", "Just Enough Items (JEI)")
    modrinth.version("JEIM", "19.0", ["1.21.1"])
    site.add(238222, "jei", "Just Enough Items (JEI)", ["1.21.1"], ["Fabric"])
    site.add(711, "jeitweaks", "JEI Tweaks", ["1.21.1"], ["Fabric"])
    picks = [{"source": "modrinth", "id": "jei"}, {"source": "curseforge", "id": "238222"}]
    before = listed(shop)
    _, r, _ = c.post("/api/servers/alpha/mods/add-many", {"mods": picks if first == "modrinth" else picks[::-1]})
    assert r["added"] == ["Just Enough Items (JEI)"] and len(listed(shop)) == len(before) + 1
    assert [x["reason"] for x in r["skipped"]] == [f"Just Enough Items (JEI) is already listed, from {'Modrinth' if first == 'modrinth' else 'CurseForge'}"]
    assert add(shop, "711")["added"] == ["JEI Tweaks"]  # (another mod is another mod)


def two_backpacks(shop, modrinth) -> None:
    """Anna's from Modrinth, on the server, and Ben's on CurseForge: two mods with the same name."""
    hub, _, site, _ = shop
    modrinth.project("BPMOD", "backpacks-by-anna", "Backpacks", client_side="required", server_side="required")
    modrinth.version("BPMOD", "1.0", ["1.21.1"])
    hub.http.json[f"{MODRINTH}/search"] = {"hits": [{"project_id": "BPMOD", "slug": "backpacks-by-anna", "title": "Backpacks"}]}
    f = site.add(700, "backpacks-by-ben", "Backpacks", ["1.21.1"], ["Fabric"])
    f["hashes"] = [{"value": "a" * 40, "algo": 1}]
    hub.http.posts[f"{MODRINTH}/version_files"] = {}


ASKED = "Backpacks is on this server already, from {}. If this is the same mod, the server won't start with both"


@pytest.mark.parametrize("first", ["modrinth", "curseforge"])
def test_another_mod_with_the_same_name_is_asked_about(shop, modrinth, first):
    """It was refused, with no way to add it (#717)."""
    _, c, _, m = shop
    two_backpacks(shop, modrinth)
    both = [{"source": "modrinth", "id": "backpacks-by-anna", "name": "Backpacks"}, {"source": "curseforge", "id": "700", "name": "Backpacks"}]
    one, two = both if first == "modrinth" else both[::-1]
    asked = ASKED.format("Modrinth" if first == "modrinth" else "CurseForge")
    _, r, _ = c.post("/api/servers/alpha/mods/add-many", {"mods": [one, two]})
    assert r["added"] == ["Backpacks"] and r["skipped"] == [{"name": "Backpacks", "reason": asked, "same_name": True}]
    status, r, _ = c.post("/api/servers/alpha/mods/add", two)
    assert status == 409 and r["error"] == asked and r["confirm"] == "same-name"
    _, r, _ = c.post("/api/servers/alpha/mods/add-many", {"mods": [{**two, "same_name": True}]})
    assert r["added"] == ["Backpacks"] and {"modrinth:backpacks-by-anna", "curseforge:backpacks-by-ben"} <= set(listed(shop))
    plan = m.planner().plan_for("1.21.1")
    assert plan.blockers == [] and len([x for x in plan.mods if x.name == "Backpacks"]) == 2


@pytest.mark.parametrize("installed", [False, True], ids=["only listed", "installed"])
@pytest.mark.parametrize("first", ["modrinth", "curseforge"])
def test_a_third_mod_with_that_name_doesnt_hide_the_one_thats_here(shop, modrinth, first, installed):
    """Bookshelf: on Modrinth, the one that CurseForge's address leads to is somebody else's, and the check stopped at it (#848)."""
    hub, c, site, m = shop
    modrinth.project("DARK", "bookshelf-lib", "Bookshelf")
    modrinth.version("DARK", "21.0", ["1.21.1"])
    modrinth.project("LOOHP", "bookshelf", "Bookshelf")
    hits = [{"project_id": "LOOHP", "slug": "bookshelf", "title": "Bookshelf"}, {"project_id": "DARK", "slug": "bookshelf-lib", "title": "Bookshelf"}]
    hub.http.json[f"{MODRINTH}/search"] = {"hits": hits}
    site.add(900, "bookshelf-lib-by-another", "Bookshelf", ["1.21.1"], ["Fabric"])
    site.add(228525, "bookshelf", "Bookshelf", ["1.21.1"], ["Fabric"])
    hub.http.posts[f"{MODRINTH}/version_files"] = {}
    both = [{"source": "modrinth", "id": "bookshelf-lib", "name": "Bookshelf"}, {"source": "curseforge", "id": "228525", "name": "Bookshelf"}]
    one, two = both if first == "modrinth" else both[::-1]
    _, r, _ = c.post("/api/servers/alpha/mods/add", one)
    assert r["name"] == "Bookshelf"
    if installed:  # (its name is known here then: a search that doesn't find it changes nothing)
        source, pid = ("modrinth", "DARK") if first == "modrinth" else ("curseforge", "228525")
        m.lock.mods.append(ModFile(key=f"{source}:{pid}", source=source, project_id=pid, name="Bookshelf", version_id="1",
                                   version_number="21.0", filename="bookshelf.jar", url=""))
        hub.http.json[f"{MODRINTH}/search"] = {"hits": hits[:1]}
        hub.http.json[f"{API}/mods/search"] = {"data": [site.mods[900]]}
    before = listed(shop)
    status, r, _ = c.post("/api/servers/alpha/mods/add", two)
    assert status == 409 and r["confirm"] == "same-name", r
    assert r["error"] == ASKED.format("Modrinth" if first == "modrinth" else "CurseForge").replace("Backpacks", "Bookshelf") and listed(shop) == before


def test_the_same_file_on_both_sites_is_the_same_mod(shop, modrinth):
    """With another slug on each site: Modrinth knows CurseForge's file as its own mod's."""
    hub, c, _, _ = shop
    two_backpacks(shop, modrinth)
    hub.http.posts[f"{MODRINTH}/version_files"] = lambda body: {body["hashes"][0]: {"project_id": "BPMOD"}} if body["hashes"] == ["a" * 40] else {}
    assert add(shop, "backpacks-by-anna", source="modrinth")["added"] == ["Backpacks"]
    status, r, _ = c.post("/api/servers/alpha/mods/add", {"source": "curseforge", "id": "700", "same_name": True})
    assert status == 409 and r["error"] == "Backpacks is already listed, from Modrinth" and not r.get("confirm")


def test_a_mod_for_friends_isnt_put_on_the_server_twice(shop, modrinth):
    """Picked for players, a mod that runs on both sides goes on the server too: not when it's there from the other site."""
    _, c, _, _ = shop
    two_backpacks(shop, modrinth)
    assert add(shop, "700")["added"] == ["Backpacks"]
    before = listed(shop)
    status, r, _ = c.post("/api/servers/alpha/client", {"mods": ["backpacks-by-anna"]})
    assert status == 200 and r["also_on_server"] == [] and listed(shop) == before
    assert r["server_skipped"] == [{"name": "Backpacks", "reason": ASKED.format("CurseForge")}]


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")), reason="optional browser verification")
def test_the_page_asks_about_the_same_name(shop, modrinth):
    _, c, _, _ = shop
    two_backpacks(shop, modrinth)
    assert add(shop, "backpacks-by-anna", source="modrinth")["added"] == ["Backpacks"]
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_same_name.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "curseforge:backpacks-by-ben" in listed(shop)


def test_a_mod_is_added_while_the_other_site_cant_be_asked(shop, modrinth):
    hub, _, site, _ = shop
    modrinth.project("JEIM", "jei", "Just Enough Items (JEI)")
    modrinth.version("JEIM", "19.0", ["1.21.1"])
    assert add(shop, "jei", source="modrinth")["added"] == ["Just Enough Items (JEI)"]
    site.add(711, "tweaks", "Tweaks", ["1.21.1"], ["Fabric"])
    hub.http.json[f"{MODRINTH}/search"] = HttpError("x", 503, "down")
    assert add(shop, "711")["added"] == ["Tweaks"]


def test_a_site_that_stops_answering_half_way(shop, modrinth):
    """It said only that Modrinth had trouble: not what was added, and that wasn't in friends' mods either (#718)."""
    hub, c, site, m = shop
    names = ["One", "Two", "Three", "Four"]
    for n in names:
        modrinth.project(n.upper() * 2, n.lower(), n, client_side="required", server_side="required")
        modrinth.version(n.upper() * 2, "1.0", ["1.21.1"])
    site.add(711, "tweaks", "Tweaks", ["1.21.1"], ["Fabric"])
    asked = []

    def down(params):
        asked.append(1)
        raise HttpError(f"{MODRINTH}/project/three", 503, "down")
    hub.http.json[f"{MODRINTH}/project/three"] = hub.http.json[f"{MODRINTH}/project/four"] = down
    picks = [{"source": "modrinth", "id": n.lower(), "name": n} for n in names] + [{"source": "curseforge", "id": "711", "name": "Tweaks"}]
    status, r, _ = c.post("/api/servers/alpha/mods/add-many", {"mods": picks})
    assert status == 200 and r["added"] == ["One", "Two", "Tweaks"]
    why = "api.modrinth.com is having trouble (HTTP 503); try again in a few minutes"
    assert r["skipped"] == [{"name": n, "reason": why, "later": True} for n in ("Three", "Four")] and len(asked) == 1
    m.reload_config()
    assert m.config.client.mods == ["one", "two"] and [x["name"] for x in r["for_players"]] == ["One", "Two"]
