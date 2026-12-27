"""What each right is for (access.py), and what the pages offer someone who has it (#729, #730)."""

import json
import re

import pytest

from craft_conductor import access, world
from test_access import owner_ready
from test_remote import invite
from test_setup_again import OTHER, WORLD, setup  # noqa: F401 (a fixture)
from test_world import level_dat, singleplayer, zip_bytes


def test_no_invited_person_can_pick_another_world(hub_env, tmp_path, monkeypatch):
    """"Replace the world" takes a world from this computer's single-player games or an upload, and both
    lists are the owner's. So the card is only on the owner's page, and no right promises it (#730)."""
    hub, c = hub_env
    owner_ready(hub, c)
    sources = singleplayer(tmp_path)
    monkeypatch.setattr(world, "_launcher_saves", lambda: sources)
    everything = sorted(c for c in access.CAPS if c != access.OWNER)
    person, _ = invite(hub, c, "Robin", {"alpha": everything})
    replace = "/api/servers/alpha/world/replace"
    sd = hub.get("alpha").m.server_dir
    for name in ("world", "other"):
        (sd / name).mkdir(exist_ok=True)
        (sd / name / "level.dat").write_bytes(level_dat(name=name))
    before = (sd / "world" / "level.dat").read_bytes()
    # A single-player world, an upload: they can't see the one, nor send the other, nor use one that's there.
    assert person.get("/api/hub/saves")[0] == 403
    up = zip_bytes({"New/level.dat": level_dat(name="New")})
    assert person.call("POST", "/api/hub/stage?filename=new.zip", raw=up)[0] == 403
    save = "save:" + c.get("/api/hub/saves")[1]["worlds"][0]["id"]
    staged = c.call("POST", "/api/hub/stage?filename=new.zip", raw=up)[1]["id"]
    for choice in (save, staged):
        assert person.post(replace, {"world": choice})[0] == 403, choice
    # A world in the server's own folder, in its backups, or anywhere else: no such way, for anyone.
    for choice in ("other", "world", "../other", str(sd / "other"), "save:other", "backup:x", "x.zip", "", "0" * 16, "save:" + "0" * 16):
        assert person.post(replace, {"world": choice})[0] == 403, choice
        assert c.post(replace, {"world": choice})[0] in (400, 404), choice
    assert hub.get("alpha").last_job is None or hub.get("alpha").last_job["name"] != "replace world"
    assert (sd / "world" / "level.dat").read_bytes() == before


def _setting_up(setup, **first):
    """The owner's setup of a server failed, and somebody invited may finish it."""
    owner_ready(setup.hub, setup.c)
    setup.first_try(**first)
    person, _ = invite(setup.hub, setup.c, "Robin", {setup.sid: sorted(c for c in access.CAPS if c != access.OWNER)})
    owner, setup.c = setup.c, person   # (again() is the invited person's from here)
    return owner


@pytest.mark.parametrize("what", ["save", "upload", "the same again", "local_mods", "client_local", "manual_files"])
def test_only_the_owner_picks_worlds_and_uploads_for_a_setup(setup, tmp_path, monkeypatch, what):
    sources = singleplayer(tmp_path)
    monkeypatch.setattr(world, "_launcher_saves", lambda: sources)
    chosen = setup.upload()
    owner = _setting_up(setup, world=chosen)
    if what == "save":
        body = {"world": "save:" + owner.get("/api/hub/saves")[1]["worlds"][0]["id"]}
    elif what == "the same again":
        body = {"world": chosen, "replace_world": True}
    else:
        name, data = ("new.zip", zip_bytes({"level.dat": OTHER})) if what == "upload" else ("mine-1.0.jar", b"PK")
        up = owner.call("POST", f"/api/hub/stage?filename={name}", raw=data)[1]["id"]
        body = {"world": up} if what == "upload" else {"world": chosen, what: [up]}
        assert setup.c.call("POST", f"/api/hub/stage?filename={name}", raw=data)[0] == 403   # (they can't send their own)
    assert setup.again(**body)[0] == 403
    assert setup.hub.get(setup.sid).job is None and setup.hub.get(setup.sid).setup_pending
    assert not list(setup.server.rglob("mine-1.0.jar"))


@pytest.mark.parametrize("source", ["save", "upload"])
@pytest.mark.parametrize("down", [True, "late"])
def test_an_invited_person_can_finish_the_owners_setup(setup, tmp_path, monkeypatch, source, down):
    """... with the world that the owner chose, brought in by the first try ("late") or not yet."""
    sources = singleplayer(tmp_path)
    monkeypatch.setattr(world, "_launcher_saves", lambda: sources)
    if source == "save":
        (sources[0][1] / "Old" / "level.dat").write_bytes(WORLD)
    chosen = setup.upload() if source == "upload" else "save:" + world.list_saves(sources)[0]["id"]
    _setting_up(setup, down=down, world=chosen)
    assert setup.current()["world"]["world"] == chosen    # (what the setup page sends again)
    s, r = setup.again(world=chosen, replace_world=False)[:2]
    assert s == 200, r
    assert setup.wait()["ok"], setup.hub.get(setup.sid).last_job
    assert setup.level() == WORLD


@pytest.mark.parametrize("who", ["Robin", "the owner"])
def test_taking_a_server_off_the_list_tells_only_the_owner_its_folder(hub_env, who):
    hub, c = hub_env
    owner_ready(hub, c)
    person, _ = invite(hub, c, "Robin", {"alpha": ["server.delete", "status.view"]})
    root = hub.get("alpha").m.config.root
    status, r = (person if who == "Robin" else c).post("/api/hub/delete", {"id": "alpha", "delete_files": False})[:2]
    assert status == 200 and root.is_dir() and hub.get("alpha") is None
    assert r["message"] == ("removed from the list; its files stay where they are" if who == "Robin" else f"removed from the list; its files are still in {root}")


def _js_map(name):
    """A map of needs in app-sign-in.js (written as JSON, so that it can be read here)."""
    from webui_sources import WEBUI
    text = (WEBUI / "app-sign-in.js").read_text(encoding="utf-8")
    return json.loads("{" + re.search(rf"const {name} = {{(.*?)\n}};", text, re.S)[1] + "}")


def test_the_pages_know_what_each_setting_and_fix_needs():
    """What the pages grey out or leave out is what the server would refuse (#729)."""
    as_lists = lambda needs: {k: list(v) if isinstance(v, tuple) else v for k, v in needs.items()}  # noqa: E731
    settings = {k: v for k, v in as_lists(access.SETTING_NEEDS).items() if access.OWNER not in v and v}
    assert _js_map("SETTING_NEEDS") == settings   # (one that isn't there is the owner's, for the page)
    assert _js_map("PROPERTY_NEEDS") == as_lists(access.PROPERTY_NEEDS)
    assert _js_map("PROBLEM_NEEDS") == access.PROBLEM_NEEDS


def test_a_rights_words_say_what_else_it_needs():
    """A schedule and some server.properties settings need two rights: each one's words say so (#730)."""
    label = lambda cap: access.CAPS[cap][1]  # noqa: E731
    for key, needs in access.SETTING_NEEDS.items():
        if len(needs) == 2 and needs[1] == "server.power":
            assert "with everyday settings, also schedule" in label("server.power"), key
    assert "with making backups" in label("settings.safe")
    for cap in ("players.op", "backups.restore"):
        assert "with everyday settings" in label(cap)
    assert "replace the world" not in label("backups.restore").lower()
