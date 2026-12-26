"""What someone who was invited is offered on a server's pages, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_rights.py

Nothing they can press is refused, no page asks for what they may not see, and each permission has its place (#729, #730).
CRAFT_UI_RIGHTS_SHOTS=<folder>: a picture of each page as well.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from craft_conductor import access
from test_access import owner_ready
from test_remote import PERSON_PASSWORD, STRONG, invite
from test_rights import WORLD, _setting_up, setup  # noqa: F401 (a fixture)
from test_web import wait_for

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
SEES = ["status.view"]


def look(base, *parts):
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_rights.cjs")), base, PERSON_PASSWORD, STRONG, *parts],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    out = json.loads(r.stdout)
    for part, seen in out.items():
        assert not seen["refused"], (part, seen)
        assert not seen["loading"], (part, seen)
    return out


def test_the_dashboard_and_players_offer_only_what_they_may_do(hub_env):
    hub, c = hub_env
    owner_ready(hub, c)
    for who, caps in {"viewer": access.PRESETS["viewer"], "moderator": access.PRESETS["moderator"],
                      "makesops": SEES + ["players.op"], "modder": SEES + ["mods.manage"]}.items():
        invite(hub, c, who, {"alpha": sorted(caps)})
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/server/start")[0] == 200
    wait_for(lambda: d.state == "running")
    d.players.add("Steve")
    d.m.mods_dir.mkdir(exist_ok=True)
    (d.m.mods_dir / "good.jar").write_bytes(b"x")
    d.problem = {"time": time.time(), "kind": "crash", "title": "Good Mod stopped the server", "words": "It has a fault.", "evidence": "",
                 "actions": [{"kind": "disable-jar", "filename": "good.jar", "label": "Switch off good.jar", "note": ""}]}
    out = look(c.base, "dashboard:viewer", "dashboard:moderator", "dashboard:makesops", "dashboard:modder", "dashboard:owner", "players:moderator")
    viewer, moderator, ops, modder, owner = (out["dashboard:" + w] for w in ("viewer", "moderator", "makesops", "modder", "owner"))
    assert viewer["problem"] == [] and viewer["player"] == [] and not viewer["lag"]
    assert moderator["problem"] == [] and moderator["player"] == ["Kick", "Ban", "More…"] and not moderator["lag"]
    assert ops["player"] == ["Make op"] and "Steve" in ops["made_op"], ops["made_op"]   # (its place: the players who are on, #730)
    assert modder["problem"] == ["Switch off good.jar"]
    assert owner["problem"] == ["Switch off good.jar", "Dismiss"] and owner["player"] == ["Kick", "Message", "Make op", "Ban", "More…"] and owner["lag"]
    on_players = out["players:moderator"]["buttons"]
    assert "Ban" in on_players and "Whitelist" in on_players and not {"Op", "De-op"} & set(on_players)


def test_settings_backups_and_schedule_offer_only_what_they_may_do(hub_env):
    hub, c = hub_env
    owner_ready(hub, c)
    for who, caps in {"manager": access.PRESETS["manager"], "operator": access.PRESETS["operator"], "everyday": SEES + ["settings.safe"],
                      "keeper": SEES + ["backups.delete"], "exporter": SEES + ["server.export"], "deleter": SEES + ["server.delete"]}.items():
        invite(hub, c, who, {"alpha": sorted(caps)})
    base = "/api/servers/alpha"
    assert c.post(base + "/backups/create", {"label": "one"})[0] == 200
    wait_for(lambda: len(c.get(base + "/backups")[1]["backups"]) == 1, timeout=30)
    before = c.get(base + "/settings")[1]
    out = look(c.base, "settings:manager", "settings:exporter", "settings:deleter", "settings:owner", "schedule:manager", "schedule:everyday",
               "backups:operator", "backups:keeper")
    manager = out["settings:manager"]
    assert {"Memory (e.g. 6G)", "Auto-update", "Minecraft version", "Use Aikar's flags"} <= set(manager["greyed"]), manager
    assert "Check accounts with Mojang (online mode)" in " ".join(manager["greyed"]) and "Players can hurt each other (PvP)" not in manager["greyed"]
    assert manager["why"] == ["Changing this is the owner's (or someone they gave it to)"]
    assert "World" not in manager["cards"] and "World tools" in manager["cards"]
    assert "Web map" not in manager["cards"]   # (none is added, and adding one is the owner's: nothing to see)
    assert manager["saved"] and c.get(base + "/settings")[1]["properties"]["pvp"] != before["properties"]["pvp"]
    assert c.get(base + "/settings")[1]["memory"] == before["memory"]
    assert out["settings:exporter"]["cards"] == ["Move to another computer"]
    assert out["settings:deleter"]["cards"] == ["Delete this server"]
    assert out["settings:owner"]["greyed"] == [] and "World" in out["settings:owner"]["cards"]
    assert out["schedule:manager"]["greyed"] == [] and out["schedule:manager"]["saved"]
    assert out["schedule:everyday"]["save"] == "greyed" and out["schedule:everyday"]["open"] == [], out["schedule:everyday"]
    operator = out["backups:operator"]
    assert operator["cards"] == ["Create backup", "Backups"]
    assert operator["restore"] == ["Restoring backups is the owner's (or someone they gave it to)."]
    keeper = out["backups:keeper"]
    assert keeper["cards"] == ["Backup settings"] and "Backups" in keeper["menu"] and "Settings" not in keeper["menu"]
    assert keeper["saved"] and c.get(base + "/settings")[1]["backups_keep"] == 7


def test_mods_files_and_friends_offer_only_what_they_may_do(hub_env):
    hub, c = hub_env
    owner_ready(hub, c)
    for who, caps in {"looker": SEES + ["mods.view"], "reader": SEES + ["files.read"], "writer": SEES + ["files.read", "files.write"],
                      "sharer": SEES + ["friends.share"]}.items():
        invite(hub, c, who, {"alpha": sorted(caps)})
    d = hub.get("alpha")
    (d.m.server_dir / "config").mkdir(exist_ok=True)
    (d.m.server_dir / "config" / "goodmod.toml").write_text("a = 1\n", encoding="utf-8")
    assert c.post("/api/servers/alpha/modsets/save", {"name": "Mine"})[0] == 200
    c.post("/api/servers/alpha/client", {"enabled": True})
    out = look(c.base, "mods:looker", "mods:reader", "mods:writer", "friends:sharer")
    looker = out["mods:looker"]
    assert looker["cards"] == ["Mods on this server", "Saved mod lists"], looker
    assert not {"Switch to it", "✕", "Save the current mods", "Load a list from a file…"} & set(looker["buttons"])
    assert looker["drawer"] and not {"Remove", "Change version", "Switch off"} & set(looker["drawer"])
    assert looker["test"] and "Start a test boot" not in looker["test"]
    for who in ("reader", "writer"):
        assert "Mods" in out["mods:" + who]["menu"] and out["mods:" + who]["cards"] == ["Mod config files"], out["mods:" + who]
    assert out["mods:reader"]["editor"] == {"read_only": True, "buttons": ["Close"]}
    assert not out["mods:writer"]["editor"]["read_only"] and "Save" in out["mods:writer"]["editor"]["buttons"]
    assert (d.m.server_dir / "config" / "goodmod.toml").read_text(encoding="utf-8").startswith("b = 2")
    sharer = out["friends:sharer"]
    assert not any("public IP" in b or "Discord" in b for b in sharer["buttons"]) and "New links" in sharer["buttons"]
    assert any("Links work for" in x for x in sharer["greyed"]) and any("Memory for friends" in x for x in sharer["greyed"])


def test_the_owners_setup_offers_someone_else_no_worlds_or_uploads(setup):
    """... and they finish it on that page, with the world the owner chose."""
    _setting_up(setup, world=setup.upload())
    r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_rights.cjs")), setup.c.base, setup.sid, PERSON_PASSWORD, STRONG],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    out = json.loads(r.stdout)
    assert out["owner"] == {"world": ["open"], "files": ["open"], "other": ["open"], "fresh": ["open"], "chosen": 1, "folder": 1}
    why = ["Only the owner can pick a world or upload files here"]
    assert out["Robin"] == {"world": why, "files": why, "other": [], "fresh": ["open"], "chosen": 1, "folder": 0, "status": 200}
    assert setup.wait()["ok"] and setup.level() == WORLD
