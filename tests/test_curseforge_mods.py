"""Mods from CurseForge: what they need on this server's loader, and whether they fit before they're added."""

import pytest

from craft_conductor.config import ModSpec
from craft_conductor.http import HttpError
from craft_conductor.mods.curseforge import API, CurseForgeProvider
from craft_conductor.mods.modrinth import API as MODRINTH, ModrinthProvider
from craft_conductor.web import mod_requirements

from cfstand import CurseForge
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
