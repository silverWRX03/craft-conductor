"""Deleting a server while another program has one of its files open, and a deletion that stops halfway (#756)."""

import os
import shutil
import subprocess
import sys
import threading

import pytest

from craft_conductor import removal
from craft_conductor.hub import Hub, discover_servers

from test_access import owner_ready
from test_hub import login
from test_remote import invite

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to delete an open file")


@pytest.fixture
def server(hub_env):
    hub, c = hub_env
    login(c)
    _fill(hub.get("alpha").m.config)
    return hub, c, hub.get("alpha").m.config.root


def _fill(cfg):
    region = cfg.server.dir / "world" / "region"
    region.mkdir(parents=True, exist_ok=True)
    for i in range(4):
        (region / f"r.{i}.0.mca").write_bytes(b"world")
    cfg.backups.dir.mkdir(parents=True, exist_ok=True)
    (cfg.backups.dir / "20260101-000000-a.tar.gz").write_bytes(b"backup")


def _files(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".craft-conductor" not in p.parts}


def _delete(c, sid="alpha", files=True):
    status, body, _ = c.post("/api/hub/delete", {"id": sid, "delete_files": files})
    return status, body.get("error") or body["message"]


def _listed(hub, sid="alpha"):
    hub.scan()
    return next((s for s in hub.summary() if s["id"] == sid), None)


@WINDOWS
@pytest.mark.parametrize("held", ["server/world/region/r.2.0.mca", "craft-conductor.toml", "backups/20260101-000000-a.tar.gz"])
def test_nothing_is_deleted_while_a_file_is_open(server, held):
    hub, c, root = server
    d, before = hub.get("alpha"), _files(root)
    with open(root / held, "rb"):
        status, said = _delete(c)
    assert status == 400 and said.startswith("nothing was deleted: ") and said.endswith(" Close it there, then try again.")
    assert held.split("/")[-1] in said and str(root) not in said
    assert _files(root) == before and hub.get("alpha") is d and _listed(hub)["state"] == "stopped"
    assert _delete(c) == (200, "deleted, with its world, mods and backups") and not root.exists() and _listed(hub) is None


@WINDOWS
def test_nothing_is_deleted_while_a_command_window_is_in_its_folder(server):
    hub, c, root = server
    before = _files(root)
    p = subprocess.Popen([sys.executable, "-c", "print(1, flush=True); input()"], cwd=root / "server", stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        p.stdout.readline()
        status, said = _delete(c)
    finally:
        p.communicate(b"\n", timeout=30)
    assert status == 400 and "the folder alpha\\server is open in another program" in said and _files(root) == before
    assert _delete(c)[0] == 200


@WINDOWS
def test_a_hold_of_a_second_is_waited_out(server):
    hub, c, root = server
    f = open(root / "server/world/region/r.1.0.mca", "rb")
    threading.Timer(1, f.close).start()
    assert _delete(c)[0] == 200 and not root.exists()


@pytest.fixture
def stuck(monkeypatch):
    """One file can't be deleted, though nothing had it open just before."""
    real, name = removal.rmtree, ["r.2.0.mca"]

    def rmtree(path, *a, **kw):
        there = [p for p in path.rglob("*") if p.name in name]
        if not there:
            return real(path, *a, **kw)
        for p in path.rglob("*"):
            if p.is_file() and p not in there:
                p.unlink()
        raise PermissionError(13, "in use", str(there[0]))
    monkeypatch.setattr(removal, "rmtree", rmtree)
    monkeypatch.setattr(removal.time, "sleep", lambda s: None)
    clock = iter(range(0, 10 ** 6, 2))
    monkeypatch.setattr(removal, "time", type("Clock", (), {"monotonic": staticmethod(lambda: next(clock)), "sleep": staticmethod(lambda s: None)}))
    return name


@pytest.mark.parametrize("where", ["servers folder", "elsewhere"])
def test_what_is_left_can_be_deleted_from_the_list(server, stuck, tmp_path, where):
    hub, c, root = server
    sid = "alpha"
    if where == "elsewhere":
        sid, root = "beta", shutil.copytree(root, tmp_path / "far" / "beta", ignore=shutil.ignore_patterns(".craft-conductor"))
        (root / "mine.txt").write_text("not the server's")
        hub._update_hub_file(lambda data: data.__setitem__("extra", [str(root)]))
        hub.scan()
        assert _listed(hub, sid)["state"] == "stopped"
    status, said = _delete(c, sid)
    assert status == 400 and said.startswith("Only a part of this server is deleted: ") and "r.2.0.mca couldn't be." in said
    now = _listed(hub, sid)
    assert now["state"] == "unavailable" and now["problem"] == said and now["partly_deleted"] and str(root) not in said
    assert sid not in hub.daemons and sid not in discover_servers(hub.home, hub._hub_file(), hub.servers_dir)
    assert c.post(f"/api/servers/{sid}/server/start")[0] == 404

    again = Hub(hub.home, make_manager=hub.make_manager, http=hub.http)  # (Craft Conductor was started anew)
    assert next(s for s in again.summary() if s["id"] == sid)["problem"] == said
    assert _delete(c, sid) == (400, said)
    stuck.clear()
    assert _delete(c, sid) == (200, "deleted, with its world, mods and backups")
    assert _listed(hub, sid) is None and "deleting" not in hub._hub_file()
    assert _files(root) == {"mine.txt"} if where == "elsewhere" else not root.exists()


def test_a_whole_server_put_there_since_is_not_touched(server, stuck):
    hub, c, root = server
    toml = (root / "craft-conductor.toml").read_text(encoding="utf-8")
    assert _delete(c)[0] == 400 and _listed(hub)["partly_deleted"]
    stuck.clear()
    (root / "craft-conductor.toml").write_text(toml, encoding="utf-8")
    left = _files(root)
    with pytest.raises(RuntimeError, match="no server with that id"):
        hub._delete_rest("alpha", True)
    assert _files(root) == left and "deleting" not in hub._hub_file()
    assert _listed(hub)["state"] == "stopped"


def test_the_rest_can_be_kept(server, stuck):
    hub, c, root = server
    assert _delete(c)[0] == 400
    assert _delete(c, files=False) == (200, f"removed from the list; its files are still in {root}")
    assert _listed(hub) is None and _files(root) == {"server/world/region/r.2.0.mca"}


def test_only_who_may_delete_it_gets_the_button(hub_env, stuck):
    hub, c = hub_env
    owner_ready(hub, c)
    _fill(hub.get("alpha").m.config)
    may, sees = (invite(hub, c, name, {"alpha": grants})[0] for name, grants in
                 (("Robin", ["status.view", "server.delete"]), ("Kim", ["status.view"])))
    assert _delete(c)[0] == 400
    for person, allowed in ((may, True), (sees, False)):
        answer = person.get("/api/hub")[1]
        card = next(s for s in answer["servers"] if s["id"] == "alpha")
        assert card["partly_deleted"] and "folder" not in card
        assert ("server.delete" in answer["access"]["alpha"]) == allowed
    assert _delete(sees)[0] == 403
    stuck.clear()
    assert _delete(may)[0] == 200


def test_settings_that_cannot_be_deleted_leave_the_server_as_it_was(server, monkeypatch):
    hub, c, root = server
    before, real = _files(root), removal.delete

    def delete(path, wait=5.0):
        if path.name == "craft-conductor.toml":
            raise PermissionError(13, "in use", str(path))
        real(path, wait)
    monkeypatch.setattr(removal, "delete", delete)
    status, said = _delete(c)
    assert status == 400 and said.startswith("nothing was deleted: craft-conductor.toml is open")
    assert _files(root) == before and _listed(hub)["state"] == "stopped" and "deleting" not in hub._hub_file()
