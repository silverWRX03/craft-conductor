"""Mod lists only offer mods that really run on the chosen version; alpha/beta-only mods on request."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import config as configmod, lock as lockmod, setup as setupmod
from craft_conductor.browse import Browser
from craft_conductor.config import ConfigError, ModSpec
from craft_conductor.mods.modrinth import API, ModrinthProvider

from test_hub import login
from test_manager import manager, update


def test_readiness_lookup_failure_is_unknown_and_local_files_are_included(hub_env, modrinth):
    from craft_conductor.http import HttpError
    hub, c = hub_env
    login(c)
    modrinth.project("MOD", "mod")
    modrinth.version("MOD", "1", ["1.21.1"])
    assert c.post("/api/servers/alpha/mods/add", {"id": "mod"})[0] == 200
    m = hub.get("alpha").m
    assert update(m).ok
    (m.mods_dir / "local.jar").write_bytes(b"local test file")
    hub.http.json[f"{API}/project/MOD/version"] = HttpError("https://api.modrinth.com", 503, "unavailable")
    r = c.get("/api/servers/alpha/updates/readiness?version=1.21.2")[1]
    assert r["counts"]["unknown"] == 2 and r["counts"]["green"] == 0


def test_release_file_must_match_loader_even_if_api_filter_fails(http, modrinth):
    modrinth.project("MOD", "mod")
    modrinth.version("MOD", "1", ["1.21.1"], loaders=("forge",))
    http.json[f"{API}/project/MOD/version"] = modrinth.versions["MOD"]
    assert ModrinthProvider(http).best_channels(["MOD"], ("fabric",), "1.21.1") == {"MOD": None}


def test_curseforge_file_must_match_loader_even_if_api_filter_fails(http):
    """As for Modrinth: a file whose own tags name only another loader isn't installed, whatever the
    API's loader filter let through; one that names no loader is taken at the filter's word."""
    from craft_conductor.mods import curseforge as cf
    from craft_conductor.mods.base import Unavailable
    http.json[f"{cf.API}/mods/77"] = {"data": {"id": 77, "slug": "mod", "name": "Mod"}}

    def files(*tags):
        return {"data": [{"id": 7700 + i, "fileName": f"mod-{i}.jar", "displayName": f"Mod {i}", "releaseType": 1,
                          "gameVersions": list(t), "fileDate": f"2025-01-0{i + 1}T00:00:00Z", "downloadUrl": "https://edge.forgecdn.net/x.jar"}
                         for i, t in enumerate(tags)]}
    provider = cf.CurseForgeProvider(http, "fake-key-for-tests")
    http.json[f"{cf.API}/mods/77/files"] = files(["1.21.1", "Forge"])  # (the filter asked for Fabric)
    with pytest.raises(Unavailable):
        provider.resolve(ModSpec("curseforge", "77"), "1.21.1", ("fabric",), "release")
    assert provider.supported_versions(ModSpec("curseforge", "77"), ("fabric",), "release") == set()
    http.json[f"{cf.API}/mods/77/files"] = files(["1.21.1", "Fabric"], ["1.21.1", "Forge"], ["1.21.1"])
    assert provider.resolve(ModSpec("curseforge", "77"), "1.21.1", ("fabric",), "release").filename == "mod-2.jar"
    http.json[f"{cf.API}/mods/77/files"] = files(["1.21.1", "Fabric", "Quilt"])
    assert provider.resolve(ModSpec("curseforge", "77"), "1.21.1", ("quilt",), "release").filename == "mod-0.jar"


def publish(modrinth, http):
    modrinth.project("GOOD", "goodmod", "Good Mod")
    modrinth.version("GOOD", "1.0", ["1.21.1"])
    modrinth.project("FORGE", "forgeonly", "Forge Only")  # 1.21.1 only on Forge, Fabric only for 1.20.1
    modrinth.version("FORGE", "1.0", ["1.21.1"], loaders=("forge",))
    modrinth.version("FORGE", "0.9", ["1.20.1"])
    modrinth.project("BETA", "betamod", "Beta Mod")
    modrinth.version("BETA", "0.1", ["1.21.1"], version_type="beta")
    hits = [{"project_id": pid, "slug": slug, "title": pid, "description": "", "downloads": 1, "versions": ["1.21.1"]}
            for pid, slug in (("GOOD", "goodmod"), ("FORGE", "forgeonly"), ("BETA", "betamod"))]
    http.json[f"{API}/search"] = {"total_hits": 3, "hits": hits}


def test_only_mods_with_a_real_build_are_listed(http, modrinth):
    publish(modrinth, http)
    b = Browser(http)
    r = b.search("modrinth", "mod", "", loader="fabric", version="1.21.1")
    assert [x["slug"] for x in r["results"]] == ["goodmod"] and r["results"][0]["channel"] == "release"
    assert r["hidden"] == 1 and r["early_hidden"] == 1
    r = b.search("modrinth", "mod", "", loader="fabric", version="1.21.1", early=True)
    assert [(x["slug"], x["channel"]) for x in r["results"]] == [("goodmod", "release"), ("betamod", "beta")]
    assert ModrinthProvider(http).best_channels(["GOOD", "FORGE", "BETA"], ("fabric",), "1.21.1") == \
        {"GOOD": "release", "FORGE": None, "BETA": "beta"}


def test_setup_and_mods_page_lists(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth, hub.http)
    r = c.get("/api/hub/mods/search?loader=fabric&version=1.21.1&q=mod")[1]
    assert [x["slug"] for x in r["results"]] == ["goodmod"] and (r["hidden"], r["early_hidden"]) == (1, 1)
    r = c.get("/api/hub/mods/search?loader=fabric&version=1.21.1&q=mod&early=1")[1]
    assert [x["slug"] for x in r["results"]] == ["goodmod", "betamod"]
    r = c.get("/api/servers/alpha/mods/search?q=mod")[1]  # the server's own version
    assert [x["slug"] for x in r["results"]] == ["goodmod"]
    # A beta-only mod: only with its own channel, which is kept in craft-conductor.toml.
    assert c.get("/api/hub/mods/requires?id=betamod&loader=fabric&version=1.21.1")[1]["compatible"] is False
    assert c.get("/api/hub/mods/requires?id=betamod&loader=fabric&version=1.21.1&channel=beta")[1]["compatible"]
    status, body, _ = c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "betamod"})
    assert status == 409 and body["confirm"] == "early:beta" and "Beta Mod only has beta builds" in body["error"]  # (asked: #133)
    status, body, _ = c.post("/api/servers/alpha/mods/add-many",
                             {"mods": [{"source": "modrinth", "id": "betamod", "channel": "beta"}]})
    assert status == 200 and body["added"] == ["Beta Mod"]
    alpha = hub.get("alpha")
    assert [s.channel for s in alpha.m.config.mods if s.id == "betamod"] == ["beta"]
    assert 'channel = "beta"' in (alpha.m.config.path).read_text()
    configured = {m["id"]: m for m in c.get("/api/servers/alpha/mods")[1]["configured"]}
    assert configured["betamod"]["channel"] == "beta"
    # the quick check takes the mod's own channel into account
    assert c.post("/api/servers/alpha/mods/check", {})[1]["problems"] == []
    r = c.post("/api/hub/mods/check", {"loader": "fabric", "minecraft": "1.21.1", "mods": ["betamod"]})[1]
    assert r["problems"] and "no fabric build" in r["problems"][0]["reason"]
    r = c.post("/api/hub/mods/check", {"loader": "fabric", "minecraft": "1.21.1", "mods": ["betamod"],
                                       "channels": {"betamod": "beta"}})[1]
    assert r["ok"]


def test_the_required_box_keeps_a_mods_channel_and_datapack(hub_env, modrinth):
    """Ticking or unticking **required** on the Mods page changes only that: a mod allowed early builds
    keeps them, and one used as its datapack stays a datapack."""
    hub, c = hub_env
    login(c)
    publish(modrinth, hub.http)
    assert c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "betamod", "channel": "beta"}]})[0] == 200
    alpha = hub.get("alpha")
    configmod.append_mod(alpha.m.config.path, ModSpec("modrinth", "terralith", datapack=True))
    alpha.m.reload_config()
    for mod in ("betamod", "terralith"):
        assert c.post("/api/servers/alpha/mods/required", {"source": "modrinth", "id": mod, "required": False})[0] == 200
    specs = {s.id: s for s in configmod.load(alpha.m.config.root).mods}
    assert (specs["betamod"].required, specs["betamod"].channel) == (False, "beta")
    assert (specs["terralith"].required, specs["terralith"].datapack) == (False, True)
    assert c.post("/api/servers/alpha/mods/required", {"source": "modrinth", "id": "betamod", "required": True})[0] == 200
    specs = {s.id: s for s in configmod.load(alpha.m.config.root).mods}
    assert (specs["betamod"].required, specs["betamod"].channel) == (True, "beta")
    assert c.post("/api/servers/alpha/mods/required", {"source": "modrinth", "id": "nope", "required": True})[0] == 404


def test_a_mods_own_channel_is_used_for_updates(make_config, http, modrinth):
    modrinth.project("BETA", "betamod", "Beta Mod")
    modrinth.version("BETA", "0.1", ["1.21.1"], version_type="beta")
    modrinth.project("GOOD", "goodmod", "Good Mod")
    modrinth.version("GOOD", "1.0", ["1.21.1"])
    modrinth.version("GOOD", "1.1-beta", ["1.21.1"], version_type="beta")
    cfg = make_config([ModSpec("modrinth", "betamod", channel="beta"), ModSpec("modrinth", "goodmod")])
    assert [s.channel for s in cfg.mods] == ["beta", None]
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    installed = {x.name: x.version_number for x in lockmod.load(cfg.root).mods}
    assert installed == {"Beta Mod": "0.1", "Good Mod": "1.0"}  # the others stay on releases


def test_config_and_setup_accept_a_channel(tmp_path, make_config):
    cfg = make_config()
    configmod.append_mod(cfg.path, ModSpec("modrinth", "x"))
    cfg.path.write_text(cfg.path.read_text() + '\n[[mods]]\nid = "y"\nchannel = "nightly"\n')
    with pytest.raises(ConfigError, match="channel"):
        configmod.load(cfg.root)
    spec = setupmod.SetupSpec.from_dict({"loader": "fabric", "mods": ["a", "b"], "accept_eula": True,
                                         "mod_channels": {"a": "alpha", "b": "release", "c": "x"}})
    assert spec.mod_channels == {"a": "alpha"}
    assert json.dumps(spec.mod_channels)


def test_readiness_for_the_next_minecraft(hub_env, modrinth):
    """The Updates tab's 'Show why': each mod green (release), yellow (alpha/beta) or red (none)."""
    hub, c = hub_env
    login(c)
    for pid, slug, name in (("GRN", "greenmod", "Green Mod"), ("YEL", "yellowmod", "Yellow Mod"), ("RED", "redmod", "Red Mod")):
        modrinth.project(pid, slug, name)
        modrinth.version(pid, "1.0", ["1.21.1"])
    modrinth.version("GRN", "2.0", ["1.21.2"])
    modrinth.version("YEL", "2.0-beta", ["1.21.2"], version_type="beta")
    alpha = hub.get("alpha")
    for slug in ("greenmod", "yellowmod", "redmod"):
        assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": slug})[0] == 200
    assert update(alpha.m).ok
    r = c.get("/api/servers/alpha/updates/readiness?version=1.21.2")[1]
    assert r["minecraft"] == "1.21.2" and r["loader"]["state"] == "green"
    assert [(m["name"], m["state"]) for m in r["mods"]] == [("Red Mod", "red"), ("Yellow Mod", "yellow"), ("Green Mod", "green")]
    assert r["counts"] == {"red": 1, "yellow": 1, "unknown": 0, "green": 1}
    assert c.get("/api/servers/alpha/updates/readiness?version=1.21;rm")[0] == 400


def test_explicit_readiness_check_prepares_upgrade_for_pinned_server(hub_env, modrinth):
    from test_web import wait_for

    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/mods/add", {"id": "fabric-api"})[0] == 200
    assert update(d.m).ok
    d.m.mojang.set_releases(["1.21.1", "1.21.2"])
    assert d.m.config.updates.strategy == "mods-only"
    modrinth.version("FAPI", "0.2", ["1.21.2"])
    base = "/api/servers/alpha"
    ready = c.get(base + "/updates/readiness?version=1.21.2")[1]
    assert ready["strategy"] == "mods-only"
    assert ready["counts"]["green"] == len(d.m.lock.mods) == 1

    def check(body):
        assert c.post(base + "/updates/check", body)[0] == 200
        wait_for(lambda: d.job is None)
        return c.get(base + "/updates")[1]["check"]

    assert check({})["up_to_date"]
    selected = check({"target": "1.21.2"})
    assert selected["target"] == "1.21.2" and not selected["up_to_date"]
    assert not selected["manual"] and not selected["blocked"]
    assert d.m.lock.minecraft == "1.21.1"
    assert d.m.config.updates.strategy == "mods-only"
    (d.m.mods_dir / "unverified.jar").write_bytes(b"local file")
    blocked = check({"target": "1.21.2"})
    assert blocked["target"] is None
    assert any(b["name"] == "unverified.jar" for b in blocked["blocked"][0]["blockers"])


def test_a_mod_whose_required_library_only_has_beta_builds_can_be_added_to_a_server(hub_env, modrinth):
    """JEI needs MezzConfig, which only has beta builds for NeoForge 1.21.1: adding JEI to an existing
    server was refused, saying no build exists (#133). The page is told it only has beta builds and
    asks, as New server does; added with the beta channel, both install."""
    hub, c = hub_env
    login(c)
    modrinth.project("MEZZ", "mezzconfig", "MezzConfig")
    modrinth.version("MEZZ", "0.6.8", ["1.21.1"], version_type="beta")
    modrinth.project("JEIM", "jei", "Just Enough Items (JEI)")
    modrinth.version("JEIM", "19.0", ["1.21.1"], deps=["MEZZ"])
    modrinth.version("JEIM", "19.1-beta", ["1.21.1"], deps=["MEZZ"], version_type="beta")
    m = hub.get("alpha").m
    assert update(m).ok
    status, r, _ = c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "jei"})
    assert status == 409 and r["confirm"] == "early:beta", r
    # (JEI has a release: only MezzConfig is said to have nothing but beta builds, and that JEI then takes its betas)
    assert r["error"].startswith("MezzConfig only has beta builds for Minecraft 1.21.1"), r["error"]
    assert "Just Enough Items (JEI) takes its beta builds too" in r["error"] and "no compatible" not in r["error"]
    # The mod browser's line under the selection says so too, before anything is added.
    r = c.get("/api/servers/alpha/mods/requires?id=jei")[1]
    assert not r["compatible"] and r.get("early") == "beta", r
    assert "MezzConfig, which only has beta builds for Minecraft 1.21.1" in r["reason"] and "no compatible" not in r["reason"]
    assert not any(s.id == "jei" for s in configmod.load(m.config.root).mods)  # (nothing added yet)
    # The mod browser's Add selected mods says the same about it, and which channel would do.
    r = c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "jei", "name": "JEI"}]})[1]
    assert r["added"] == [] and r["skipped"][0]["early"] == "beta"
    # Added anyway: JEI with the beta channel, which MezzConfig follows.
    status, r, _ = c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "jei", "channel": "beta"})
    assert status == 200 and r["deps"] == ["MezzConfig"], r
    m.reload_config()
    assert update(m).ok
    assert {x.name for x in m.lock.mods} >= {"Just Enough Items (JEI)", "MezzConfig"}
    # A mod with nothing at all for this Minecraft is refused as before.
    modrinth.project("NONE", "nothing-here", "Nothing Here")
    modrinth.version("NONE", "1.0", ["1.20.1"])
    status, r, _ = c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "nothing-here"})
    assert status == 400 and not r.get("confirm")


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                    reason="optional browser verification")
def test_a_mod_whose_library_only_has_beta_builds_is_asked_about_in_a_real_browser(hub_env, modrinth):
    hub, c = hub_env
    modrinth.project("MEZZ", "mezzconfig", "MezzConfig")
    modrinth.version("MEZZ", "0.6.8", ["1.21.1"], version_type="beta")
    for pid, slug, name in (("JEIM", "jei", "Just Enough Items (JEI)"), ("SKIN", "appleskin", "AppleSkin"),
                            ("OTHR", "other-viewer", "Other Viewer")):
        modrinth.project(pid, slug, name)
        modrinth.version(pid, "1.0", ["1.21.1"], deps=["MEZZ"] if pid != "SKIN" else [])
    assert update(hub.get("alpha").m).ok
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_add_early_deps.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
