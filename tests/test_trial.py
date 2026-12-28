"""Try before you buy: which mod broke it, a quick check, and test boots that find culprits."""

from types import SimpleNamespace

from craft_conductor import trial
from craft_conductor.diagnose import diagnose
from craft_conductor.mods.modrinth import ModrinthProvider

from test_hub import login
from test_web import wait_for


def mod(name, filename):
    return SimpleNamespace(name=name, filename=filename)


def test_diagnosis_names_the_mod(tmp_path):
    mods = [mod("Sodium", "sodium-0.6.jar"), mod("Create", "create-6.0.jar"), mod("Lithium", "lithium.jar")]
    fabric = ["Incompatible mods found!", "A potential solution has been determined:",
              "\t - Remove mod 'Sodium' (sodium) 0.6.0 from your mods folder."]
    d = diagnose(fabric, None, mods)
    assert [s.name for s in d.suspects] == ["Sodium"] and "sodium" in d.summary.lower()
    neo = ["Missing or unsupported mandatory dependencies:",
           "\tMod ID: 'flywheel', Requested by: 'create', Expected range: '[1.0,)', Actual version: '[MISSING]'"]
    assert [s.name for s in diagnose(neo, None, mods).suspects] == ["Create"]  # it's Create that can't load
    stack = ["java.lang.NoSuchMethodError: foo", "\tat me.jellysquid.Lithium.x(Lithium.java:3) [lithium.jar:?]",
             "\tat net.minecraft.Server.run(Server.java:1) [server.jar:?]"]
    assert [s.name for s in diagnose(stack, None, mods).suspects] == ["Lithium"]  # server.jar isn't a mod
    # a crash report written during the boot
    sd = tmp_path / "server"
    (sd / "crash-reports").mkdir(parents=True)
    (sd / "crash-reports" / "crash-2026-01-01_00.00.00-server.txt").write_text(
        "---- Minecraft Crash Report ----\nSuspected Mods: Create (create), Lithium (lithium)\n")
    d = diagnose(["something went wrong"], sd, mods, since=0)
    assert {s.name for s in d.suspects} == {"Create", "Lithium"}
    assert diagnose(["Done (1.2s)! For help"], None, mods).suspects == []


def test_two_files_with_the_same_mod_the_one_that_was_loaded_is_named(tmp_path):
    """#814: a modpack's Controlify 4.1.0 and another project's 2.5.2 have the same mod id. NeoForge loads the newest, and
    the one named was the first by its file name."""
    import json
    import zipfile
    sd = tmp_path / "server"
    (sd / "mods").mkdir(parents=True)
    files = {"Controlify-2.5.2.jar": ("Controller profiles", "2.5.2"), "controlify-4.1.0+mc26.2-universal.jar": ("Controller support", "4.1.0+26.2")}
    for name, (_, version) in files.items():
        with zipfile.ZipFile(sd / "mods" / name, "w") as z:
            z.writestr("fabric.mod.json", json.dumps({"id": "controlify", "name": "Controlify", "version": version}))
    mods = [SimpleNamespace(name=n, filename=f, version_number=v) for f, (n, v) in files.items()]
    failed = "Suspected Mods: Controlify (controlify)"
    chose = "[12:00:00] [main/INFO]: Found 2 mod files for modid controlify, selecting {} as it is the most recent based on version data:"
    named = lambda *lines, mods=mods: [(s.name, s.filename) for s in diagnose([*lines, failed], sd, mods).suspects]  # noqa: E731
    old, new = files
    assert named(chose.format(new)) == named(f"\tMod file: E:/s/server/mods/{new}") == [("Controller support", new)]
    assert named(chose.format(old)) == [("Controller profiles", old)]  # (what the loader says counts)
    assert named() == [("Controller support", new)]  # (it doesn't say: the newest one)
    assert named(chose.format(new), mods=()) == [("Controlify", new)]  # (your own files)


def test_quitting_stops_a_mod_test_s_server(hub_env, monkeypatch):
    """Quitting Craft Conductor while a mod test is booting its throwaway server stops that server too:
    it's a process of its own, which used to keep running afterwards (its port, its memory)."""
    import os
    import signal
    import conftest
    from craft_conductor.daemon import pid_alive
    from craft_conductor.hub import hub_pid_path
    # (slow to start, and it says where it runs; like Minecraft, it still stops when told to)
    starting = ("import os, sys, pathlib, threading, time\n"
                "pathlib.Path('server.pid').write_text(str(os.getpid()))\n"
                "def _watch():\n"
                "    for _line in sys.stdin:\n"
                "        if _line.strip() == 'stop':\n"
                "            os._exit(0)\n"
                "threading.Thread(target=_watch, daemon=True).start()\n")
    slow = conftest.FAKE_SERVER.replace("import sys, pathlib\n", starting).replace(
        'print("[12:00:00] [Server thread/INFO]: Done', 'time.sleep(120)\nprint("[12:00:00] [Server thread/INFO]: Done', 1)
    assert slow != conftest.FAKE_SERVER
    monkeypatch.setattr(conftest, "FAKE_SERVER", slow)  # (the test's server: slow to start)
    hub, c = hub_env
    login(c)
    status, r, _ = c.post("/api/hub/trial", {"loader": "fabric", "minecraft": "1.21.1", "mods": ["goodmod"]})
    assert status == 200, r
    pid_file = hub.state_dir / "trials" / r["id"] / "server" / "server.pid"
    wait_for(lambda: pid_file.exists() and pid_file.read_text().strip(), timeout=60)
    pid = int(pid_file.read_text())
    try:
        assert pid_alive(pid)
        hub.stop_requested.set()  # (Quit)
        wait_for(lambda: not hub_pid_path(hub.home).exists(), timeout=90)
        wait_for(lambda: not pid_alive(pid), timeout=15)
    finally:
        if pid_alive(pid):
            os.kill(pid, signal.SIGTERM)


def test_quick_check_finds_declared_conflicts(http, modrinth):
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    modrinth.project("BBB", "grumpy", "Grumpy Mod")
    modrinth.version("BBB", "1.0", ["1.21.1"])
    modrinth.versions["BBB"][-1]["dependencies"].append({"project_id": "AAA", "dependency_type": "incompatible"})
    modrinth._publish("BBB")
    modrinth.project("OLD", "oldmod", "Old Mod")
    modrinth.version("OLD", "1.0", ["1.20.1"])
    r = trial.check(ModrinthProvider(http), ("fabric",), "1.21.1", ["goodmod", "grumpy", "oldmod"])
    assert not r["ok"]
    assert r["conflicts"] == [{"mods": ["Good Mod", "Grumpy Mod"], "reason": "Grumpy Mod says it doesn't work with Good Mod"}]
    assert r["problems"] == [{"mod": "Old Mod", "reason": "no fabric build for Minecraft 1.21.1"}]
    assert trial.check(ModrinthProvider(http), ("fabric",), "1.21.1", ["goodmod"])["ok"]


def test_test_boot_finds_the_culprit(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    modrinth.project("BBB", "othermod", "Other Mod")
    modrinth.version("BBB", "1.0", ["1.21.1"])
    modrinth.project("CRA", "crashmod", "Crash Mod")
    modrinth.version("CRA", "1.0", ["1.21.1"], filename="crash-1.0.jar")
    body = {"loader": "fabric", "minecraft": "1.21.1", "mods": ["goodmod", "crashmod", "othermod"], "bisect": True}
    status, r, _ = c.post("/api/hub/trial", body)
    assert status == 200, r
    assert c.post("/api/hub/trial", body)[0] == 409  # one at a time
    wait_for(lambda: c.get(f"/api/hub/trial?id={r['id']}")[1]["state"] != "running", timeout=60)
    t = c.get(f"/api/hub/trial?id={r['id']}")[1]
    assert t["state"] == "done", t
    res = t["result"]
    assert res["bisected"] and not res["ok"]
    assert sorted(res["working"]) == ["goodmod", "othermod"]
    assert [o["id"] for o in res["outliers"]] == ["crashmod"] and "Crash Mod" in res["outliers"][0]["reason"]
    assert "Crash Mod" in (res["diagnosis"] or {}).get("summary", "")
    wait_for(lambda: not (hub.state_dir / "trials" / r["id"]).exists(), timeout=15)  # cleaned up (just after "done")

    # Without bisect: just the verdict. And a quick test of an existing server's mods.
    status, r, _ = c.post("/api/hub/trial", {"server": "alpha"})
    wait_for(lambda: c.get(f"/api/hub/trial?id={r['id']}")[1]["state"] != "running", timeout=60)
    assert c.get(f"/api/hub/trial?id={r['id']}")[1]["result"]["ok"]
    assert c.post("/api/servers/alpha/mods/check")[1]["ok"]
    assert c.post("/api/hub/mods/check", {"loader": "fabric", "minecraft": "1.21.1", "mods": ["goodmod", "crashmod"]})[1]["ok"]


def test_backups_made_in_the_same_second_are_both_kept(tmp_path):
    from craft_conductor import backup
    sd = tmp_path / "server"
    sd.mkdir()
    (sd / "a.txt").write_text("a")
    first = backup.create(sd, tmp_path / "b", "same", [])
    second = backup.create(sd, tmp_path / "b", "same", [])
    assert first != second and first.exists() and second.exists()
    assert backup.list_backups(tmp_path / "b") == [first, second]  # still in order


def test_check_runs_in_the_background_and_survives_a_slow_modrinth(hub_env, modrinth):
    from craft_conductor.http import HttpError
    from craft_conductor.mods.modrinth import API
    hub, c = hub_env
    login(c)
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    modrinth.project("SLO", "slowmod", "Slow Mod")
    hub.http.json[f"{API}/project/SLO/version"] = HttpError(
        f"{API}/project/SLO/version", None, "request failed: The read operation timed out")
    body = {"loader": "fabric", "minecraft": "1.21.1", "mods": ["goodmod", "slowmod"]}
    # answered straight away (as before), with the slow mod reported rather than failing it all
    r = c.post("/api/hub/mods/check", body)[1]
    assert [m["name"] for m in r["mods"]] == ["Good Mod"]
    assert r["problems"] == [{"mod": "slowmod", "reason": "couldn't check it: api.modrinth.com took too long to "
                                                          "answer; check your internet connection and try again"}]
    # in the background, with progress
    status, started, _ = c.post("/api/hub/mods/check", {**body, "background": True})
    assert status == 200 and started["id"]
    wait_for(lambda: c.get(f"/api/hub/mods/check?id={started['id']}")[1]["state"] != "running")
    job = c.get(f"/api/hub/mods/check?id={started['id']}")[1]
    assert job["state"] == "done" and job["done"] == job["total"] == 2
    assert job["result"]["problems"] == r["problems"]
    assert c.get("/api/servers/alpha/mods/check")[0] == 404  # (POST only)
    assert c.get("/api/hub/mods/check?id=nope")[0] == 404


def test_a_failed_download_is_explained_not_an_internal_error(hub_env):
    from craft_conductor.http import HttpError
    from craft_conductor.mods.modrinth import API
    hub, c = hub_env
    login(c)
    url = f"{API}/project/x1/version"
    hub.http.json[f"{API}/project/x1"] = {"id": "x1", "slug": "x1", "title": "X"}
    hub.http.json[url] = HttpError(url, None, "request failed: The read operation timed out")
    status, body, _ = c.get("/api/hub/mods/requires?id=x1&loader=fabric&version=1.21.1")
    assert status == 502 and body["error"].startswith("api.modrinth.com took too long")


def test_a_mod_with_a_huge_history_falls_back_to_one_versions_builds(http, modrinth):
    """Modrinth can time out (HTTP 408) sending all of Fabric API's builds; ask for fewer."""
    import json
    import urllib.parse
    from craft_conductor.config import ModSpec
    from craft_conductor.http import HttpError
    modrinth.project("P7dR8mSH", "fabric-api", "Fabric API")
    modrinth.version("P7dR8mSH", "0.100", ["1.21.1"])
    full = f"{API_URL}/project/P7dR8mSH/version?" + urllib.parse.urlencode({"loaders": json.dumps(["fabric"])})
    http.json[full] = HttpError(full, 408, "HTTP 408")
    f = ModrinthProvider(http).resolve(ModSpec("modrinth", "fabric-api"), "1.21.1", ("fabric",), "release")
    assert f.version_number == "0.100"


API_URL = "https://api.modrinth.com/v2"
