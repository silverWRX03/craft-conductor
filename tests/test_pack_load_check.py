"""No load check for a modpack's own mods (roadmap 54): the pack's maker checked them. Mods added on
top are still checked, at setup (filecheck.py) and at install (Manager.mod_problems)."""

import hashlib

from craft_conductor import config as configmod, filecheck, modpack, packupdate
from craft_conductor.config import ModSpec, Pin
from craft_conductor.mods.modrinth import API as MODRINTH

from test_hub import login
from test_manager import manager, update
from test_mod_checks_web import finished
from test_modcheck import fabric
from test_pack_update import publish

PACKMOD = fabric("packmod", "1.0", {"missingthing": "*"}, "Pack Mod")   # (needs a mod nobody has)
FINE = fabric("finemod", "1.0", {}, "Fine Mod")
ADDED = fabric("added", "1.0", {"alsomissing": "*"}, "Added")


def build(http, modrinth, pid: str, vid: str, name: str, content: bytes) -> dict:
    """A mod's build on Modrinth with these contents, and its line in a pack's index."""
    if f"{MODRINTH}/project/{pid}" not in http.json:
        modrinth.project(pid, name.lower().replace(" ", ""), name)
    url = f"https://cdn.modrinth.com/data/{pid}/versions/{vid}/{name.replace(' ', '')}-{vid}.jar"
    http.files[url] = content
    sha1 = hashlib.sha1(content).hexdigest()
    http.json[f"{MODRINTH}/version/{vid}"] = {
        "id": vid, "project_id": pid, "version_number": vid, "version_type": "release", "game_versions": ["1.21.1"],
        "loaders": ["fabric"], "dependencies": [],
        "files": [{"url": url, "filename": url.rsplit("/", 1)[1], "primary": True, "hashes": {"sha1": sha1}}]}
    return {"path": f"mods/{url.rsplit('/', 1)[1]}", "downloads": [url], "hashes": {"sha1": sha1},
            "env": {"server": "required", "client": "required"}}


def a_pack(http, modrinth, *more) -> list[dict]:
    lines = [build(http, modrinth, "PACKMODA", "PACKV100", "Pack Mod", PACKMOD), *more]
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", lines, {})
    return lines


def added_mod(modrinth):
    modrinth.project("ADDED", "added", "Added")
    modrinth.version("ADDED", "1.0", ["1.21.1"], content=ADDED)


BODY = {"loader": "fabric", "minecraft": "1.21.1", "motd": "Pack", "accept_eula": True, "modpack_version": "PACKV001"}


# ------------------------------------------------------------------ the setup page
def test_pack_only_setup_check_answers_at_once(hub_env, http, modrinth):
    hub, c = hub_env
    login(c)
    lines = a_pack(http, modrinth)
    result = finished(c, c.post("/api/hub/mods/filecheck", BODY)[1])
    assert result == {"ok": True, "problems": [], "unreadable": [], "pack_only": True}
    assert lines[0]["downloads"][0] not in http.downloads   # (nothing downloaded to check)


def test_the_packs_own_problems_are_skipped_but_added_mods_are_checked(hub_env, http, modrinth):
    hub, c = hub_env
    login(c)
    a_pack(http, modrinth)
    added_mod(modrinth)
    result = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "mods": ["added"]})[1])
    assert [p["mod"] for p in result["problems"]] == ["Added"]
    code, r, _ = c.post("/api/hub/create", {**BODY, "mods": ["added"]})
    assert code == 409   # (Create my server still waits for the added mod)


def test_a_removed_pack_mod_keeps_missing_problems(hub_env, http, modrinth):
    hub, c = hub_env
    login(c)
    cut = build(http, modrinth, "CUTMODAA", "CUTV0001", "Cut Mod", FINE)
    a_pack(http, modrinth, cut)
    added_mod(modrinth)
    body = {**BODY, "mods": ["added"], "modpack_exclude": [cut["path"]]}
    result = finished(c, c.post("/api/hub/mods/filecheck", body)[1])
    assert sorted(p["mod"] for p in result["problems"]) == ["Added", "Pack Mod"]


def test_pack_own_rule():
    pack = {"modrinth:A", "local:own.jar"}

    def p(key, needs_key=None, kind="missing"):
        return {"key": key, "needs_key": needs_key, "kind": kind}
    assert filecheck.pack_own(p("modrinth:A"), pack, excluded=False)
    assert filecheck.pack_own(p("modrinth:A", "local:own.jar", "version"), pack, excluded=False)
    assert not filecheck.pack_own(p("modrinth:A", "modrinth:ADDED", "version"), pack, excluded=False)
    assert not filecheck.pack_own(p("modrinth:ADDED"), pack, excluded=False)
    assert not filecheck.pack_own(p("modrinth:A"), pack, excluded=True)        # (a mod left out may be what's missing)
    assert filecheck.pack_own(p("modrinth:A", kind="minecraft"), pack, excluded=True)
    assert not filecheck.pack_own(p(None), pack, excluded=False)


# ------------------------------------------------------------------ the install
def pack_server(make_config, http, modrinth):
    a_pack(http, modrinth)
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    return configmod.load(cfg.root)


def test_a_pack_server_installs_despite_its_own_problems(make_config, http, modrinth):
    cfg = pack_server(make_config, http, modrinth)
    m = manager(cfg, http, ["1.21.1"])
    r = update(m)
    assert r.ok, r.message
    assert m.lock.installed and "Pack Mod" in {x.name for x in m.lock.mods}


def test_an_added_mods_problem_still_stops_the_install(make_config, http, modrinth):
    cfg = pack_server(make_config, http, modrinth)
    added_mod(modrinth)
    configmod.append_mod(cfg.path, ModSpec("modrinth", "ADDED"))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    r = update(m)
    assert not r.ok and "wouldn't start together" in r.message and "alsomissing" in r.message
    assert "missingthing" not in r.message


def test_a_pack_mod_on_another_file_is_checked(make_config, http, modrinth):
    """Changed in Manage Mods since: it isn't the file the pack's maker checked any more."""
    cfg = pack_server(make_config, http, modrinth)
    build(http, modrinth, "PACKMODA", "PACKV200", "Pack Mod", fabric("packmod", "2.0", {"missingthing": "*"}, "Pack Mod"))
    configmod.set_pin(cfg.path, "modrinth:PACKMODA", Pin("PACKV200", "1.21.1"))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    r = update(m)
    assert not r.ok and "missingthing" in r.message


def test_pack_files_without_a_pack(tmp_path):
    assert packupdate.pack_files(tmp_path, [], tmp_path / "mods") == (set(), False)


def test_a_pack_with_mods_taken_out_is_checked_at_setup(hub_env, http, modrinth):
    """#393: removing a pack mod that another pack mod needs wasn't flagged before Create my server: the
    pack-alone shortcut also skipped the check when pack mods were removed."""
    hub, c = hub_env
    login(c)
    cut = build(http, modrinth, "CUTMODAA", "CUTV0001", "Cut Mod", FINE)
    a_pack(http, modrinth, cut)
    result = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "modpack_exclude": [cut["path"]]})[1])
    assert not result.get("pack_only")
    assert [p["mod"] for p in result["problems"]] == ["Pack Mod"]


def test_a_removed_pack_mod_is_missed_even_when_a_file_cant_be_read(hub_env, http, modrinth):
    """#493: in a pack with a mod whose file couldn't be read (a CurseForge pack's mods to download by
    hand: All the Mods 10), removing a library other pack mods need wasn't flagged: a missing mod might
    have been in the unread file. The removed mod's own file says it isn't."""
    hub, c = hub_env
    login(c)
    needer = build(http, modrinth, "NEEDERAA", "NEEDV001", "Needer", fabric("needer", "1.0", {"library": "*"}, "Needer"))
    cut = build(http, modrinth, "LIBRARYA", "LIBV0001", "Library", fabric("library", "1.0", {}, "Library"))
    unread = build(http, modrinth, "UNREADAA", "UNREADV1", "Unread", FINE)
    a_pack(http, modrinth, needer, cut, unread)
    del http.files[unread["downloads"][0]]   # (its file can't be had to look into)
    result = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "modpack_exclude": [cut["path"]]})[1])
    assert "Unread" in result["unreadable"]
    assert [(p["mod"], p["needs"]) for p in result["problems"]] == [("Needer", "library")]   # (not Pack Mod's "missingthing")


def test_a_removed_pack_mod_is_flagged_when_another_pack_mod_has_an_old_copy(hub_env, http, modrinth):
    """#498: All the Mods 10 without Architectury API: Uranus (also in the pack) carries an older
    architectury, so FTB Library's need was a "version" problem between two pack mods, and that was
    left out as the pack maker's. A problem about a mod taken out is the person's, whatever its kind."""
    hub, c = hub_env
    login(c)
    needer = build(http, modrinth, "NEEDERAA", "NEEDV001", "Needer", fabric("needer", "1.0", {"library": ">=1.0"}, "Needer"))
    old = build(http, modrinth, "OLDCOPYA", "OLDV0001", "Old Copy", fabric("oldcopy", "0.5", {}, "Old Copy", provides=["library"]))
    cut = build(http, modrinth, "LIBRARYA", "LIBV0001", "Library", fabric("library", "1.0", {}, "Library"))
    a_pack(http, modrinth, needer, old, cut)
    alone = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "modpack_exclude": [old["path"]]})[1])
    assert [p for p in alone["problems"] if p["needs"] == "library"] == []   # (another mod taken out: the library's fine)
    result = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "modpack_exclude": [cut["path"]]})[1])
    assert [(p["mod"], p["needs"], p["kind"]) for p in result["problems"] if p["needs"] == "library"] == [("Needer", "library", "version")]


def test_no_fix_is_looked_for_what_a_removed_pack_mod_leaves_missing(hub_env, http, modrinth, monkeypatch):
    """#861: All of Fabric 5 without Fabric API: other builds of each mod that needs it were downloaded, one after the
    other, for over 15 minutes. They can't bring it back."""
    hub, c = hub_env
    login(c)
    needers = [build(http, modrinth, f"NEEDER{i:02}", f"NEEDV0{i:02}", f"Needer {i}", fabric(f"needer{i}", "1.0", {"library": "*", "part": "*"}, f"Needer {i}"))
               for i in range(5)]
    cut = build(http, modrinth, "LIBRARYA", "LIBV0001", "Library", fabric("library", "1.0", {}, "Library", provides=["part"]))
    a_pack(http, modrinth, *needers, cut)
    looked = []
    monkeypatch.setattr(filecheck, "_fixes", lambda problem, *a: looked.append(problem.needs) or [])
    result = finished(c, c.post("/api/hub/mods/filecheck", {**BODY, "modpack_exclude": [cut["path"]]})[1])
    assert sorted((p["mod"], p["needs"]) for p in result["problems"] if p["mod"] != "Pack Mod") == [
        (f"Needer {i}", x) for i in range(5) for x in ("library", "part")]
    assert "library" not in looked and "part" not in looked


def test_fixes_are_looked_for_so_many_problems_at_most(tmp_path, monkeypatch):
    entries = []
    for i in range(30):
        jar = tmp_path / f"m{i}.jar"
        jar.write_bytes(fabric(f"m{i}", "1.0", {"nobody-has-it": "*"}, f"M {i}"))
        entries.append({"name": f"M {i}", "project": f"modrinth:M{i}", "side": "both", "path": str(jar)})
    looked = []
    monkeypatch.setattr(filecheck, "_fixes", lambda problem, *a: looked.append(problem.mod_id) or [])
    found = filecheck.check(entries, loader="fabric", minecraft="1.21.1", loader_version=None, java_major=21, store=None, providers={"modrinth": None})
    assert len(found["problems"]) == 30 and len(looked) == filecheck.SEARCHES


# ------------------------------------------------------------------ a pack mod gone from Modrinth (#411)
def gone_line(http, pid: str, vid: str, name: str, content: bytes | None) -> dict:
    """A pack's line for a mod whose Modrinth project was deleted; its file is still there when content is given."""
    url = f"https://cdn.modrinth.com/data/{pid}/versions/{vid}/{name}.jar"
    if content is not None:
        http.files[url] = content
    return {"path": f"mods/{name}.jar", "downloads": [url], "hashes": {"sha1": hashlib.sha1(content or b"-").hexdigest()},
            "env": {"server": "required", "client": "required"}}


def test_a_pack_mod_gone_from_modrinth_comes_from_the_packs_file_or_is_left_out(make_config, http, modrinth):
    fine = build(http, modrinth, "FINEMODA", "FINEV001", "Fine Mod", FINE)
    kept = gone_line(http, "GONEMODA", "GONEV001", "gone-but-kept", fabric("gonekept", "1.0", {}, "Gone Kept"))
    lost = gone_line(http, "LOSTMODA", "LOSTV001", "gone-and-lost", None)
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [fine, kept, lost], {})
    cfg = make_config()
    r = modpack.apply(cfg.root, "PACKV001", http)
    assert r["unavailable"] == ["gone-and-lost.jar"]
    cfg = configmod.load(cfg.root)
    assert {m.id for m in cfg.mods if m.pack} == {"FINEMODA"}   # (nothing asked of Modrinth for the gone ones)
    assert (cfg.server.dir / "mods" / "gone-but-kept.jar").is_file()
    assert not (cfg.server.dir / "mods" / "gone-and-lost.jar").exists()
    m = manager(cfg, http, ["1.21.1"])
    result = update(m)
    assert result.ok, result.message


def test_a_pack_setup_that_fails_looks_for_no_other_minecraft(make_config, http):
    from craft_conductor import setup as setupmod
    from craft_conductor.daemon import Daemon
    m = manager(make_config(), http, ["1.21.1"])
    looked = []
    m.planner = lambda: looked.append("other Minecraft versions") or (_ for _ in ()).throw(RuntimeError("no"))
    d = Daemon(m, autostart=False)
    d.last_check = {"blocked": [{"minecraft": "1.20.1", "blockers": [{"dependency": False, "explain": "o7DitHWP: gone."}]}]}
    spec = setupmod.SetupSpec.from_dict({"loader": "forge", "minecraft": "1.20.1", "modpack_version": "PACKV001", "accept_eula": True})
    assert d._setup_conflict(spec).endswith("Your Minecraft version has not been changed.")
    assert looked == []
