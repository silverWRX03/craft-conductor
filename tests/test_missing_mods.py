"""A server that didn't start because mods are missing: the Dashboard's Add button gets it going (#582)."""

import io
import json
import textwrap
import zipfile

import pytest

from craft_conductor import config as configmod, explain
from craft_conductor.http import HttpError

import conftest
from test_hub import login
from test_web import wait_for

# The fake server, refusing to start as Fabric Loader 0.19 does when a mod in the folder needs one that isn't there.
FABRIC_SERVER = textwrap.dedent("""\
    import json, pathlib, sys, zipfile
    have, needs = {"minecraft", "java", "fabricloader"}, []
    for p in sorted(pathlib.Path("mods").glob("*.jar")):
        if not zipfile.is_zipfile(p):
            continue
        info = json.loads(zipfile.ZipFile(p).read("fabric.mod.json"))
        have.add(info["id"])
        needs += [(info["name"], info["id"], info["version"], d) for d in info.get("depends", {})]
    missing = [n for n in needs if n[3] not in have]
    if missing:
        print("[main/ERROR]: Incompatible mods found!", flush=True)
        for name, mod_id, version, d in missing:
            print(f"\\t - Mod '{name}' ({mod_id}) {version} requires version 1.0 or later of {d}, which is missing!", flush=True)
        sys.exit(1)
""") + conftest.FAKE_SERVER


def jar(mod_id: str, name: str, version: str = "1.0", needs=()) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("fabric.mod.json"), json.dumps({"schemaVersion": 1, "id": mod_id, "name": name, "version": version,
                                                  "environment": "*", "depends": {d: ">=1.0" for d in needs}}))
    return out.getvalue()


@pytest.fixture
def server(hub_env, modrinth):
    """The control panel, with a stopped Fabric server that checks its mods, and three mods on Modrinth:
    Waystones needs Balm and Shogi."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    (d.m.server_dir / "fake_server.py").write_text(FABRIC_SERVER)
    for pid, slug, name in (("BALMBALM", "balm", "Balm"), ("SHOGISHO", "shogi", "Shogi")):
        modrinth.project(pid, slug, name)
        modrinth.version(pid, "1.0", ["1.21.1"], filename=f"{slug}-fabric-1.0.jar", content=jar(slug, name))
    modrinth.project("WAYSTONE", "waystones", "Waystones")
    modrinth.version("WAYSTONE", "1.0", ["1.21.1"], filename="waystones-fabric-1.0.jar", deps=["BALMBALM"],
                     content=jar("waystones", "Waystones", needs=["balm"]))
    return Server(d, c)


class Server:
    def __init__(self, d, c):
        self.d, self.c = d, c
        self.mods = d.m.server_dir / "mods"
        self.mods.mkdir(exist_ok=True)

    def status(self):
        return self.c.get("/api/servers/alpha/status")[1]

    def start(self) -> dict:
        """Press Start; how it went: the status once it runs, or once it didn't."""
        wait_for(lambda: self.status()["job"] is None, timeout=30)
        self.d.last_job = None
        assert self.c.post("/api/servers/alpha/server/start", {})[0] == 200
        wait_for(lambda: self.d.last_job is not None and self.status()["job"] is None, timeout=60)
        return self.status()

    def add(self, expect=200) -> dict:
        status, r, _ = self.c.post("/api/servers/alpha/problem/fix", {"kind": "add-mod"})
        assert status == expect, r
        return r

    def jars(self) -> set[str]:
        return {p.name for p in self.mods.glob("*.jar") if zipfile.is_zipfile(p)}


def test_every_missing_mod_is_named_and_added(server):
    """A mod put in by hand that needs two others: only the first was named, and Add + Start failed the same way."""
    (server.mods / "waystones.jar").write_bytes(jar("waystones", "Waystones", needs=["balm", "shogi"]))
    s = server.start()
    p = s["problem"]
    assert s["state"] == "stopped" and p["cause"] == "missing", s
    assert "balm" in p["title"] and "shogi" in p["title"], p
    assert "balm" in p["evidence"] and "shogi" in p["evidence"], p
    assert len(p["actions"]) == 1, p
    r = server.add()
    assert "Balm" in r["message"] and "Shogi" in r["message"], r
    s = server.start()
    assert s["state"] == "running" and s["problem"] is None, s
    assert server.jars() == {"waystones.jar", "balm-fabric-1.0.jar", "shogi-fabric-1.0.jar"}


def test_one_missing_mod_still_works(server):
    (server.mods / "doubledoors.jar").write_bytes(jar("doubledoors", "Double Doors", needs=["balm"]))
    p = server.start()["problem"]
    assert p["title"] == "A mod needs balm, which isn't installed", p
    assert [a["label"] for a in p["actions"]] == ["Add balm"]
    assert server.add()["message"].lower() == "added balm: it's installed with the next update check or start"
    assert server.start()["state"] == "running"
    assert server.jars() == {"doubledoors.jar", "balm-fabric-1.0.jar"}


@pytest.mark.parametrize("listed", [["waystones"], ["waystones", "balm"]], ids=["came-along", "picked"])
def test_a_missing_file_of_an_installed_mod_is_put_back(server, listed):
    """An installed mod's file is gone from the mods folder: the update check said "up to date" and it stayed gone."""
    for x in listed:
        assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": x})[0] == 200
    assert server.start()["state"] == "running"
    server.d.stop_server()
    before = {m.key: m.version_id for m in server.d.m.lock.mods}
    config = server.d.m.config.path.read_text(encoding="utf-8")
    (server.mods / "balm-fabric-1.0.jar").unlink()
    p = server.start()["problem"]
    assert p and p["title"] == "A mod needs balm, which isn't installed", p
    r = server.add()
    assert r["message"] == "Put back with the next start: Balm", r
    s = server.start()
    assert (server.mods / "balm-fabric-1.0.jar").read_bytes() == jar("balm", "Balm")
    assert s["state"] == "running" and s["problem"] is None, s
    assert {m.key: m.version_id for m in server.d.m.lock.mods} == before
    assert server.d.m.config.path.read_text(encoding="utf-8") == config  # (nothing new in the mod list)


def test_added_with_automatic_updates_off(server):
    """The message says "with the next update check or start": with Auto-update off, the start didn't."""
    configmod.set_value(server.d.m.config.path, "updates", "auto_upgrade", "false")
    server.d.m.reload_config()
    (server.mods / "doubledoors.jar").write_bytes(jar("doubledoors", "Double Doors", needs=["balm"]))
    assert server.start()["problem"]["cause"] == "missing"
    server.add()
    s = server.start()
    assert s["state"] == "running", s
    assert "balm-fabric-1.0.jar" in server.jars()


def test_adding_again_is_no_dead_end(server):
    """Listed already, not installed (an update that didn't go in): Add said "already listed" and nothing more."""
    (server.mods / "doubledoors.jar").write_bytes(jar("doubledoors", "Double Doors", needs=["balm"]))
    server.start()
    server.add()
    server.d.problem = explain.explain(["\t - Mod 'Double Doors' (doubledoors) 1.0 requires version 1.0 or later of balm, which is missing!"],
                                       kind="start")
    server.add()
    assert server.start()["state"] == "running"


def test_a_file_that_is_gone_is_put_back_with_what_it_needs(server, modrinth):
    """Two installed mods' files gone, one needing the other: the loader names only the first until it's back."""
    modrinth.project("KUMAKUMA", "kuma", "Kuma")
    modrinth.version("KUMAKUMA", "1.0", ["1.21.1"], filename="kuma-fabric-1.0.jar", content=jar("kuma", "Kuma"))
    modrinth.version("BALMBALM", "1.1", ["1.21.1"], filename="balm-fabric-1.1.jar", deps=["KUMAKUMA"],
                     content=jar("balm", "Balm", "1.1", needs=["kuma"]))
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "waystones"})[0] == 200
    assert server.start()["state"] == "running"
    server.d.stop_server()
    for name in ("balm-fabric-1.1.jar", "kuma-fabric-1.0.jar"):
        (server.mods / name).unlink()
    assert server.start()["problem"]["title"] == "A mod needs balm, which isn't installed"
    server.add()
    assert server.start()["state"] == "running"
    assert server.jars() == {"waystones-fabric-1.0.jar", "balm-fabric-1.1.jar", "kuma-fabric-1.0.jar"}


def test_one_to_add_and_one_to_put_back(server):
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "balm"})[0] == 200
    assert server.start()["state"] == "running"
    server.d.stop_server()
    (server.mods / "balm-fabric-1.0.jar").unlink()
    (server.mods / "waystones.jar").write_bytes(jar("waystones", "Waystones", needs=["balm", "shogi"]))
    server.start()
    assert server.add()["message"] == ("Added Shogi: it's installed with the next update check or start\n"
                                       "Put back with the next start: Balm")
    assert server.start()["state"] == "running"
    assert server.jars() == {"waystones.jar", "balm-fabric-1.0.jar", "shogi-fabric-1.0.jar"}


def test_one_of_them_cant_be_had(server):
    """Balm is on Modrinth, the other isn't: that's said, what's left is offered, and the start says why nothing went in."""
    (server.mods / "waystones.jar").write_bytes(jar("waystones", "Waystones", needs=["balm", "nowhere"]))
    assert "balm" in server.start()["problem"]["title"]
    r = server.add(expect=400)
    assert "nowhere" in r["error"] and "balm" not in r["error"], r
    p = server.status()["problem"]
    assert p["title"] == "A mod needs nowhere, which isn't installed" and not p.get("fixed"), p
    p = server.start()["problem"]
    assert "nowhere" in p["title"] and "balm" in p["title"], p
    assert "Waystones 1.0 needs nowhere" in p["update"], p


def test_why_a_file_isnt_put_back(server, monkeypatch):
    """Said in a sentence that starts with words, which the page can translate (#550)."""
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "waystones"})[0] == 200
    assert server.start()["state"] == "running"
    server.d.stop_server()
    (server.mods / "balm-fabric-1.0.jar").unlink()
    server.start()
    server.add()

    def busy(keys):
        raise HttpError("https://cdn.modrinth.com/balm.jar", None, "timed out") if keys else None
    monkeypatch.setattr(server.d.m, "put_back", busy)
    assert server.start()["problem"]["update"].startswith("a mod's file couldn't be put back: cdn.modrinth.com took too long")


def test_only_what_was_added_goes_in_with_automatic_updates_off(server, modrinth):
    """With Auto-update off, Add installs the missing mod and updates nothing else."""
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "shogi"})[0] == 200
    assert server.start()["state"] == "running"
    server.d.stop_server()
    configmod.set_value(server.d.m.config.path, "updates", "auto_upgrade", "false")
    server.d.m.reload_config()
    modrinth.version("SHOGISHO", "2.0", ["1.21.1"], filename="shogi-fabric-2.0.jar", content=jar("shogi", "Shogi", "2.0"))
    (server.mods / "doubledoors.jar").write_bytes(jar("doubledoors", "Double Doors", needs=["balm"]))
    assert server.start()["problem"]["cause"] == "missing"
    server.add()
    assert server.start()["state"] == "running"
    assert server.jars() == {"doubledoors.jar", "balm-fabric-1.0.jar", "shogi-fabric-1.0.jar"}
    server.d.stop_server()
    assert server.start()["state"] == "running"  # (once: the next start is a plain one again)
    assert "shogi-fabric-1.0.jar" in server.jars()


def test_a_file_someone_took_away_stays_away_until_add(server):
    """A start or an update check never puts a file back unasked."""
    assert server.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "balm"})[0] == 200
    assert server.start()["state"] == "running"
    server.d.stop_server()
    (server.mods / "balm-fabric-1.0.jar").unlink()
    assert server.start()["state"] == "running"
    assert "balm-fabric-1.0.jar" not in server.jars()


def test_which_installed_mod_is_missing():
    from types import SimpleNamespace as Mod
    from craft_conductor.web import _is_mod
    assert _is_mod(Mod(name="Balm", filename="x.jar"), "balm", "balm")
    assert _is_mod(Mod(name="Cloth Config API", filename="cloth-config-26.1.154-fabric.jar"), "cloth-config", "cloth-config")
    assert _is_mod(Mod(name="Fabric API", filename="fabric-api-0.160.5+26.3.jar"), "fabric-api", "fabric-api")
    assert not _is_mod(Mod(name="Create: Steam 'n' Rails", filename="create-steam-rails-1.0.jar"), "create", "create")
    assert not _is_mod(Mod(name="Create Fabric", filename="Steam_Rails-1.0.jar"), "create", "create")


def test_many_missing_mods_get_a_short_button():
    lines = [f"\t - Mod 'Big' (big) 1.0 requires any version of {x}, which is missing!" for x in ("aa", "bb", "cc", "dd", "aa", "minecraft")]
    p = explain.explain(lines)
    assert p["title"] == "Needed mods aren't installed: aa, bb, cc, dd"
    assert [a["label"] for a in p["actions"]] == ["Add all 4 mods"]
    neo = [f"\tMod ID: '{x}', Requested by: 'create', Expected range: '[1.0,)', Actual version: '[MISSING]'" for x in ("flywheel", "ponder")]
    assert [m["id"] for m in explain.explain(neo)["actions"][0]["mods"]] == ["flywheel", "ponder"]


@pytest.mark.parametrize("mod_id", ["..", ".", "bälm", "x" * 101])
def test_a_mod_id_that_is_no_name_is_not_asked_for(server, monkeypatch, mod_id):
    """The id comes from what a mod's file says: only a plain name goes into the mod site's address."""
    asked = []
    monkeypatch.setattr(server.d.m.providers["modrinth"], "project", lambda x: asked.append(x))
    server.d.problem = {"kind": "start", "time": 0, **explain.missing_problem([{"id": mod_id, "name": mod_id, "line": ""}])}
    assert "invalid mod id" in server.add(expect=400)["error"]
    assert asked == []
