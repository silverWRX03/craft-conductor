"""A server folder that's still being copied into the servers folder isn't started, updated or written in (#753)."""
import json
import os
import shutil
import threading
import time

import pytest

from craft_conductor import config as configmod, locations as locmod
from craft_conductor.hub import HUB_FILE, STILL_ARRIVING, Hub

from test_manager import manager
from test_rehearsal import installed
from test_web import wait_for

ALWAYS = json.dumps([f"{day} 0:00-24:00" for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")])


@pytest.fixture
def copying(tmp_path, make_config, http, modrinth, monkeypatch):
    """A server with hours that are on now and an update waiting for it, to copy in; and ``opened()``: Craft Conductor."""
    cfg, m = installed(make_config, http, modrinth)
    configmod.set_values(cfg.path, "schedule", {"hours": ALWAYS, "hours_on": "true"})
    (cfg.server.dir / "world" / "region").mkdir(parents=True)
    (cfg.server.dir / "world" / "level.dat").write_bytes(b"played for a year")
    (cfg.server.dir / "world" / "region" / "r.0.0.mca").write_bytes(b"a castle")
    monkeypatch.setattr(Hub, "COPY_WAIT", 1.5)
    home, hubs = tmp_path / "home", []

    def opened():
        hub = Hub(home, make_manager=lambda c: manager(c, http, ["1.21.1"]), http=http, tick=0.05)
        hubs.append(hub)
        return hub
    yield cfg.root, home, opened
    for hub in hubs:
        close(hub)


def close(hub):
    hub.stop_requested.set()
    for d in hub.daemons.values():
        d.stop_requested.set()
    for t in list(hub._threads.values()):
        t.join(20)
    for t in threading.enumerate():
        if t.name.startswith("arriving:"):
            t.join(20)


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def put(src, dst, names):
    for name in names:
        (dst / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / name, dst / name)  # (with the original's time, as Explorer does)


def test_a_slow_copy_is_left_alone_until_its_done(copying):
    src, home, opened = copying
    dst = home / "servers" / "mine"
    hub = opened()
    hub.scan()
    names = sorted(files(src), key=str.lower)
    first = [n for n in names if "world" not in n]
    assert "craft-conductor.toml" in first and len(first) > 3
    put(src, dst, first)
    hub.scan()
    want = files(dst)
    for name in [n for n in names if n not in first]:
        for _ in range(3):  # (each file takes its time, but less than COPY_WAIT)
            time.sleep(0.3)
            hub.scan()
        assert "mine" not in hub.daemons and files(dst) == want
        assert [s["problem"] for s in hub.summary() if s["id"] == "mine"] == [STILL_ARRIVING]
        put(src, dst, [name])
        want = files(dst)
    wait_for(lambda: "mine" in hub.daemons, timeout=20)  # (by itself, soon after)
    assert "mine" not in hub.problems and not hub._arriving
    wait_for(lambda: hub.get("mine").state == "running", timeout=30)  # (its hours, now that it's whole)
    assert files(dst)["server/world/level.dat"] == b"played for a year"


def test_one_big_file_that_takes_long(copying):
    """Windows gives it its whole size at once, and its time says nothing until the copy is done."""
    src, home, opened = copying
    dst = home / "servers" / "mine"
    hub = opened()
    hub.scan()
    big = dst / "server" / "world" / "region" / "r.0.0.mca"
    put(src, dst, [n for n in files(src) if not n.endswith(".mca")])
    big.parent.mkdir(parents=True, exist_ok=True)
    with open(big, "wb") as f:
        hub.scan()
        for _ in range(15):
            time.sleep(0.2)
            if os.name != "nt":  # (elsewhere each write gives it a new time)
                f.write(b"x")
                f.flush()
        assert "mine" not in hub.daemons and hub.problems["mine"]["problem"] == STILL_ARRIVING
    wait_for(lambda: "mine" in hub.daemons, timeout=20)


@pytest.mark.skipif(os.name != "nt", reason="Windows' own copy")
def test_a_file_thats_open_to_be_written(tmp_path):
    f = tmp_path / "f"
    f.write_bytes(b"x")
    with open(f, "ab"):
        assert locmod._being_written(str(f))
    with open(f, "rb"):
        assert not locmod._being_written(str(f))
    assert not locmod._being_written(str(f)) and not locmod._being_written(str(tmp_path / "none"))


def test_what_was_here_is_taken_up_at_once_and_a_copy_going_on_isnt(copying):
    src, home, opened = copying
    servers = home / "servers"
    configmod.set_value(src / configmod.CONFIG_NAME, "schedule", "hours_on", "false")
    hub = opened()
    hub.scan()
    shutil.copytree(src, servers / "old")
    hub.scan()
    wait_for(lambda: "old" in hub.daemons, timeout=20)
    close(hub)
    (servers / "old" / "server" / "world" / "level.dat").write_bytes(b"changed a moment ago")
    put(src, servers / "half", ["craft-conductor.toml"])
    hub = opened()
    hub.scan()
    assert list(hub.daemons) == ["old"] and list(hub._arriving) == ["half"]
    wait_for(lambda: "half" in hub.daemons, timeout=20)
    close(hub)
    # Deleted, and copied in again under the same name while Craft Conductor is closed: another folder.
    shutil.rmtree(servers / "old")
    (servers / "between").mkdir()
    put(src, servers / "old", ["craft-conductor.toml"])
    if os.stat(servers / "old").st_ino != hub._hub_file()["taken_up"][str(servers / "old")]:  # (Linux may use a number again)
        hub = opened()
        hub.scan()
        assert "old" not in hub.daemons and "half" in hub.daemons


def test_after_an_update_from_an_earlier_version_all_are_taken_up_at_once(copying):
    src, home, opened = copying
    shutil.copytree(src, home / "servers" / "mine")
    hub = opened()
    hub._save_locations(hub.locations())  # (hub.json is there, without the list)
    hub.scan()
    assert "mine" in hub.daemons and list(hub._hub_file()["taken_up"]) == [str(home / "servers" / "mine")]


@pytest.mark.parametrize("drive", ["there", "away"])
def test_the_first_server_of_all_is_left_alone_too(copying, drive):
    """hub.json is there without the list and without any server: the first-time guide was answered, say, or 0.31.4 never
    had one. But servers whose drive was away when Craft Conductor was opened aren't new."""
    src, home, opened = copying
    hub = opened()
    if drive == "away":
        hub._save_locations({**hub.locations(), "servers": home / "stick" / "servers"})
    else:
        hub._save_locations(hub.locations())
    hub.scan()
    assert ("taken_up" in hub._hub_file()) == (drive == "there")
    if drive == "away":
        shutil.copytree(src, home / "stick" / "servers" / "mine")
        hub.scan()
        assert "mine" in hub.daemons
        return
    put(src, home / "servers" / "mine", ["craft-conductor.toml"])
    hub.scan()
    assert not hub.daemons and list(hub._arriving) == ["mine"]


def test_a_folder_from_long_ago_and_one_thats_taken_away(copying, monkeypatch):
    src, home, opened = copying
    hub = opened()
    hub.scan()
    real = locmod.time.time
    shutil.copytree(src, home / "servers" / "mine")
    look = locmod.Arriving(home / "servers" / "mine", 15)
    assert not look.done()
    with monkeypatch.context() as mp:
        mp.setattr(locmod.time, "time", lambda: real() + 60)
        assert look.done()
        mp.setattr(locmod.time, "time", lambda: real() - 3600)  # (times in the future say nothing: watched instead)
        assert not look.done()
        clock = locmod.time.monotonic
        mp.setattr(locmod.time, "monotonic", lambda: clock() + 20)
        assert look.done()
    hub.COPY_WAIT = 60
    hub.scan()
    assert "mine" in hub.problems
    with pytest.raises(locmod.LocationError, match=r"mine is busy \(being copied in\)"):
        hub.change_locations({"servers": str(home.parent / "elsewhere")}, go=True)
    shutil.rmtree(home / "servers" / "mine")
    wait_for(lambda: not hub.problems and not hub._arriving, timeout=20)


def test_a_mistake_in_its_settings_is_still_said(copying):
    src, home, opened = copying
    hub = opened()
    hub.scan()
    dst = home / "servers" / "mine"
    dst.mkdir(parents=True)
    (dst / configmod.CONFIG_NAME).write_text("[server\n")
    hub.scan()
    wait_for(lambda: "has a problem" in hub.problems.get("mine", {}).get("problem", ""), timeout=20)
    hub.scan()
    assert "has a problem" in hub.problems["mine"]["problem"] and (hub.state_dir / HUB_FILE).exists()
