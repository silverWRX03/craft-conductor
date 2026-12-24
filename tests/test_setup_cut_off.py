"""A setup that was cut off, or failed, after everything was installed: the server can be used, from its Dashboard (#623)."""

import time

from craft_conductor import backup, setup as setupmod

from test_hub import login
from test_web import wait_for


def start(c, d, sid):
    assert c.post(f"/api/servers/{sid}/server/start", {})[0] == 200
    wait_for(lambda: not d.job, 60)
    assert d.state == "running", d.last_job
    d.stop_server()


def test_cut_off_at_its_last_moment(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    start(c, d, "alpha")
    (d.m.server_dir / "world").mkdir(exist_ok=True)
    (d.m.server_dir / "world" / "level.dat").write_bytes(b"mine")
    setupmod.mark_pending(d.m.config.root)  # (what's on the disk then: everything installed, and the mark still there)
    wait_for(lambda: not d.setup_pending, 20)
    assert c.get("/api/servers/alpha/status")[1]["setup_pending"] is False  # (the page leaves its Setup page by this)
    assert c.post("/api/servers/alpha/setup", {"loader": "fabric", "minecraft": "1.21.1", "accept_eula": True, "replace_world": True})[0] == 409
    assert (d.m.server_dir / "world" / "level.dat").read_bytes() == b"mine"
    start(c, d, "alpha")


def test_failed_after_the_install(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    seen = {}

    def disk_trouble(*a, **kw):
        d = next(d for sid, d in hub.daemons.items() if sid != "alpha")
        time.sleep(0.6)  # (some rounds of its loop: a setup that's still going isn't over)
        seen["pending while it runs"] = d.setup_pending
        raise OSError("the backups can't be read")
    with monkeypatch.context() as mp:
        mp.setattr(backup, "prune", disk_trouble)
        sid = c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "mods": ["goodmod"], "accept_eula": True})[1]["id"]
        d = hub.get(sid)
        wait_for(lambda: d.last_job and not d.job, 60)
    assert not d.last_job["ok"] and "the backups can't be read" in d.last_job["message"], d.last_job
    assert seen == {"pending while it runs": True}
    assert d.m.lock.installed and not d.setup_pending
    start(c, d, sid)


def test_a_setup_that_installed_nothing_is_tried_again(hub_env):
    hub, c = hub_env
    login(c)
    sid = c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Third", "mods": ["no-such-mod"], "accept_eula": True})[1]["id"]
    d = hub.get(sid)
    wait_for(lambda: d.last_job and not d.job, 60)
    time.sleep(0.6)
    assert not d.last_job["ok"] and not d.m.lock.installed and d.setup_pending
