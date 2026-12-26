"""CurseForge modpacks (curseforgepack.py), and mods downloaded by hand on the manual downloads panel."""

import hashlib
import io
import json
import threading
import zipfile

import pytest

from craft_conductor import config as configmod, curseforgepack, packupdate, setup as setupmod
from craft_conductor.modpack import ModpackError
from craft_conductor.mods import curseforge as cf

from test_web import login, running, wait_for  # noqa: F401  (running: the fixture)

PACK_URL = "https://edge.forgecdn.net/files/9000/1/big-pack-1.0.zip"
SERVER_URL = "https://edge.forgecdn.net/files/9000/2/big-pack-server-1.0.zip"


def _zip(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _sha1(data: bytes) -> list[dict]:
    return [{"value": hashlib.sha1(data).hexdigest(), "algo": 1}]


@pytest.fixture(autouse=True)
def fresh_cache():
    """The look-up of a pack's file goes on in the background (packfiles.note_soon): it's over before the caches are
    emptied, or it writes this test's pack into the next one's."""
    import threading
    from craft_conductor import handdownload, sides
    for cache in (curseforgepack._previews, handdownload._resolved, handdownload._wanted, sides._known):
        cache.clear()
    yield
    for thread in [t for t in threading.enumerate() if t.name == "pack-file"]:
        thread.join(30)
    for cache in (curseforgepack._previews, handdownload._resolved, handdownload._wanted, sides._known):
        cache.clear()


def serve_pack(http, *, server_pack=True, pack_download=True, overrides="overrides", manifest=None):
    """A CurseForge pack (project 500, file 9001): Sodium-like "Fancy Client" (players only), "Core
    Mod" (server too), a resource pack, and configs; with its server pack (file 9002) holding only Core Mod."""
    manifest = manifest or {
        "manifestType": "minecraftModpack", "manifestVersion": 1, "name": "Big Pack", "overrides": overrides,
        "minecraft": {"version": "1.20.1", "modLoaders": [{"id": "forge-47.2.0", "primary": True}]},
        "files": [{"projectID": 11, "fileID": 111, "required": True}, {"projectID": 22, "fileID": 222, "required": True},
                  {"projectID": 33, "fileID": 333, "required": True}]}
    pack = _zip({"manifest.json": json.dumps(manifest), f"{overrides}/config/core.toml": "speed = 2",
                 f"{overrides}/../../escape.txt": "no"})
    server = _zip({"Big Pack Server/mods/core-1.0.jar": b"core", "Big Pack Server/start.sh": "java -jar"})
    http.files[PACK_URL] = pack
    http.files[SERVER_URL] = server
    files = {
        9001: {"id": 9001, "modId": 500, "displayName": "Big Pack 1.0", "fileName": "big-pack-1.0.zip",
               "downloadUrl": PACK_URL if pack_download else None, "hashes": _sha1(pack),
               "serverPackFileId": 9002 if server_pack else None},
        111: {"id": 111, "modId": 11, "fileName": "core-1.0.jar", "displayName": "Core 1.0", "releaseType": 1,
              "downloadUrl": "https://edge.forgecdn.net/files/111/core-1.0.jar"},
        222: {"id": 222, "modId": 22, "fileName": "fancy-client-2.0.jar", "displayName": "Fancy 2.0", "releaseType": 2,
              "downloadUrl": None},
        333: {"id": 333, "modId": 33, "fileName": "shiny-textures.zip", "displayName": "Shiny", "releaseType": 1},
    }
    mods = {11: {"id": 11, "name": "Core Mod", "slug": "core-mod", "classId": 6},
            22: {"id": 22, "name": "Fancy Client", "slug": "fancy-client", "classId": 6, "allowModDistribution": False},
            33: {"id": 33, "name": "Shiny Textures", "slug": "shiny", "classId": 12}}
    http.posts[f"{cf.API}/mods/files"] = lambda body: {"data": [files[i] for i in body["fileIds"] if i in files]}
    http.posts[f"{cf.API}/mods"] = lambda body: {"data": [mods[i] for i in body["modIds"] if i in mods]}
    http.json[f"{cf.API}/mods/500"] = {"data": {"id": 500, "name": "Big Pack", "slug": "big-pack", "classId": 4471}}
    http.json[f"{cf.API}/mods/500/files/9002"] = {"data": {
        "id": 9002, "modId": 500, "fileName": "big-pack-server-1.0.zip", "isServerPack": True,
        "downloadUrl": SERVER_URL, "hashes": _sha1(server)}}


def test_a_curseforge_pack_sends_what_its_server_pack_leaves_out_to_friends(http):
    serve_pack(http)
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    assert (p["minecraft"], p["loader"], p["loader_version"], p["server_pack"], p["other"]) == ("1.20.1", "forge", "47.2.0", True, 1)
    by_name = {m["name"]: m for m in p["mods"]}
    assert set(by_name) == {"Core Mod", "Fancy Client"}  # (the resource pack isn't a mod)
    assert by_name["Core Mod"]["included_on_server"] and not by_name["Core Mod"]["for_friends"]
    assert by_name["Fancy Client"]["for_friends"] and not by_name["Fancy Client"]["included_on_server"]
    assert by_name["Fancy Client"]["manual"] and by_name["Fancy Client"]["url"] == f"{cf.WEBSITE}/fancy-client"
    assert (p["count"], p["client_only"]) == (1, 1)
    downloads = len(http.downloads)
    assert curseforgepack.preview(http, "key", "curseforge:9001") is p and len(http.downloads) == downloads  # (cached)


def test_without_a_server_pack_every_mod_goes_on_the_server(http):
    serve_pack(http, server_pack=False)
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    assert not p["server_pack"] and all(m["included_on_server"] for m in p["mods"]) and p["count"] == 2


def test_without_a_server_pack_modrinth_says_which_mods_are_for_players(http, modrinth):
    """The same mod on Modrinth (here found by its slug and name) says it only runs on players'
    computers: it goes in the friends' download instead of on the server (#94)."""
    from craft_conductor import sides
    sides._known.clear()
    serve_pack(http, server_pack=False)
    modrinth.project("FANCYMRX", "fancy-client", "Fancy Client", server_side="unsupported")
    modrinth.project("COREMRXX", "core-mod", "Core Mod")
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    by_name = {m["name"]: m for m in p["mods"]}
    assert by_name["Fancy Client"]["for_friends"] and by_name["Fancy Client"]["side_from"] == "modrinth"
    assert by_name["Core Mod"]["included_on_server"] and "side_from" not in by_name["Core Mod"]
    assert (p["count"], p["client_only"], p["sides_from_modrinth"]) == (1, 1, 1)


def test_a_mod_a_server_mod_requires_stays_on_the_server_whatever_modrinth_says(http, modrinth):
    """All the Mods 11: Modrinth says Sky Aesthetics only runs on players' computers, but Stellaris (on
    the server) requires it, so the server couldn't start without it and the pack's update was refused
    (#135). A mod a server mod requires (CurseForge's required dependency) stays on the server."""
    from craft_conductor import sides
    sides._known.clear()
    serve_pack(http, server_pack=False)
    files = http.posts[f"{cf.API}/mods/files"]

    def with_dependency(body):
        data = files(body)
        for f in data["data"]:
            if f["id"] == 111:  # Core Mod requires Fancy Client (relationType 3: required; 2: optional)
                f["dependencies"] = [{"modId": 22, "relationType": 3}, {"modId": 99, "relationType": 2}]
        return data
    http.posts[f"{cf.API}/mods/files"] = with_dependency
    modrinth.project("FANCYMRX", "fancy-client", "Fancy Client", server_side="unsupported")
    modrinth.project("COREMRXX", "core-mod", "Core Mod")
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    by_name = {m["name"]: m for m in p["mods"]}
    assert by_name["Fancy Client"]["included_on_server"] and not by_name["Fancy Client"]["for_friends"], by_name
    assert "side_from" not in by_name["Fancy Client"]
    assert (p["count"], p["client_only"], p["sides_from_modrinth"]) == (2, 0, 0)


def test_a_curseforge_pack_is_applied(tmp_path, http):
    serve_pack(http, overrides="Overrides Here")
    root = tmp_path / "srv"
    setupmod.configure(root, setupmod.SetupSpec.from_dict({"loader": "fabric", "accept_eula": True}))
    r = curseforgepack.apply(root, "curseforge:9001", http, "key")
    assert r["friends"] == ["curseforge:22"] and r["mods"] == 1 and r["overrides"] == 1
    cfg = configmod.load(root)
    assert (cfg.server.loader, cfg.server.minecraft, cfg.updates.strategy) == ("forge", "1.20.1", "mods-only")
    assert cfg.server.loader_version == "47.2.0"  # (the pack's Forge, not the newest: #95)
    assert [(m.source, m.id, m.pack) for m in cfg.mods] == [("curseforge", "11", True)]
    # The pack's files, for the server and for players (#95: friends got the newest builds instead)
    assert {k: (p.version, p.minecraft) for k, p in cfg.pins.items()} == {"curseforge:11": ("111", "1.20.1"),
                                                                           "curseforge:22": ("222", "1.20.1")}
    assert (cfg.server.dir / "config" / "core.toml").read_text() == "speed = 2"
    assert not (tmp_path / "escape.txt").exists()
    # remembered for updating the pack later (packupdate.py)
    assert cfg.modpack == configmod.Modpack("curseforge", "500", "9001", "Big Pack Big Pack 1.0")
    state = packupdate.load_state(root)
    assert (state["mods"], state["friends"], list(state["files"])) == ({"curseforge:11": "111"}, {"curseforge:22": "222"}, ["config/core.toml"])

    again = tmp_path / "srv2"
    setupmod.configure(again, setupmod.SetupSpec.from_dict({"loader": "fabric", "accept_eula": True}))
    r = curseforgepack.apply(again, "curseforge:9001", http, "key", exclude=["mods/core-1.0.jar"])
    assert r["removed"] == 1 and configmod.load(again).mods == []

    # A version picked for a players' mod on the setup page stays picked.
    picked = tmp_path / "srv3"
    setupmod.configure(picked, setupmod.SetupSpec.from_dict({"loader": "fabric", "accept_eula": True}))
    configmod.set_pin(picked / configmod.CONFIG_NAME, "curseforge:22", configmod.Pin("220", "1.20.1"))
    curseforgepack.apply(picked, "curseforge:9001", http, "key")
    assert configmod.load(picked).pins["curseforge:22"].version == "220"


def test_a_pack_mod_with_only_early_builds_accepts_them(tmp_path, http):
    """RLCraft: many of its mods only have beta or alpha builds for 1.12.2. Each pack mod accepts
    the channel of its file in the pack, or setup says there's "no forge build" for it."""
    serve_pack(http, server_pack=False)
    root = tmp_path / "srv"
    setupmod.configure(root, setupmod.SetupSpec.from_dict({"loader": "fabric", "accept_eula": True}))
    curseforgepack.apply(root, "curseforge:9001", http, "key")
    assert {m.id: m.channel for m in configmod.load(root).mods} == {"11": None, "22": "beta"}


def serve_blocked_mod(http, data: bytes = b"fancy jar"):
    """Fancy Client (project 22) on CurseForge: one beta build, whose author keeps it to CurseForge."""
    http.json[f"{cf.API}/mods/22"] = {"data": {"id": 22, "name": "Fancy Client", "slug": "fancy-client"}}
    http.json[f"{cf.API}/mods/22/files"] = {"data": [{
        "id": 2222, "fileName": "fancy-client-2.1.jar", "displayName": "Fancy 2.1", "gameVersions": ["Forge", "1.20.1"],
        "releaseType": 2, "fileDate": "2026-01-01", "downloadUrl": None, "hashes": _sha1(data), "dependencies": []}]}


def test_mods_to_download_by_hand_are_found_before_the_server_is_made(http):
    from craft_conductor import handdownload
    serve_pack(http, server_pack=False)
    serve_blocked_mod(http)
    pack_file = b"fancy jar 2.0"
    http.json[f"{cf.API}/mods/22/files/222"] = {"data": {
        "id": 222, "modId": 22, "fileName": "fancy-client-2.0.jar", "displayName": "Fancy 2.0", "gameVersions": ["Forge", "1.20.1"],
        "releaseType": 2, "fileDate": "2025-06-01", "downloadUrl": None, "hashes": _sha1(pack_file), "dependencies": []}}
    found = handdownload.needed(http, "key", "", "", [], "curseforge:9001")
    # The file the pack lists (222), which setup holds it at and waits for; not the newest (2222), which the
    # page linked and setup never took (All the Mods 11's Player Animation Library, #280)
    assert [(x["name"], x["filename"], x["url"], x["sha1"]) for x in found] == [
        ("Fancy Client", "fancy-client-2.0.jar", f"{cf.WEBSITE}/fancy-client/download/222", _sha1(pack_file)[0]["value"])]
    assert handdownload.needed(http, "key", "", "", [], "curseforge:9001", ["mods/fancy-client-2.0.jar"]) == []  # (removed)
    # A mod picked by itself: found for its own channel (a release-only server wouldn't take it at all).
    assert handdownload.needed(http, "key", "forge", "1.20.1", [("22", None)]) == []
    assert [x["filename"] for x in handdownload.needed(http, "key", "forge", "1.20.1", [("22", "beta")])] == ["fancy-client-2.1.jar"]


def test_a_mod_only_players_run_isnt_asked_for_by_hand(http, modrinth):
    """Entity Culling, kept to CurseForge by its author, picked on New server: Create my server waited
    for it to be downloaded by hand, then left it off the server because Modrinth says only players
    run it (#146). It isn't asked for: it won't go on the server (friends get its link themselves)."""
    from craft_conductor import handdownload, sides
    sides._known.clear()
    handdownload._resolved.clear()
    serve_pack(http, server_pack=False)
    serve_blocked_mod(http)
    assert [x["filename"] for x in handdownload.needed(http, "key", "forge", "1.20.1", [("22", "beta")])] == ["fancy-client-2.1.jar"]
    modrinth.project("FANCYMRX", "fancy-client", "Fancy Client", server_side="unsupported")
    sides._known.clear()
    assert handdownload.needed(http, "key", "forge", "1.20.1", [("22", "beta")]) == []


def test_a_mod_downloaded_by_hand_is_loaded_before_the_server_is_made(hub_env, monkeypatch):
    """Choose a mod its author keeps to CurseForge: the page learns which file to download, takes
    only that file back, and creating the server puts it where the server looks for it."""
    from test_hub import login as hub_login
    hub, c = hub_env
    hub_login(c)
    monkeypatch.setenv("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "test-key-not-real")
    serve_blocked_mod(hub.http, b"fancy jar")
    status, body, _ = c.post("/api/hub/manual/needed", {"loader": "forge", "minecraft": "1.20.1",
                                                         "mods": [{"id": "22", "channel": "beta"}]})
    assert status == 200 and [x["filename"] for x in body["mods"]] == ["fancy-client-2.1.jar"], body
    assert c.post("/api/hub/manual/needed", {"loader": "forge", "minecraft": "../x", "mods": [{"id": "22"}]})[0] == 400
    # Another file (or another version of it) isn't kept.
    status, body, _ = c.call("POST", "/api/hub/manual/stage?filename=fancy.jar", raw=b"something else")
    assert status == 400 and "isn't one of the mods" in body["error"]
    status, staged, _ = c.call("POST", "/api/hub/manual/stage?filename=Fancy%20(1).jar", raw=b"fancy jar")
    assert status == 200 and staged["filename"] == "fancy-client-2.1.jar", staged
    status, body, _ = c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Handmade",
                                                  "manual_files": [staged["id"]], "accept_eula": True})
    assert status == 200, body
    d = hub.get(body["id"])
    wait_for(lambda: d.last_job and d.last_job["name"] == "set up server", timeout=30)  # (setup writes its config meanwhile)
    assert (d.m.config.manual_dir / "fancy-client-2.1.jar").read_bytes() == b"fancy jar"
    assert not (hub.staging_dir / staged["id"]).exists()
    assert c.post("/api/hub/create", {"loader": "fabric", "manual_files": ["../x"], "accept_eula": True})[0] == 400


def test_a_pack_its_author_keeps_to_curseforge_isnt_downloaded(http):
    serve_pack(http, pack_download=False)
    with pytest.raises(ModpackError, match="doesn't allow other apps") as e:
        curseforgepack.preview(http, "key", "curseforge:9001")
    assert f"{cf.WEBSITE}/big-pack/files/9001" in str(e.value)
    assert PACK_URL not in http.downloads


def test_odd_curseforge_packs_are_refused(http):
    with pytest.raises(ModpackError, match="API key"):
        curseforgepack.preview(http, "", "curseforge:9001")
    with pytest.raises(ModpackError):
        curseforgepack.preview(http, "key", "curseforge:../1")
    serve_pack(http, manifest={"minecraft": {"version": "1.20.1", "modLoaders": []}, "files": [], "overrides": "../up"})
    with pytest.raises(ModpackError, match="overrides folder"):
        curseforgepack.preview(http, "key", "curseforge:9001")
    curseforgepack._previews.clear()
    serve_pack(http, manifest={"minecraft": {"version": "1.20.1", "modLoaders": [{"id": "rift-1"}]}, "files": []})
    with pytest.raises(ModpackError, match="server type"):
        curseforgepack.preview(http, "key", "curseforge:9001")
    http.json[f"{cf.API}/mods/500"] = {"data": {"id": 500, "name": "A Mod", "classId": 6}}
    with pytest.raises(ModpackError, match="isn't a modpack"):
        curseforgepack.preview(http, "key", "curseforge:9001")


def test_setup_and_friends_take_curseforge_entries():
    spec = setupmod.SetupSpec.from_dict({"loader": "forge", "minecraft": "1.20.1", "accept_eula": True,
                                         "modpack_version": "curseforge:9001", "client_mods": ["curseforge:22", "sodium"]})
    assert spec.modpack_version == "curseforge:9001" and spec.friends
    for bad in ("curseforge:x", "curseforge:1/2"):
        with pytest.raises(configmod.ConfigError):
            setupmod.SetupSpec.from_dict({"accept_eula": True, "modpack_version": bad})
    with pytest.raises(configmod.ConfigError):
        setupmod.SetupSpec.from_dict({"accept_eula": True, "client_mods": ["modrinth:../x"]})
    assert configmod._client({"mods": ["curseforge:22"]}).mods == ["curseforge:22"]


def _check(*manual: dict) -> dict:
    return {"manual": list(manual), "target": None, "checked_at": 0, "up_to_date": False, "latest": "1.21.1"}


def test_setup_waits_for_mods_downloaded_by_hand(running):
    """Create my server with a mod only downloadable by hand: setup waits (the page's panel shows
    what), carries on once the file is dropped, and stops when asked."""
    d, c, cfg = running
    login(c)
    jar = b"blocked jar"
    d.last_check = _check({"name": "Blocked", "filename": "blocked-1.0.jar", "url": "https://www.curseforge.com/x",
                           "sha1": hashlib.sha1(jar).hexdigest()})
    done = []
    t = threading.Thread(target=lambda: done.append(d.wait_for_manual_downloads()), daemon=True)
    t.start()
    wait_for(lambda: c.get("/api/status")[1]["manual_wait"])
    assert c.get("/api/status")[1]["manual_wait"][0]["filename"] == "blocked-1.0.jar"
    status, body, _ = c.call("POST", "/api/manual/upload?filename=whatever.jar", raw=jar,
                             headers={"Content-Type": "application/octet-stream"})
    assert status == 200 and body["left"] == 0
    t.join(5)
    assert done == [None] and c.get("/api/status")[1]["manual_wait"] is None

    d.last_check = _check({"name": "Other", "filename": "other.jar", "url": "u", "sha1": "0" * 40})
    errors = []
    def wait():
        try:
            d.wait_for_manual_downloads()
        except RuntimeError as e:
            errors.append(str(e))
    t = threading.Thread(target=wait, daemon=True)
    t.start()
    wait_for(lambda: d.waiting_for_manual)
    assert c.post("/api/manual/stop", {})[0] == 200
    t.join(5)
    assert errors and "setup stopped" in errors[0]
    assert c.post("/api/manual/stop", {})[0] == 400  # (nothing waiting)

    # Copied into the manual-downloads folder by hand works too.
    d.last_check = _check({"name": "Copied", "filename": "copied.jar", "url": "u", "sha1": hashlib.sha1(b"c").hexdigest()})
    cfg.manual_dir.mkdir(parents=True, exist_ok=True)
    (cfg.manual_dir / "copied.jar").write_bytes(b"c")
    d.wait_for_manual_downloads()


def test_a_server_pack_bigger_than_the_download_limit_is_still_read(http, monkeypatch):
    """All the Mods 11's server pack is 622 MB, over MAX_PACK: its list of files is read from the server."""
    serve_pack(http)
    http.files[SERVER_URL] = _zip({"Big Pack Server/mods/core-1.0.jar": b"core", "Big Pack Server/world.bin": b"x" * 300_000})
    monkeypatch.setattr(curseforgepack, "MAX_PACK", 100_000)
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    assert p["server_pack"] and (p["count"], p["client_only"]) == (1, 1)
    assert http.ranged and SERVER_URL not in http.downloads


def test_a_server_pack_is_downloaded_when_the_server_gives_no_parts_of_it(http):
    from craft_conductor.http import HttpError
    serve_pack(http)

    def no_ranges(url, start, length, headers=None):
        raise HttpError(url, None, "that server doesn't give parts of a file")
    http.get_range = no_ranges
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    assert p["server_pack"] and SERVER_URL in http.downloads


def test_a_server_pack_behind_a_redirect_is_read_where_it_really_is(http, monkeypatch):
    """edge.forgecdn.net answers a range request with 404 but redirects a plain one to
    mediafilez.forgecdn.net, which gives parts: the list is read there (#191)."""
    from craft_conductor.http import HttpError
    serve_pack(http)
    real = SERVER_URL.replace("edge.forgecdn.net", "mediafilez.forgecdn.net")
    http.files[real] = _zip({"Big Pack Server/mods/core-1.0.jar": b"core", "Big Pack Server/world.bin": b"x" * 300_000})
    http.redirects = {SERVER_URL: real}
    ranges = http.get_range

    def edge(url, start, length, headers=None):
        if url == SERVER_URL:
            raise HttpError(url, 404, "HTTP 404")
        return ranges(url, start, length, headers)
    http.get_range = edge
    monkeypatch.setattr(curseforgepack, "MAX_PACK", 100_000)  # (too big to download, like ATM11's)
    p = curseforgepack.preview(http, "key", "curseforge:9001")
    assert p["server_pack"] and (p["count"], p["client_only"]) == (1, 1)
    assert SERVER_URL not in http.downloads and real not in http.downloads


def test_a_mod_loader_list_that_isnt_one_is_a_plain_error():
    """A pack can come from anyone: "modLoaders": 5 answered "internal error"."""
    with pytest.raises(ModpackError, match="server type"):
        curseforgepack._platform({"minecraft": {"version": "1.21.1", "modLoaders": 5}})


def test_a_packs_own_players_mods_dont_count_as_added_at_setup(http):
    """#379: the page puts a CurseForge pack's players-only mods in the friends' download; the setup
    check still treats that as the pack alone (not checked), and checks a players' mod added on top."""
    from types import SimpleNamespace
    from craft_conductor import filecheck
    serve_pack(http)
    hub = SimpleNamespace(http=http, curseforge_key=lambda: "key")
    body = {"loader": "forge", "minecraft": "1.20.1", "accept_eula": True, "modpack_version": "curseforge:9001"}
    own = setupmod.SetupSpec.from_dict({**body, "friends": True, "client_mods": ["curseforge:22"]})
    assert filecheck.for_setup(hub, own).get("pack_only")
    assert filecheck._packs_own_players_mods(hub, own)
    added = setupmod.SetupSpec.from_dict({**body, "friends": True, "client_mods": ["curseforge:22", "curseforge:77"]})
    assert not filecheck._packs_own_players_mods(hub, added)
