"""The mod browser's sites, for the owner and for someone invited, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_mod_sources.py
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor.mods import hangar

from cfstand import CurseForge
from test_access import owner_ready
from test_remote import PERSON_PASSWORD, STRONG, invite

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
MODRINTH = "https://api.modrinth.com/v2/search"


def look(base, *parts):
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_mod_sources.cjs")), base, PERSON_PASSWORD, STRONG, *parts],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return json.loads(r.stdout)


@pytest.fixture
def key(monkeypatch, request):
    """The CurseForge key this copy has, before its servers are read ("": none)."""
    monkeypatch.setenv("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", request.param)


@pytest.mark.parametrize("key", ["example-key"], indirect=True)
def test_curseforge_works_for_someone_who_may_add_mods(key, hub_env):
    """The page asked them for a key that was there (#768)."""
    hub, c = hub_env
    hub.http.json[MODRINTH] = {"hits": [], "total_hits": 0}  # (the site it opens with)
    CurseForge(hub.http).add(11, "cool-mod", "Cool Mod", ["1.21.1"], ["Fabric"])
    owner_ready(hub, c)
    invite(hub, c, "Robin", {"alpha": ["status.view", "mods.view", "mods.manage"]})
    out = look(c.base, "curseforge:Robin", "curseforge:owner")
    assert out["curseforge:Robin"] == out["curseforge:owner"] == {
        "results": ["Cool Mod"], "notice": "", "boxes": 0, "refused": [], "link": ["Open on CurseForge ↗", "www.curseforge.com"]}


def test_a_plugins_button_names_the_site_it_opens(hub_env):
    """One from Hangar said Modrinth (#779)."""
    hub, c = hub_env
    plugin = {"name": "ViaVersion", "namespace": {"owner": "ViaVersion", "slug": "ViaVersion"}, "description": "Newer clients on older servers"}
    hub.http.json[MODRINTH] = {"hits": [], "total_hits": 0}
    hub.http.json[f"{hangar.API}/projects"] = {"pagination": {"count": 1}, "result": [plugin]}
    hub.http.json[f"{hangar.API}/projects/ViaVersion"] = plugin
    owner_ready(hub, c)
    out = look(c.base, "hangar:owner")["hangar:owner"]
    assert out["results"] == ["ViaVersion by ViaVersion"] and out["link"] == ["Open on Hangar ↗", "hangar.papermc.io"]


@pytest.mark.parametrize("key", [""], indirect=True)
def test_without_a_key_only_the_owner_is_asked_for_one(key, hub_env):
    hub, c = hub_env
    hub.http.json[MODRINTH] = {"hits": [], "total_hits": 0}
    owner_ready(hub, c)
    invite(hub, c, "Robin", {"alpha": ["status.view", "mods.view", "mods.manage"]})
    out = look(c.base, "curseforge:Robin", "curseforge:owner")
    assert out["curseforge:Robin"] == {
        "results": [], "boxes": 0, "refused": [], "notice": "CurseForge needs an API key Only the owner of this Craft Conductor can add one: "
        "ask them to do it in Craft Conductor settings, under Connections."}
    owner = out["curseforge:owner"]
    assert owner["results"] == [] and owner["boxes"] == 1 and "Paste it here." in owner["notice"]
