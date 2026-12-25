"""A friend's own shaders, resource packs and mods, and what happens when the server updates."""

import json

from craft_conductor import friendextras, join, joinui
from craft_conductor.mods.modrinth import API

from test_friends import pack
from test_web import Client, wait_for


def publish(modrinth):
    modrinth.project("SOD", "sodium", "Sodium", server_side="unsupported")
    modrinth.version("SOD", "0.6", ["1.21.1", "1.21.2"])
    modrinth.project("IRI", "iris", "Iris", server_side="unsupported")
    modrinth.version("IRI", "1.8", ["1.21.1", "1.21.2"], deps=["SOD"])
    modrinth.project("MAP", "minimap", "Mini Map", server_side="unsupported")
    modrinth.version("MAP", "2.0", ["1.21.1"])
    modrinth.project("FAN", "faithful", "Faithful")
    modrinth.version("FAN", "1.0", ["1.21.1"], loaders=("minecraft",), filename="Faithful.zip")
    modrinth.project("BSL", "bsl", "BSL Shaders")
    modrinth.version("BSL", "8.2", ["1.21.1", "1.21.2"], loaders=("iris", "optifine"), filename="BSL.zip")


def test_extras_resolve_with_what_they_need(tmp_path, http, modrinth):
    publish(modrinth)
    store = friendextras.Store(tmp_path, "Weekend Server")
    for kind, pid, name in (("shader", "BSL", "BSL Shaders"), ("resourcepack", "FAN", "Faithful"), ("mod", "MAP", "Mini Map")):
        store.add(kind, pid, pid.lower(), name)
    entries, problems = friendextras.resolve(http, store.load(), pack(), set())
    assert problems == []
    got = {e["name"]: (e["folder"], e.get("needed_by")) for e in entries}
    assert got == {"BSL Shaders": ("shaderpacks", None), "Faithful": ("resourcepacks", None), "Mini Map": ("mods", None),
                   "Iris": ("mods", "your shaders"), "Sodium": ("mods", "Iris")}

    # Into the game: files in their folders, the pack and the shader switched on.
    game = tmp_path / "game"
    j = join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http, say=lambda s: None)
    j.sync_mods(pack(mods=entries), game)
    assert (game / "shaderpacks" / "BSL.zip").is_file() and (game / "resourcepacks" / "Faithful.zip").is_file()
    assert (game / "mods" / "MAP-2.0.jar").is_file()
    assert 'resourcePacks:["vanilla","file/Faithful.zip"]' in (game / "options.txt").read_text()
    iris = (game / "config" / "iris.properties").read_text()
    assert "shaderPack=BSL.zip" in iris and "enableShaders=true" in iris

    # Removing an extra removes its file next time.
    store.remove("FAN")
    entries, _ = friendextras.resolve(http, store.load(), pack(), set())
    j.sync_mods(pack(mods=entries), game)
    assert not (game / "resourcepacks" / "Faithful.zip").exists()
    assert "file/Faithful.zip" not in (game / "options.txt").read_text()



def test_extras_added_at_the_same_time_are_all_kept(tmp_path):
    """Each click on the friend's page makes its own Store: two at once (or one while setup checks
    Modrinth) must not undo each other."""
    import threading
    ids = [f"P{n:02d}" for n in range(12)]
    go = threading.Barrier(len(ids))

    def add(pid):
        go.wait()
        friendextras.Store(tmp_path, "Weekend Server").add("resourcepack", pid, pid.lower(), pid)
    threads = [threading.Thread(target=add, args=(pid,)) for pid in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert sorted(i["id"] for i in friendextras.Store(tmp_path, "Weekend Server").load()["items"]) == ids


def test_the_server_moves_to_a_new_minecraft(tmp_path, http, modrinth):
    publish(modrinth)
    store = friendextras.Store(tmp_path, "Weekend Server")
    store.add("resourcepack", "FAN", "faithful", "Faithful")
    store.add("mod", "MAP", "minimap", "Mini Map")
    data = store.load()
    entries, problems = friendextras.resolve(http, data, pack(), set())
    store.save({**data, "minecraft": "1.21.1"})  # installed once, remembering the files
    new = pack(minecraft="1.21.2")
    entries, problems = friendextras.resolve(http, store.load(), new, set())
    changes = friendextras.changes_for(store.load(), new, problems)
    assert {(c["name"], c["action"]) for c in changes} == {("Faithful", "switched off"), ("Mini Map", "removed")}
    data, notes = friendextras.apply_changes(store, new, problems)
    assert [i["name"] for i in data["items"]] == ["Faithful"] and data["items"][0]["enabled"] is False
    assert any("switched off" in n for n in notes) and any("removed" in n for n in notes)
    entries, _ = friendextras.resolve(http, data, new, set())
    kept = next(e for e in entries if e["name"] == "Faithful")
    assert kept["enabled"] is False and kept["filename"] == "Faithful.zip"  # the old file, switched off


def test_friend_page_extras(tmp_path, http, modrinth):
    publish(modrinth)
    http.json[f"{API}/search"] = {"hits": [{"project_id": "BSL", "slug": "bsl", "title": "BSL Shaders", "description": "", "downloads": 1}]}
    http.json["https://mc.example.com:8766/join/" + "C" * 24 + "/pack.json"] = pack(name="Weekend Server", minecraft="1.21.2")
    ui = joinui.JoinUI(join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                       prism_dir=tmp_path / "prism", out_dir=tmp_path)
    (tmp_path / "prism" / "instances").mkdir(parents=True)
    url = ui.start()
    try:
        c = Client(url.rstrip("/"))
        c.get("/api/info")
        assert c.get("/api/extras")[1]["kinds"] == {"shader": True, "resourcepack": True, "mod": True}
        assert c.get("/api/extras/search?kind=shader&q=bsl")[1]["results"][0]["name"] == "BSL Shaders"
        assert c.get("/api/extras/search?kind=nope")[0] == 400
        # Sorting and categories, and the details pane (like craft-conductor's mod browser).
        seen, orig = [], http.get_json
        http.get_json = lambda u, params=None, headers=None: seen.append(params) or orig(u, params, headers)
        assert c.get("/api/extras/search?kind=shader&sort=downloads&category=realistic")[0] == 200
        http.get_json = orig
        assert seen[-1]["index"] == "downloads" and ["categories:realistic"] in json.loads(seen[-1]["facets"])
        assert c.get("/api/extras/search?kind=shader&sort=random")[0] == 400
        assert c.get("/api/extras/search?kind=shader&category=../x")[0] == 400
        details = c.get("/api/extras/project?id=BSL")[1]
        assert details["name"] == "BSL Shaders" and details["body_format"] == "markdown"
        assert c.get("/api/extras/project?id=../x")[0] == 400
        http.json[f"{API}/tag/category"] = [{"name": "realistic", "project_type": "shader", "header": "categories"},
                                            {"name": "magic", "project_type": "mod", "header": "categories"}]
        assert c.get("/api/extras/categories?kind=shader")[1]["categories"] == [{"id": "realistic", "name": "Realistic"}]
        # Thumbnails come from Modrinth's servers.
        status, _, headers = c.get("/rich.js")
        assert status == 200 and "img-src 'self' https: data:" in headers["Content-Security-Policy"]
        r = c.post("/api/extras/add", {"kind": "shader", "id": "BSL", "slug": "bsl", "name": "BSL Shaders"})[1]
        assert {a["name"] for a in r["adds"]} == {"Iris", "Sodium"}
        # remembered, so the page can list them under what needs them
        assert {(d["name"], d["needed_by"]) for d in c.get("/api/extras")[1]["deps"]} == {("Iris", "your shaders"), ("Sodium", "Iris")}
        # before adding a mod: what it brings along
        assert [x["name"] for x in c.get("/api/extras/requires?id=iris")[1]["companions"]] == ["Sodium"]
        assert c.post("/api/extras/add", {"kind": "mod", "id": "MAP", "slug": "minimap", "name": "Mini Map"})[0] == 200
        # Mini Map has no build for 1.21.2: ask first.
        status, body, _ = c.post("/api/setup", {"launchers": ["prism"]})
        assert status == 409 and [x["name"] for x in body["changes"]] == ["Mini Map"]
        assert c.post("/api/setup", {"launchers": ["prism"], "accept_changes": True})[0] == 200
        wait_for(lambda: not ui.running and ui.results, timeout=20)
        game = tmp_path / "prism" / "instances" / "craft-conductor-weekend-server" / ".minecraft"
        assert (game / "shaderpacks" / "BSL.zip").is_file() and (game / "mods" / "IRI-1.8.jar").is_file()
        assert [i["name"] for i in c.get("/api/extras")[1]["items"]] == ["BSL Shaders"]
        saved = json.loads((tmp_path / ".minecraft" / "craft-conductor" / "extras" / "weekend-server.json").read_text())
        assert saved["minecraft"] == "1.21.2"
    finally:
        ui.stop()


def zoom(modrinth, helper_loaders, helper_minecraft):
    """Zoomify: one file for Fabric and NeoForge, so Modrinth lists what it needs on both."""
    modrinth.project("ZOO", "zoomify", "Zoomify", server_side="unsupported")
    modrinth.version("ZOO", "2.17", ["1.21.1"], deps=["KLF", "YAC"], loaders=("fabric", "neoforge"))
    modrinth.project("KLF", "klf", "KotlinLangForge", loaders=helper_loaders)
    modrinth.version("KLF", "9.0", [helper_minecraft], loaders=helper_loaders)
    modrinth.project("YAC", "yacl", "YACL", loaders=("fabric", "neoforge"))
    modrinth.version("YAC", "3.0", ["1.21.1"], loaders=("fabric", "neoforge"))


def test_what_only_another_loader_needs_isnt_asked_for(tmp_path, http, modrinth):
    """#664: KotlinLangForge has no Fabric build, and Zoomify doesn't need it there: setup stopped for it."""
    zoom(modrinth, ("forge", "neoforge"), "1.21.1")
    store = friendextras.Store(tmp_path, "Weekend Server")
    store.add("mod", "ZOO", "zoomify", "Zoomify")
    entries, problems = friendextras.resolve(http, store.load(), pack(), set())
    assert problems == [] and [e["name"] for e in entries] == ["Zoomify", "YACL"]
    entries, problems = friendextras.resolve(http, store.load(), pack(loader="neoforge"), set())
    assert problems == [] and [e["name"] for e in entries] == ["Zoomify", "KotlinLangForge", "YACL"]


def test_another_loaders_mod_listed_by_mistake_costs_nothing(tmp_path, http, modrinth):
    """Some files for one loader list another loader's library too (Dynamic Crosshair's for NeoForge: Fabric API)."""
    modrinth.project("DYN", "dynamiccrosshair", "Dynamic Crosshair", server_side="unsupported", loaders=("fabric", "neoforge"))
    modrinth.version("DYN", "9.0", ["1.21.1"], deps=["FAB"], loaders=("neoforge",))
    modrinth.project("FAB", "fabric-api", "Fabric API", loaders=("fabric",))
    modrinth.version("FAB", "0.1", ["1.21.1"])
    store = friendextras.Store(tmp_path, "Weekend Server")
    store.add("mod", "DYN", "dynamiccrosshair", "Dynamic Crosshair")
    entries, problems = friendextras.resolve(http, store.load(), pack(loader="neoforge"), set())
    assert problems == [] and [e["name"] for e in entries] == ["Dynamic Crosshair"]


def test_a_mod_isnt_installed_without_the_one_it_needs(tmp_path, http, modrinth):
    """#665: Continue left out only the mod that was needed, which the friend never picked, and Minecraft can refuse to
    start then. The mod that needs it goes, with what only that one brought along; the others stay."""
    publish(modrinth)
    zoom(modrinth, ("fabric", "neoforge"), "1.20.1")
    modrinth.project("TOP", "topper", "Topper", server_side="unsupported")
    modrinth.version("TOP", "1.0", ["1.21.1"], deps=["ZOO"])
    store = friendextras.Store(tmp_path, "Weekend Server")
    for pid, name in (("TOP", "Topper"), ("ZOO", "Zoomify"), ("MAP", "Mini Map")):
        store.add("mod", pid, name.lower(), name)
    entries, problems = friendextras.resolve(http, store.load(), pack(), set())
    why = "KotlinLangForge has no fabric build for 1.21.1 (needed by Zoomify)"
    assert [(c["name"], c["action"], c["reason"]) for c in friendextras.changes_for(store.load(), pack(), problems)] == [
        ("Zoomify", "removed", why), ("Topper", "removed", why)]
    assert [e["name"] for e in entries] == ["Mini Map"]
    data, notes = friendextras.apply_changes(store, pack(), problems)
    assert [i["name"] for i in data["items"]] == ["Mini Map"]
    assert notes == [f"{name} was removed: it needs KotlinLangForge, which has no build for Minecraft 1.21.1 yet"
                     for name in ("Topper", "Zoomify")]
    entries, problems = friendextras.resolve(http, data, pack(), set())
    assert [e["name"] for e in entries] == ["Mini Map"] and problems == []


def test_a_mod_stays_when_what_it_needs_couldnt_be_looked_up(tmp_path, http, modrinth):
    """Modrinth not answering for a moment says nothing about builds: the friend's mod isn't taken off their list."""
    from craft_conductor.http import HttpError
    zoom(modrinth, ("fabric",), "1.21.1")
    http.json[f"{API}/project/KLF"] = HttpError(f"{API}/project/KLF", None, "timed out")
    store = friendextras.Store(tmp_path, "Weekend Server")
    store.add("mod", "ZOO", "zoomify", "Zoomify")
    entries, problems = friendextras.resolve(http, store.load(), pack(), set())
    assert [p["id"] for p in problems] == ["KLF"] and "Zoomify" in [e["name"] for e in entries]
    assert [i["name"] for i in friendextras.apply_changes(store, pack(), problems)[0]["items"]] == ["Zoomify"]


def test_only_a_server_that_moved_is_said_to_have_moved(tmp_path, http, modrinth):
    """#665: at a first setup the window said "The server now runs Minecraft ..." too."""
    publish(modrinth)
    http.json["https://mc.example.com:8766/join/" + "C" * 24 + "/pack.json"] = pack(name="Weekend Server", minecraft="1.21.2")
    ui = joinui.JoinUI(join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                       prism_dir=tmp_path / "prism", out_dir=tmp_path)
    url = ui.start()
    try:
        c = Client(url.rstrip("/"))
        c.get("/api/info")
        c.post("/api/extras/add", {"kind": "mod", "id": "MAP", "slug": "minimap", "name": "Mini Map"})
        for before, moved in ((None, False), ("1.21.2", False), ("1.21.1", True)):
            ui.store().change(lambda d: d.update(minecraft=before))
            status, body, _ = c.post("/api/setup", {"launchers": ["prism"]})
            assert status == 409 and body["moved"] is moved, before
    finally:
        ui.stop()
