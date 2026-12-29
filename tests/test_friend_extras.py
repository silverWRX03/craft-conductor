"""A friend's own shaders, resource packs and mods, and what happens when the server updates."""

import json
import threading
import zipfile

import pytest

from craft_conductor import friendextras, join, joinui
from craft_conductor.http import HashMismatch, HttpError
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
    store.keep_files(data)  # (as setting up does)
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


def the_game_has_on(options, fits, fabric, starts=1):
    """The packs that are on once Minecraft has started (``starts`` times), by its own rules (Options.loadSelectedResourcePacks,
    and with Fabric API DefaultResourcePackStorage.process): ``fits`` says whether it finds that Faithful.zip fits it."""
    lists = {k: json.loads(v) for k, _, v in (line.partition(":") for line in options.read_text().splitlines()) if k.endswith("esourcePacks")}
    marked, named = lists.get("incompatibleResourcePacks", []), lists["resourcePacks"]
    for _ in range(starts):
        on = []
        for name in (named := list(dict.fromkeys(named)) if fabric else named)[:]:
            pack = name if name == "vanilla" or name.startswith("file/") else f"file/{name}"
            ok = fits or pack != "file/Faithful.zip"
            if not ok and name not in marked:
                named.remove(name)  # ("Removed resource pack ... from options because it is no longer compatible")
            elif ok and name in marked:
                marked.remove(name)  # ("... from incompatibility list because it's now compatible")
            elif pack not in on:
                on.append(pack)
    return on


@pytest.mark.parametrize("noted", [True, False], ids=["", "a list of an older version"])
@pytest.mark.parametrize("kind, pid, file", [("resourcepack", "FAN", "resourcepacks/Faithful.zip"), ("shader", "BSL", "shaderpacks/BSL.zip")])
def test_a_pack_without_a_build_stays_and_is_asked_about_once(tmp_path, http, modrinth, kind, pid, file, noted):
    """Through the page: Update deleted it, asked again each time, and switching it on did nothing (#767)."""
    publish(modrinth)
    where = "https://mc.example.com:8766/join/" + "C" * 24 + "/pack.json"
    game = tmp_path / "prism" / "instances" / "craft-conductor-weekend-server" / ".minecraft"
    (tmp_path / "prism" / "instances").mkdir(parents=True)

    def update(minecraft, accept=False):
        """What's asked, by a fresh window: [(name, what happens to it)]."""
        http.json[where] = pack(name="Weekend Server", minecraft=minecraft)
        ui = joinui.JoinUI(join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                           prism_dir=tmp_path / "prism", out_dir=tmp_path)
        ui.load_pack()
        try:
            ui.setup(["prism"], accept_changes=accept)
        except joinui.ExtrasChanges as e:
            return [(c["name"], c["action"]) for c in e.changes]
        wait_for(lambda: not ui.running and ui.results, timeout=20)
        assert ui.results[0]["ok"], ui.results
        return []

    def is_on():
        if kind == "resourcepack":
            return "file/Faithful.zip" in (game / "options.txt").read_text().partition("resourcePacks:")[2].splitlines()[0]
        return "enableShaders=true" in (game / "config" / "iris.properties").read_text()
    store = friendextras.Store(tmp_path / ".minecraft", "Weekend Server")
    store.add(kind, pid, pid.lower(), pid)
    assert update("1.21.1") == [] and is_on()
    if not noted:
        store.change(lambda d: [i.pop("file") for i in d["items"]])
    for m in ("SOD", "IRI"):  # (what a shader needs is there for all of them)
        for v in modrinth.versions[m]:
            v["game_versions"] += ["1.21.3", "1.21.4"]
    assert [a for _, a in update("1.21.3")] == ["switched off"]
    assert (game / file).is_file() and is_on()  # (nothing yet: they were only asked)
    assert update("1.21.3", accept=True) == []
    assert (game / file).is_file() and not is_on()
    assert update("1.21.3") == [] and (game / file).is_file() and not is_on()  # (asked once)
    store.set_enabled(pid, True, "1.21.3")
    for _ in range(2):
        assert update("1.21.3") == [] and (game / file).is_file() and is_on()
        if kind == "resourcepack":  # (whether it fits or not: the game knows, #834)
            assert [the_game_has_on(game / "options.txt", fits, fabric, starts) for fits in (False, True) for fabric in (False, True)
                    for starts in (1, 2)] == [["vanilla", "file/Faithful.zip"]] * 8
    if kind == "resourcepack":  # (the game drops one made for another Minecraft from its list otherwise)
        assert 'incompatibleResourcePacks:["file/Faithful.zip"]' in (game / "options.txt").read_text()
    # Another new Minecraft is another question; and a build for it later comes as usual.
    assert [a for _, a in update("1.21.4")] == ["switched off"]
    assert update("1.21.4", accept=True) == [] and (game / file).is_file() and not is_on()
    modrinth.version(pid, "9.0", ["1.21.4"], loaders=("minecraft",) if kind == "resourcepack" else ("iris",), filename="New.zip")
    assert update("1.21.4") == [] and not (game / file).exists() and (game / file).with_name("New.zip").is_file()
    assert "incompatibleResourcePacks:[\"" not in ((game / "options.txt").read_text() if (game / "options.txt").exists() else "")


def test_a_pack_that_left_modrinth_stays_too(tmp_path, http, modrinth):
    publish(modrinth)
    store = friendextras.Store(tmp_path, "Weekend Server")
    store.add("resourcepack", "FAN", "faithful", "Faithful")
    data = store.load()
    friendextras.resolve(http, data, pack(), set())
    store.keep_files(data)
    http.json[f"{API}/project/FAN"] = HttpError(f"{API}/project/FAN", 404, "not found")
    entries, problems = friendextras.resolve(http, store.load(), pack(), set())
    assert [p["id"] for p in problems] == ["FAN"]
    data, _ = friendextras.apply_changes(store, pack(), problems)
    entries, problems = friendextras.resolve(http, data, pack(), set())
    assert problems == [] and [(e["filename"], e["enabled"]) for e in entries] == [("Faithful.zip", False)]


GONE, BUSY = (404, "HTTP 404"), (None, "timed out")


@pytest.mark.parametrize("launcher", ["prism", "minecraft", "modrinth", "curseforge"])
@pytest.mark.parametrize("why", ["left Modrinth", "no build"])
@pytest.mark.parametrize("on, error", [(False, GONE), (True, GONE), (False, BUSY), (True, "another file")])
@pytest.mark.parametrize("kind, pid, file", [("resourcepack", "FAN", "resourcepacks/Faithful.zip"), ("shader", "BSL", "shaderpacks/BSL.zip")])
def test_a_pack_whose_file_cant_be_had_never_ends_an_update(tmp_path, http, modrinth, monkeypatch, launcher, why, on, error, kind, pid, file):
    """Its file isn't in this launcher yet, and can't be downloaded any more: the rest goes in without it (#767)."""
    publish(modrinth)
    store, said = friendextras.Store(tmp_path, "Weekend Server"), []
    store.add(kind, pid, pid.lower(), "My Pack")
    data = store.load()
    entries, _ = friendextras.resolve(http, data, pack(), set())
    store.keep_files(data)
    url = next(e["url"] for e in entries if e["project"] == f"modrinth:{pid}")
    if why == "left Modrinth":
        http.json[f"{API}/project/{pid}"] = HttpError(f"{API}/project/{pid}", 404, "not found")
    else:
        for v in modrinth.versions[pid]:
            v["game_versions"] = ["1.20.1"]
    store.set_enabled(pid, on, "1.21.1")
    entries, problems = friendextras.resolve(http, store.load(), pack(), set())
    assert problems == [] and [e["enabled"] for e in entries if e.get("unfit")] == [on]
    get = http.download

    def download(u, dest, **more):
        if u != url or error is None:
            return get(u, dest, **more)
        if error == "another file":
            raise HashMismatch(f"sha1 mismatch for {u}")
        raise HttpError(u, *error)
    monkeypatch.setattr(http, "download", download)
    mine = {"name": "Mini Map", "filename": "MAP-2.0.jar", "url": modrinth.versions["MAP"][0]["files"][0]["url"], "folder": "mods"}
    (tmp_path / "mc").mkdir()
    (tmp_path / "mc" / "launcher_profiles.json").write_text('{"profiles": {}}')
    (tmp_path / "prism" / "instances").mkdir(parents=True)

    def update() -> tuple[set, str]:
        """The files the game gets, and its settings."""
        j = join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http, say=said.append)
        p = pack(name="Srv", loader="vanilla", loader_version=None, mods=[*entries, mine])
        [r] = j.run_targets(p, [launcher], open_after=False, prism_dir=tmp_path / "prism", out_dir=tmp_path)
        assert r["ok"], r["message"]
        settings = ("options.txt", "config/iris.properties")
        if launcher in ("prism", "minecraft"):
            top = tmp_path / ("prism/instances/craft-conductor-srv/.minecraft" if launcher == "prism" else "mc/craft-conductor/srv")
            return ({x.relative_to(top).as_posix() for x in top.rglob("*") if x.is_file()},
                    "".join((top / s).read_text() for s in settings if (top / s).exists()))
        with zipfile.ZipFile(r["where"]) as z:
            names = {n.removeprefix("overrides/") for n in z.namelist()}
            index = z.read("modrinth.index.json" if launcher == "modrinth" else "manifest.json").decode()
            assert error is None or file.rpartition("/")[2] not in index
            return names | {f["path"] for f in json.loads(index)["files"]}, "".join(z.read(f"overrides/{s}").decode() for s in settings if s in names)
    for _ in range(2):
        there, settings = update()
        assert file not in there and "mods/MAP-2.0.jar" in there and file.rpartition("/")[2] not in settings
    assert any("you get the rest" in x for x in said) and not any("://" in x for x in said)
    assert [i["id"] for i in store.load()["items"]] == [pid]
    error = None  # (it's there again)
    assert file in update()[0]


@pytest.mark.parametrize("on", [True, False])
def test_a_kept_pack_that_is_another_file_now_stays(tmp_path, http, on):
    """Changed by the friend, or damaged; and the one it was can't be had."""
    game = tmp_path / "game"
    (game / "resourcepacks").mkdir(parents=True)
    (game / "resourcepacks" / "Faithful.zip").write_text("mine")
    j = join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http, say=lambda s: None)
    entry = {"name": "Faithful", "filename": "Faithful.zip", "url": "https://cdn.modrinth.com/data/FAN/versions/1/Faithful.zip", "sha1": "a" * 40,
             "folder": "resourcepacks", "extra": True, "unfit": True, "enabled": on}
    http.download = lambda url, *a, **k: (_ for _ in ()).throw(HttpError(url, 404, "HTTP 404"))
    j.sync_mods(pack(mods=[entry]), game)
    assert (game / "resourcepacks" / "Faithful.zip").read_text() == "mine"
    assert ("file/Faithful.zip" in (game / "options.txt").read_text()) == on
    del entry["unfit"]
    with pytest.raises(HttpError):  # (one that does fit still ends it)
        j.sync_mods(pack(mods=[entry]), game)


def test_another_pack_with_the_name_of_one_that_is_left_out_stays(tmp_path, http):
    """Say one that left Modrinth, and came back there as a new project."""
    game, bad = tmp_path / "game", "https://cdn.modrinth.com/data/FAN/versions/1/Faithful.zip"
    j = join.Joiner(join.Invite("mc.example.com", 1, "A" * 24, "F" * 43), mc_dir=tmp_path / "mc", http=http, say=lambda s: None)

    def download(url, dest, **_):
        if url == bad:
            raise HttpError(url, 404, "HTTP 404")
        dest.write_text("new")
    http.download = download
    entry = {"name": "Faithful", "filename": "Faithful.zip", "folder": "resourcepacks", "extra": True}
    for _ in range(2):
        j.sync_mods(pack(mods=[{**entry, "url": bad, "sha1": "a" * 40, "unfit": True, "enabled": False},
                               {**entry, "url": bad.replace("FAN", "NEW"), "enabled": True}]), game)
        assert (game / "resourcepacks" / "Faithful.zip").read_text() == "new"
        assert "file/Faithful.zip" in (game / "options.txt").read_text()


@pytest.mark.parametrize("odd", ["null", "5", '"x"', "{}", "[oops"])
@pytest.mark.parametrize("key", ["resourcePacks", "incompatibleResourcePacks"])
def test_an_odd_list_in_the_games_settings_counts_as_none(tmp_path, key, odd):
    (tmp_path / "options.txt").write_text(f"a:1\n{key}:{odd}\nb:2\n")
    friendextras.enable_packs(tmp_path, [{"folder": "resourcepacks", "filename": "F.zip", "enabled": True, "unfit": True}])
    lines = (tmp_path / "options.txt").read_text().splitlines()
    assert sorted(lines) == ["a:1", "b:2", 'incompatibleResourcePacks:["file/F.zip"]', 'resourcePacks:["vanilla","F.zip","file/F.zip"]']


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


def test_another_page_while_the_extras_are_looked_up_ends_that_setup(tmp_path, http, monkeypatch):
    """The friend went back to the list, and maybe on to another server: that one got the first one's name and extras (#793)."""
    ui = joinui.JoinUI(join.Invite("one.example.com", 8766, "G" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http)
    http.json[f"{ui.invite.url}/pack.json"] = pack(name="Alpha")
    ui.load_pack()
    ui.store().add("resourcepack", "FAN", "faithful", "Faithful")
    monkeypatch.setattr(joinui.JoinUI, "_resolve", lambda self, data: (self.back_to_list(), ([], []))[1])
    monkeypatch.setattr(join.Joiner, "run_targets", lambda *a, **k: pytest.fail("set up"))
    with pytest.raises(ValueError, match="Nothing was changed"):
        ui.setup(["prism"])
    assert not ui.running and ui.lines == []


def test_another_server_cant_be_opened_while_one_is_set_up(tmp_path, http, monkeypatch):
    """Picked in a second tab, it was remembered with the first one's name (#795)."""
    mc, began, go_on = tmp_path / ".minecraft", threading.Event(), threading.Event()
    one, two = (join.Invite(f"{x}.example.com", 8766, x[0].upper() * 24, "F" * 43) for x in ("alpha", "beta"))
    for x, name in ((one, "Alpha"), (two, "Beta")):
        http.json[f"{x.url}/pack.json"] = pack(name=name, server_id={"Alpha": "a", "Beta": "b"}[name] * 16)

    def targets(self, p, picked, **kw):
        began.set()
        assert go_on.wait(20)
        return [{"launcher": t, "label": t, "ok": True, "message": "ok"} for t in picked]
    monkeypatch.setattr(join.Joiner, "run_targets", targets)
    ui = joinui.JoinUI(one, mc_dir=mc, http=http)
    ui.load_pack()
    ui.setup(["prism"])
    assert began.wait(20)
    try:
        with pytest.raises(RuntimeError, match="already setting things up"):
            ui.use_invite(two.code)
        assert ui.invite is one and ui.pack["name"] == "Alpha"
        ui.invite, ui.pack = two, pack(name="Beta", server_id="b" * 16)  # (however the page got there, it's Alpha that's set up)
    finally:
        go_on.set()
    wait_for(lambda: not ui.running)
    assert [(x["name"], x["code"], x["server_id"]) for x in joinui.remembered(mc)] == [("Alpha", one.code, "a" * 16)]
    ui.use_invite(two.code)  # (once it's done, it opens)
    assert ui.pack["name"] == "Beta"
