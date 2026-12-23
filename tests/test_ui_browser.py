"""Optional real-browser regressions against the test hub.

Set CRAFT_UI_NODE and CRAFT_UI_PLAYWRIGHT to run (CRAFT_UI_CHANNEL picks the browser: msedge on
Windows unless set). The pictures in the manual and Help come from test_screenshots.py.
The server and Minecraft data are fixtures, never a user's running server.
"""
import os
from pathlib import Path
import subprocess
import shutil
import time

import pytest


@pytest.mark.skipif(not os.environ.get("CRAFT_UI_NODE"), reason="optional browser verification")
def test_browser_regressions(hub_env, modrinth, monkeypatch):
    from craft_conductor import preview
    from test_preview import chunk, write_world
    hub, client = hub_env
    from craft_conductor import config as configmod
    from craft_conductor.config import ModSpec
    from test_manager import update
    m = hub.get("alpha").m
    configmod.append_mod(m.config.path, ModSpec("modrinth", "fabric-api"))
    m.reload_config()
    assert update(m).ok
    hub.get("alpha").m.mojang.set_releases(["1.21.1", "1.21.2"])
    modrinth.version("FAPI", "0.2", ["1.21.2"])
    now = time.time()
    for day in range(1, 8):
        hub.get("alpha").activity.joined("Alex", now - day * 86400)
        hub.get("alpha").activity.left("Alex", now - day * 86400 + 3600)
    # A small deterministic world exercises the actual PNG/tile HTTP endpoints.
    modrinth.project("CHUNKY", "chunky", "Chunky")
    modrinth.version("CHUNKY", "1.0", ["1.21.1"])
    # Release worldgen mod with a beta-only required library, as with TerraBlender.
    modrinth.project("LAND", "example-worldgen", "Example world generation")
    modrinth.version("LAND", "1.0", ["1.21.1"], deps=["LIB"])
    modrinth.project("LIB", "example-library", "Example required library")
    modrinth.version("LIB", "1.0", ["1.21.1"], version_type="beta")
    # A mod whose required library has no build for the newest Minecraft (B6): the version stays.
    modrinth.project("NEEDS", "needs-gone", "Needs Gone")
    modrinth.version("NEEDS", "1.0", ["1.21.1", "1.21.2"], deps=["GONE"])
    modrinth.project("GONE", "gone-library", "Gone Library")
    modrinth.version("GONE", "1.0", ["1.21.1"])
    # Like Terralith on Minecraft 26.x (#81): Fabric and NeoForge builds need a library, a datapack
    # build doesn't, and there's no Forge build; and a players' mod with only a Fabric build.
    modrinth.project("LITHO", "lithostitched", "Lithostitched")
    modrinth.version("LITHO", "1.0", ["1.21.1"], loaders=("fabric", "neoforge"))
    modrinth.project("TERRA", "terralith", "Terralith")
    modrinth.version("TERRA", "2.6", ["1.21.1"], deps=["LITHO"], loaders=("fabric",))
    modrinth.version("TERRA", "2.6n", ["1.21.1"], deps=["LITHO"], loaders=("neoforge",))
    modrinth.version("TERRA", "2.6d", ["1.21.1"], loaders=("datapack",), filename="Terralith_2.6.zip")
    modrinth.project("ZOOM", "fabric-zoom", "Fabric Zoom", server_side="unsupported")
    modrinth.version("ZOOM", "1.0", ["1.21.1"], loaders=("fabric",))
    from craft_conductor.mods.modrinth import API
    hub.http.json[f"{API}/search"] = {"total_hits": 1, "hits": [
        {"project_id": "LAND", "slug": "example-worldgen", "title": "Example world generation",
         "description": "Adds new terrain and biomes. Requires Example required library.",
         "project_type": "mod", "downloads": 100, "server_side": "required", "client_side": "required"}]}

    def generate(session, center, radius, report=None):
        if os.environ.get("CRAFT_UI_WORLD"):
            shutil.copytree(os.environ["CRAFT_UI_WORLD"], session.world, dirs_exist_ok=True)
            return
        chunks = {(x, z): chunk(x, z, block="minecraft:grass_block" if x < 0 else "minecraft:water")
                  for x in range(-8, 8) for z in range(-8, 8)}
        chunks[(-2, -2)]["structures"] = {"starts": {"minecraft:village_plains": {  # (a point of interest)
            "id": "minecraft:village_plains", "ChunkX": -2, "ChunkZ": -2, "Children": []}}}
        write_world(session.world, chunks, spawn=(8, 8))
    monkeypatch.setattr(preview.MapSession, "generate", generate)
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_browser.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(not os.environ.get("CRAFT_UI_NODE"), reason="optional browser verification")
def test_removing_a_mod_whose_dependency_is_unavailable_asks_about_friends_mods(hub_env, modrinth):
    """New server → Manage Mods: Remove in a mod's Dependency unavailable box asks about the ones also
    in friends' mods, as the row's own Remove does (#147)."""
    hub, client = hub_env
    modrinth.project("LIB", "recipe-lib", "Recipe Library")
    modrinth.version("LIB", "1.0", ["1.21.1"])  # (none for 1.21.2)
    modrinth.project("REC", "recipes", "Recipe Viewer", server_side="optional")  # (both sides)
    modrinth.version("REC", "3.0", ["1.21.1", "1.21.2"], deps=["LIB"])
    hub.get("alpha").m.mojang.set_releases(["1.21.1", "1.21.2"])
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_remove.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(not os.environ.get("CRAFT_UI_NODE"), reason="optional browser verification")
def test_new_server_keeps_the_port_typed_in(hub_env):
    """New server: the port typed in stays after going to another page and back (#195)."""
    hub, client = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_port.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
