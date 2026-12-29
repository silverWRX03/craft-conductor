"""A server's setup failed and is opened again (#613): everything chosen the first time comes back in the form, and
what isn't changed stays as it was. Nothing goes over the internet: Modrinth is the tests' stand-in."""
import dataclasses
import errno
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import threading
import types
import unicodedata
import zipfile
from pathlib import Path

import pytest

from craft_conductor import access, backup, clientpack, config as configmod, curseforgepack, packupdate, private, reach, setup as setupmod, transfer, world

from craft_conductor.daemon import Daemon
from craft_conductor.hub import Hub
from craft_conductor import http as http_module
from craft_conductor.http import HttpError
from craft_conductor.manager import LeftRunning, Manager
from craft_conductor.players import MOJANG_PROFILE
from craft_conductor.properties import read_properties, write_properties

from test_access import owner_ready
from test_curseforgepack import PACK_URL, _sha1, _zip, serve_pack
from test_hub import login
from test_manager import manager
from test_pack_update import build, publish
from test_remote import invite
from test_web import Client, wait_for
from test_world import level_dat, zip_bytes

SLOW = 60
WORLD = level_dat(name="Our Castle", version="1.21.1")
OTHER = level_dat(name="Other", version="1.21.1")


class Setup:
    """The control panel, and a server whose setup fails while the mod site is down (``is_down``; "late": only after its
    modpack, whitelist and world were put in)."""

    def __init__(self, hub, c, http, monkeypatch):
        self.hub, self.c, self.http, self.sid = hub, c, http, None
        self.is_down = False
        get_json = http.get_json

        def answer(url, *a, **kw):
            if self.is_down is True and "modrinth" in url:
                raise HttpError(url, 0, "timed out")
            return get_json(url, *a, **kw)
        monkeypatch.setattr(http, "get_json", answer)
        check_only = Daemon.check_only

        def check(d):   # (what comes after the modpack and the world, for a server without mods too)
            if self.is_down:
                raise HttpError("https://api.modrinth.com/v2/project", 0, "timed out")
            return check_only(d)
        monkeypatch.setattr(Daemon, "check_only", check)
        login(c)

    def upload(self, filename="Castle.zip", data=None):
        status, r, _ = self.c.post(f"/api/hub/stage?filename={filename}", raw=data or zip_bytes({"Castle/level.dat": WORLD}))
        assert status == 200, r
        return r["id"]

    def other(self):
        return self.upload("Other.zip", zip_bytes({"level.dat": OTHER}))

    def wait(self):
        wait_for(lambda: self.hub.get(self.sid).job is None and self.hub.get(self.sid).last_job, SLOW)
        return self.hub.get(self.sid).last_job

    def first_try(self, down=True, **body):
        """Create a new server, while the mod site is down: its setup fails."""
        self.is_down = down
        status, r, _ = self.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, **body})
        assert status == 200, r
        self.sid = r["id"]
        assert not self.wait()["ok"] and self.hub.get(self.sid).setup_pending
        self.is_down = False
        return self

    def take_up(self, copy):
        """A copy of a server's folder becomes a server (named ``sid``). Craft Conductor looks for new folders all the time:
        under its lock, or it takes up one that's only half there."""
        with self.hub._lock:
            shutil.copytree(copy, root := self.hub.home / "servers" / self.sid)
            self.hub._attach(self.sid, root)
        return root

    def restart(self):
        """Craft Conductor closed and opened again."""
        old = self.hub
        old.stop_requested.set()
        wait_for(lambda: not (old.home / ".craft-conductor" / "hub.pid").exists(), SLOW)
        self.hub = Hub(old.home, make_manager=lambda cfg: manager(cfg, self.http, ["1.21.1"]), http=self.http, tick=0.1)
        self.hub.web.port = 0
        self.thread = threading.Thread(target=self.hub.run, daemon=True)
        self.thread.start()
        wait_for(lambda: self.hub.ui is not None and self.hub.ui.httpd is not None, SLOW)
        self.c = Client(self.hub.ui.url.rstrip("/"))
        login(self.c)
        return self

    def current(self):
        return self.c.get(f"/api/servers/{self.sid}/setup")[1]["current"]

    def again(self, **body):
        """Create my server, pressed on the server's own setup page; what it answered."""
        self.hub.get(self.sid).last_job = None
        return self.c.post(f"/api/servers/{self.sid}/setup", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, **body})

    @property
    def server(self):
        return self.hub.get(self.sid).m.server_dir

    @property
    def root(self):
        return self.hub.get(self.sid).m.config.root

    def level(self, folder="world"):
        path = self.server / folder / "level.dat"
        return path.read_bytes() if path.exists() else None

    def worlds(self):
        return sorted(p.parent.name for p in self.server.glob("*/level.dat"))


@pytest.fixture
def setup(hub_env, http, monkeypatch):
    s = Setup(*hub_env, http, monkeypatch)
    yield s
    if s.hub is not hub_env[0]:
        s.hub.stop_requested.set()
        s.thread.join(30)


@pytest.mark.parametrize("restarted", [False, True])
def test_an_imported_world_that_wasnt_brought_in_yet_is_brought_in(setup, restarted):
    """The modpack's download failed before the world was copied. The page then doesn't send the world again (it takes
    it to be in the server): the server was made with a new world, without a word."""
    setup.first_try(modpack_version="PACKV001", world=setup.upload())
    assert setup.level() is None
    if restarted:
        setup.restart()
    status, r, _ = setup.again(port=25599)   # (as the page sends it: no world, and no other one chosen; the pack taken off)
    assert status == 200, r
    job = setup.wait()
    assert job["ok"], job["message"]
    assert setup.level() == WORLD
    # Done: nothing of it is kept.
    root = setup.hub.get(setup.sid).m.config.root
    assert not setupmod.pending_path(root).exists() and setupmod.kept_world(root) is None


def test_the_world_to_bring_in_is_shown_and_kept(setup):
    """...by its name, on the setup page; the upload is kept with the unfinished server (the uploads' own folder is
    cleared of ones a day old)."""
    choice = setup.upload()
    setup.first_try(modpack_version="PACKV001", world=choice)
    assert list(setup.hub.staging_dir.glob("*/*.zip")) == []
    setup.restart()
    assert setup.current()["world"] == {"world": choice, "name": "Castle", "version": "1.21.1", "mods": [], "older_ok": False}
    root = setup.hub.get(setup.sid).m.config.root
    assert setupmod.kept_world(root).name == "Castle.zip"
    setup.is_down = True   # (it fails once more: still there)
    assert setup.again(port=25599, modpack_version="PACKV001", world=choice)[0] == 200 and not setup.wait()["ok"]
    assert setupmod.kept_world(root).name == "Castle.zip" and setup.current()["world"]["name"] == "Castle"
    setup.hub.delete(setup.sid, delete_files=True)
    assert not root.exists()


def test_a_world_that_isnt_there_any_more_stops_the_next_try(setup):
    setup.first_try(modpack_version="PACKV001", world=setup.upload())
    root = setup.hub.get(setup.sid).m.config.root
    setupmod.kept_world(root).unlink()
    status, r, _ = setup.again(port=25599)
    assert status == 400 and "the uploaded world isn't here any more" in r["error"]
    assert setup.hub.get(setup.sid).setup_pending and setup.hub.get(setup.sid).last_job is None
    # A new world, once that's what was chosen.
    assert setup.again(port=25599, replace_world=True)[0] == 200 and setup.wait()["ok"]
    assert setup.level() is None


def on_another_drive(monkeypatch, copytree=None):
    """The servers' folder on another drive than Craft Conductor's own: a folder can't just be renamed there."""
    rename = setupmod.os.rename

    def other_drive(a, b):
        if str(b).endswith(".part") or not str(a).endswith(".part"):
            raise OSError(18, "Invalid cross-device link")
        return rename(a, b)
    monkeypatch.setattr(setupmod, "os", types.SimpleNamespace(**{**vars(setupmod.os), "rename": other_drive}))
    if copytree:
        monkeypatch.setattr(setupmod, "shutil", types.SimpleNamespace(**{**vars(setupmod.shutil), "copytree": copytree}))


def test_the_world_is_kept_on_another_drive_too(setup, monkeypatch):
    on_another_drive(monkeypatch)
    setup.first_try(modpack_version="PACKV001", world=setup.upload())
    assert setupmod.kept_world(setup.hub.get(setup.sid).m.config.root).name == "Castle.zip"
    assert not list(setup.hub.staging_dir.glob("*/*.zip"))
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"] and setup.level() == WORLD


def test_no_room_for_the_world_is_said_and_stops_the_setup(setup, monkeypatch):
    with monkeypatch.context() as m:
        on_another_drive(m)
        m.setattr("craft_conductor.safearchive.free_bytes", lambda path: 1000)
        setup.first_try(world=setup.upload())
        assert "there isn't enough free disk space for that world" in setup.hub.get(setup.sid).last_job["message"]
        # Still no room: the next try stops too, and never makes a new world.
        assert setup.again(port=25599)[0] == 200 and not setup.wait()["ok"] and setup.level() is None
        assert setup.current()["world"]["name"] == "Castle"
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"] and setup.level() == WORLD


def test_half_a_copy_is_never_taken_for_the_world(setup, monkeypatch):
    """Craft Conductor (or the computer) stopped halfway: what's there of the copy is left behind."""
    def cut_off(src, dst):
        dst.mkdir()
        (dst / "Castle.zip").write_bytes(b"PK half")
        raise SystemExit   # (nothing after it runs)
    with monkeypatch.context() as m:
        on_another_drive(m, cut_off)
        root = setup.hub.home / "servers" / "cut"
        setupmod.pending_path(root).parent.mkdir(parents=True)
        setupmod.mark_pending(root)
        choice = setup.upload()
        spec = setupmod.SetupSpec.from_dict({"accept_eula": True, "world": choice})
        spec.world_source = setup.hub.world_source(choice)
        with pytest.raises(SystemExit):
            setupmod.configure(root, spec)
    assert setupmod.noted(root)["world"]["name"] == "Castle"
    assert setupmod.kept_world(root) is None   # (so the upload itself is used, which is all there)
    spec.world_source = setup.hub.world_source(choice)
    setupmod.configure(root, spec)
    folder = setupmod.kept_world(root).parent.parent
    assert [p.name for p in folder.rglob("*")] == [choice, "Castle.zip"]
    assert world.inspect_zip(setupmod.kept_world(root))["name"] == "Our Castle"


def test_a_backup_or_an_export_doesnt_carry_the_upload(setup, tmp_path):
    setup.first_try(modpack_version="PACKV001", world=setup.upload())
    m = setup.hub.get(setup.sid).m
    assert setupmod.kept_world(m.config.root)
    exported = transfer.export(m, tmp_path / "s.craft-conductor.zip", include_backups=True)
    with zipfile.ZipFile(exported) as z:
        assert z.namelist() and not [n for n in z.namelist() if "Castle" in n or "setup-" in n]
    with tarfile.open(backup.create(m.server_dir, tmp_path / "backups", "x", [])) as t:
        assert t.getnames() and not [n for n in t.getnames() if "Castle" in n or "setup-" in n]


def test_another_world_takes_the_first_ones_place(setup):
    setup.first_try(modpack_version="PACKV001", world=setup.upload())
    second = setup.other()
    setup.is_down = True
    assert setup.again(port=25599, modpack_version="PACKV001", world=second, replace_world=True)[0] == 200 and not setup.wait()["ok"]
    folder = setupmod.kept_world(setup.hub.get(setup.sid).m.config.root).parent.parent
    assert [p.name for p in folder.rglob("*.zip")] == ["Other.zip"] and setup.current()["world"]["name"] == "Other"
    setup.is_down = False
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"]
    assert setup.level() == OTHER


def test_a_singleplayer_world_is_only_read(setup, tmp_path, monkeypatch):
    save = tmp_path / "saves" / "My Castle"
    save.mkdir(parents=True)
    (save / "level.dat").write_bytes(WORLD)
    monkeypatch.setattr("craft_conductor.world.find_save", lambda sid, sources=None: save)
    setup.first_try(modpack_version="PACKV001", world="save:" + "a" * 16)
    assert setup.current()["world"]["name"] == "Our Castle"
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"]
    assert setup.level() == WORLD and [p.name for p in save.iterdir()] == ["level.dat"]


# ------------------------------------------------------------------ the world, brought in by the first try
def pack(http, modrinth, **files):
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")],
            {f"overrides/{k}": v for k, v in files.items()})
    return {"modpack_version": "PACKV001", "port": 25599}


@pytest.mark.parametrize("how", ["on the page", "by a modpack"])
def test_the_world_goes_along_when_its_folder_gets_another_name(setup, http, modrinth, how):
    """The first try had brought it in, in `world`; the next one's server looks in another folder, and made a new world there."""
    setup.first_try(port=25599, world=setup.upload(data=zip_bytes({"Castle/level.dat": WORLD, "Castle/region/r.0.0.mca": b"r"})))
    assert setup.level() == WORLD
    (setup.server / "world_nether" / "DIM-1").mkdir(parents=True)   # (as a Paper server's test start leaves them)
    (setup.server / "world_nether" / "DIM-1" / "r.mca").write_bytes(b"n")
    sent = {"port": 25599, "properties": {"level-name": "castle"}} if how == "on the page" else \
        pack(http, modrinth, **{"server.properties": "level-name=castle\n"})
    assert setup.again(**sent)[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    assert setup.level("castle") == WORLD and setup.worlds() == ["castle"]
    assert (setup.server / "castle" / "region" / "r.0.0.mca").read_bytes() == b"r"
    assert (setup.server / "castle_nether" / "DIM-1" / "r.mca").read_bytes() == b"n" and not (setup.server / "world_nether").exists()


def test_a_modpacks_files_for_the_world_go_in_with_the_persons_own(setup, http, modrinth):
    """Setup said "...\\world already exists" and failed; the next try made a new world."""
    mine = {"Castle/level.dat": WORLD, "Castle/datapacks/both.zip": b"mine"}
    sent = pack(http, modrinth, **{"world/datapacks/p.zip": "pack", "world/datapacks/both.zip": "pack", "world/serverconfig/a.toml": "pack"})
    setup.first_try("late", **sent, world=setup.upload(data=zip_bytes(mine)))
    for n in (1, 2, 3):   # (it's put in again at each try)
        if n > 1:
            setup.is_down = "late" if n == 2 else False
            assert setup.again(**sent)[0] == 200 and setup.wait()["ok"] is (n == 3)
        assert setup.level() == WORLD and setup.worlds() == ["world"]
        folder = setup.server / "world"
        assert [(folder / p).read_bytes() for p in ("datapacks/p.zip", "datapacks/both.zip", "serverconfig/a.toml")] == [b"pack", b"mine", b"pack"]
    assert sorted(p.name for p in setup.server.iterdir() if "world" in p.name) == ["world"]


def test_a_modpacks_own_world_gives_way_to_the_persons(setup, http, modrinth):
    """...and is never written over it at the next try."""
    sent = pack(http, modrinth, **{"world/level.dat": "the pack's", "world/region/r.9.9.mca": "the pack's", "world/datapacks/p.zip": "pack"})
    setup.first_try("late", **sent)
    assert setup.level() == b"the pack's"
    setup.is_down = "late"
    assert setup.again(**sent, world=setup.upload())[0] == 200 and not setup.wait()["ok"]
    assert setup.level() == WORLD
    setup.is_down = False
    assert setup.restart().again(**sent)[0] == 200 and setup.wait()["ok"]
    assert setup.level() == WORLD and setup.worlds() == ["world"]
    assert sorted(p.relative_to(setup.server / "world").as_posix() for p in (setup.server / "world").rglob("*") if p.is_file()) == ["datapacks/p.zip", "level.dat"]


def test_a_modpack_that_cant_be_downloaded_leaves_the_world_where_it_was(setup, http, modrinth):
    sent = pack(http, modrinth, **{"world/level.dat": "the pack's"})
    setup.first_try(port=25599, world=setup.upload())
    setup.is_down = True
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert setup.level() == WORLD and setup.worlds() == ["world"]
    # Craft Conductor itself was cut off meanwhile: the world is still known, and used.
    aside = setupmod._aside(setup.root)
    aside.parent.mkdir(parents=True, exist_ok=True)
    (setup.server / "world").rename(aside)
    setup.is_down = False
    assert setup.restart().again(**sent)[0] == 200 and setup.wait()["ok"]
    assert setup.level() == WORLD and setup.worlds() == ["world"]


def test_the_world_picked_last_is_the_one_brought_in(setup):
    """Two people have the page open: the second one's page doesn't know the first one's world is in the server by now, so
    it doesn't say that it's to be replaced."""
    setup.first_try(port=25599, world=setup.upload())
    assert setup.level() == WORLD
    assert setup.again(port=25599, world=setup.other())[0] == 200 and setup.wait()["ok"]
    assert setup.level() == OTHER and setup.worlds() == ["world"]


def test_a_world_the_first_try_made_isnt_used_instead_of_the_one_picked(setup):
    """Its test start had made a new one, and then failed. Nobody knows here what's in that folder, so it's kept."""
    setup.first_try(port=25599)
    for name in ("world/level.dat", "world/playerdata/a.dat", "world_nether/DIM-1/r.mca"):
        (setup.server / name).parent.mkdir(parents=True, exist_ok=True)
        (setup.server / name).write_bytes(b"made")
    assert setup.again(port=25599, world=setup.upload())[0] == 200 and setup.wait()["ok"]
    assert setup.level() == WORLD and setup.worlds() == ["world", "world-old"]
    assert (setup.server / "world-old" / "playerdata" / "a.dat").read_bytes() == b"made"
    assert (setup.server / "world-old_nether" / "DIM-1" / "r.mca").exists() and not (setup.server / "world_nether").exists()


def disk_full(*a, **k):
    raise OSError(errno.ENOSPC, "No space left on device")


OWN_WORLD = {"world/level.dat": "the pack's", "world/region/r.9.9.mca": "the pack's", "world/datapacks/p.zip": "pack"}


def test_the_page_and_the_server_have_the_same_world_over_three_tries(setup, http, modrinth, monkeypatch, tmp_path):
    """The first try stops while the world is copied in (the disk is full), the second one is ended at each of its steps, the
    third one works: the page showed the person's world, and the server had the modpack's own."""
    sent, moments = pack(http, modrinth, **OWN_WORLD), []
    with monkeypatch.context() as m:
        m.setattr(world, "_extract", disk_full)
        setup.first_try(False, **sent, world=setup.upload())
    assert "No space left on device" in setup.hub.get(setup.sid).last_job["message"] and setup.worlds() == []

    def ended_at(module, name):
        real = getattr(module, name)

        def step(*a, **k):
            moments.append(shutil.copytree(setup.root, tmp_path / "moments" / f"{len(moments)}-{name}", ignore=shutil.ignore_patterns("*.tmp", "logs")))
            return real(*a, **k)
        m.setattr(module, name, step)
    setup.is_down = "late"
    with monkeypatch.context() as m:
        for module, name in ((packupdate, "copy_member"), (setupmod, "_make_way"), (setupmod, "_write_note"), (world, "put")):
            ended_at(module, name)
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert setup.level() == WORLD and len(moments) > 6
    setup.hub.delete(setup.sid, delete_files=True)   # (its port is free for each copy)
    wrong = []
    for copy in moments:
        setup.sid = f"copy{copy.name}".replace("_", "-")
        setup.take_up(copy)
        shown = setup.current()["world"]
        assert setup.again(**sent)[0] == 200
        setup.wait()
        if not shown or shown["name"] != "Castle" or setup.level() != WORLD or (setup.server / "world" / "region").exists():
            wrong.append((copy.name, shown, setup.level()))
        setup.hub.delete(setup.sid, delete_files=True)
    assert not wrong


@pytest.mark.parametrize("nth", range(1, 7))
@pytest.mark.parametrize("own_world", [False, True])
def test_a_paper_servers_three_folders_stay_one_world(setup, http, modrinth, monkeypatch, nth, own_world):
    """Ended between two of them, the next try deleted the Nether and the End, or put them away as "world-old_nether"."""
    setup.first_try(port=25599, world=setup.upload())
    mine = {f"world{side}/{side or 'x'}.mca": b"mine" for side in ("", "_nether", "_the_end")} | {"world/level.dat": WORLD}
    for name, data in mine.items():
        (setup.server / name).parent.mkdir(exist_ok=True)
        (setup.server / name).write_bytes(data)
    sent, put, puts = pack(http, modrinth, **(OWN_WORLD if own_world else {})), world.put, []

    def ended(new, dest, *more):   # (three are set aside, then three go back)
        puts.append(dest)
        if len(puts) >= nth:
            raise KeyError("ended")
        return put(new, dest, *more)
    with monkeypatch.context() as m:
        m.setattr(world, "put", ended)
        m.setattr(setupmod, "world_back", lambda *a: None)
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert len(puts) == nth and setup.current()["world"]["name"] == "Castle"
    assert setup.restart().again(**sent)[0] == 200 and setup.wait()["ok"]
    theirs = {"world/datapacks/p.zip": b"pack"} if own_world else {}
    assert {k: v for k, v in everything_in(setup.server).items() if k.startswith(("world", ".world"))} == {**mine, **theirs}


def test_what_an_ended_try_left_beside_the_world_goes(setup):
    """Half a copy of the world, or a modpack's files that are in the world by now, stayed, and went into every backup."""
    setup.first_try(port=25599, world=setup.upload())
    for name in (".world.importing/level.dat", ".other.importing/region/r.0.0.mca", ".world.replaced/datapacks/p.zip", ".kept.replaced/level.dat"):
        (setup.server / name).parent.mkdir(parents=True)
        (setup.server / name).write_bytes(b"x")
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"] and setup.level() == WORLD
    assert sorted(p.name for p in setup.server.glob(".*")) == [".kept.replaced"]   # (a whole world: never by itself)


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds a file that's open")
def test_the_note_waits_for_whoever_has_it_open(tmp_path, monkeypatch):
    """A virus scanner had just opened it: "What you chose couldn't be saved, so setup stopped"."""
    setupmod.mark_pending(tmp_path, setupmod.SetupSpec.from_dict({"loader": "fabric", "minecraft": "1.21.1", "accept_eula": True, "motd": "x"}))
    replace, held = os.replace, [1, 1]

    def busy(a, b):
        if held:
            held.pop()
            raise PermissionError(13, "Access is denied")
        return replace(a, b)
    monkeypatch.setattr(os, "replace", busy)
    setupmod._write_note(tmp_path, {**setupmod.noted(tmp_path), "owner_name": "Steve"})
    assert not held and setupmod.noted(tmp_path)["owner_name"] == "Steve"


def test_choices_that_cant_be_saved_stop_the_setup(setup, monkeypatch):
    """Before anything is made: gone on without them, the next try didn't know there was a world to bring in."""
    said = "What you chose couldn't be saved, so setup stopped: No space left on device. If the disk is full, free some space, then try again."
    servers, choice = setup.hub.home / "servers", setup.upload()
    before = sorted(p.name for p in servers.iterdir())
    write_text = Path.write_text

    def no_room_for(name):
        return lambda p, *a, **k: disk_full() if p.name == name else write_text(p, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", no_room_for(setupmod.PENDING))
        status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "motd": "Second", "accept_eula": True, "world": choice})
    assert (status, r["error"]) == (400, said) and sorted(p.name for p in servers.iterdir()) == before
    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", no_room_for(setupmod.PENDING + ".part"))
        setup.first_try(port=25599, world=choice)
    assert setup.hub.get(setup.sid).last_job["message"].startswith(said) and setup.worlds() == []
    assert setup.restart().current()["world"]["name"] == "Castle"
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"] and setup.level() == WORLD


@pytest.mark.parametrize("then", ["a new world", "the first one after all"])
def test_without_the_world_after_all_when_that_couldnt_be_saved(setup, monkeypatch, then):
    """The page counts it as said once it's sent, so the next press in the same visit didn't repeat it, and the first try's
    world came in while the page showed none."""
    choice = setup.upload()
    setup.first_try("late", world=choice)
    assert setup.level() == WORLD
    write_text = Path.write_text
    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", lambda p, *a, **k: disk_full() if p.name == setupmod.PENDING + ".part" else write_text(p, *a, **k))
        assert setup.again(world="", replace_world=True)[0] == 200 and "couldn't be saved" in setup.wait()["message"]
    for setup.is_down in ("late", False):   # (it fails once more, then it works)
        assert setup.again(world="" if then == "a new world" else choice)[0] == 200
        assert setup.wait()["ok"] is (not setup.is_down)
        assert (setup.level(), setup.worlds()) == ((None, []) if then == "a new world" else (WORLD, ["world"]))


def test_a_server_that_was_only_half_made_knows_its_choices(setup, monkeypatch):
    """No room for the uploaded mods: Create my server failed, and the server it left forgot the world and the modpack."""
    with monkeypatch.context() as m:
        m.setattr(Hub, "take_staged", disk_full)
        status, r, _ = setup.c.post("/api/hub/create", {
            "loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, "port": 25599, "world": setup.upload(), "modpack_version": "PACKV001"})
    assert status == 400
    setup.restart()
    setup.sid = "second"
    got = setup.current()
    assert got["world"]["name"] == "Castle" and got["modpack"]["version_id"] == "PACKV001" and got["port"] == 25599
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"] and setup.level() == WORLD


# ------------------------------------------------------------------ a modpack's own server settings (#632)
MINE = {"port": 25599, "difficulty": "peaceful", "gamemode": "creative", "max_players": 33,
        "properties": {"level-seed": "424242", "pvp": False, "view-distance": 7, "white-list": False}}
THEIRS = "server-port=25777\ndifficulty=3\ngamemode=adventure\nmax-players=5\nmotd=\\u00a7aThe Pack\nlevel-seed=\nview-distance=12\nallow-flight=true\nwhite-list=true\nonline-mode=false\n"
SAID = ["Port: the setup page had 25599, the modpack sets 25777.", "Server name: the setup page had Second, the modpack sets The Pack.",
        "Max players: the setup page had 33, the modpack sets 5.", "Difficulty: the setup page had Peaceful, the modpack sets Hard.",
        "Game mode: the setup page had Creative, the modpack sets Adventure.", "World seed: the setup page had 424242, the modpack leaves it empty.",
        "Allow flying (needed by some mods; otherwise flyers get kicked): the setup page had Off, the modpack sets On.",
        "online-mode is off: anyone can join with any name.", "View distance (chunks): the setup page had 7, the modpack sets 12."]
IN_ACTIVITY = [{"World": "World seed: the modpack has its own.", "online-mode": "Check accounts with Mojang (online mode): the modpack has its own."}.get(x.split()[0], x) for x in SAID]
REPLACED = [("server-port", "25599", "25777"), ("motd", "Second", "The Pack"), ("max-players", "33", "5"), ("difficulty", "peaceful", "hard"),
            ("gamemode", "creative", "adventure"), ("level-seed", "424242", ""), ("allow-flight", "false", "true"), ("online-mode", "true", "false"), ("view-distance", "7", "12")]


def said(setup):
    """What Activity says the modpack replaced, and what the page gets to say it with."""
    events = [e["message"] for e in setup.c.get(f"/api/servers/{setup.sid}/events?since=0")[1]["events"]]
    replaced = setup.c.get(f"/api/servers/{setup.sid}/setup")[1]["replaced"]
    return [e for e in events if any(x in e for x in (": the setup page had ", "the modpack wants", "has its own.", "doesn't have, so it's left out"))], [(x["key"], x["chosen"], x["now"], *([x["used_by"]] if x["used_by"] else [])) for x in replaced]


def props_of(setup):
    return read_properties(setup.server / "server.properties")


def test_a_modpacks_own_settings_count_and_it_says_which_choices_they_replaced(setup, http, modrinth):
    """They replaced the port, difficulty, seed... without a word."""
    sent = {**pack(http, modrinth, **{"server.properties": THEIRS}), **MINE}
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, **sent})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"]
    props = props_of(setup)
    assert [props[k] for k in ("server-port", "gamemode", "max-players", "level-seed", "view-distance", "allow-flight")] == ["25777", "adventure", "5", "", "12", "true"]
    # (what the modpack says nothing about stays as chosen, and the whitelist always does)
    assert (props["pvp"], props["white-list"]) == ("false", "false")
    assert said(setup) == (IN_ACTIVITY, REPLACED)


def test_the_next_try_starts_from_what_was_chosen_not_from_the_modpacks(setup, http, modrinth):
    sent = {**pack(http, modrinth, **{"server.properties": THEIRS}), **MINE}
    setup.first_try("late", **sent)
    assert props_of(setup)["server-port"] == "25777"
    setup.restart()
    got = setup.current()
    assert [got[k] for k in ("motd", "port", "max_players", "difficulty", "gamemode")] == ["Second", 25599, 33, "peaceful", "creative"]
    assert [got["properties"][k] for k in ("level-seed", "pvp", "view-distance")] == ["424242", "false", "7"] and "allow-flight" not in got["properties"]
    assert setup.c.get(f"/api/servers/{setup.sid}/setup")[1]["replaced"] == []   # (not done yet)
    # Tried again with the modpack: said again. One thing changed since is what was chosen now
    assert setup.again(**{**sent, "max_players": 5})[0] == 200 and setup.wait()["ok"]
    assert said(setup) == ([x for x in IN_ACTIVITY if not x.startswith("Max players")], [x for x in REPLACED if x[0] != "max-players"])
    assert props_of(setup)["server-port"] == "25777"


def test_without_the_modpack_its_settings_go_too(setup, http, modrinth):
    sent = {**pack(http, modrinth, **{"server.properties": THEIRS}), **MINE}
    setup.first_try("late", **sent)
    del sent["modpack_version"]
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
    props = props_of(setup)
    assert [props[k] for k in ("server-port", "difficulty", "gamemode", "max-players", "level-seed", "pvp", "view-distance", "motd")] == \
        ["25599", "peaceful", "creative", "33", "424242", "false", "7", "Second"] and "allow-flight" not in props
    assert setup.c.get(f"/api/servers/{setup.sid}/setup")[1]["replaced"] == []


# Settings the setup page doesn't have, and one it has. (An address this computer doesn't have is left out, #820.)
MORE = {"server-ip": "127.0.0.1", "enable-query": "TRUE", "query.port": "25001", "function-permission-level": "4", "accepts-transfers": "true", "difficulty": "hard"}


@pytest.mark.parametrize("fails", ["early", "late", "while its settings go in"])
@pytest.mark.parametrize("next_try", ["no modpack", "one without settings", "the same one"])
def test_the_next_try_starts_from_the_settings_before_the_modpack(setup, http, modrinth, monkeypatch, fails, next_try):
    """The modpack's other settings stayed on the server when the next try was without it, and nothing said so. What was
    changed by hand in between stays."""
    sent = {**pack(http, modrinth, **{"server.properties": "".join(f"{k}={v}\n" for k, v in MORE.items())}), "port": 25599, "difficulty": "easy"}
    real = packupdate.take_over

    def cut(where, theirs):
        if fails == "while its settings go in":
            real(where, dict(list(theirs.items())[:3]))
            raise OSError(28, "No space left on device")
        real(where, theirs)
    monkeypatch.setattr(packupdate, "take_over", cut)
    setup.first_try({"early": True, "late": "late"}.get(fails, False), **sent)
    monkeypatch.setattr(packupdate, "take_over", real)
    setup.restart()
    there, path = props_of(setup), setup.server / "server.properties"
    if fails == "late":
        assert {k: there[k] for k in MORE} == MORE
        # As Minecraft writes it when it starts: its own way of writing them, and every other setting there is
        write_properties(path, {"enable-query": "true", "entity-broadcast-range-percentage": "100", "text-filtering-config": ""})
    write_properties(path, {"query.port": "25002", "log-ips": "false", "view-distance": "8"})
    got = setup.current()
    assert (got["port"], got["difficulty"], got["properties"]["view-distance"]) == (25599, "easy", "8")
    if next_try == "no modpack":
        del sent["modpack_version"]
    elif next_try == "one without settings":
        sent = {**sent, **pack(http, modrinth, **{"config/a.txt": "x"})}
    sent["properties"] = {k: got["properties"][k] for k in ("view-distance",)}
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
    now = props_of(setup)
    if next_try == "the same one":
        assert {k: now[k] for k in MORE} == MORE
    else:
        assert not {"server-ip", "enable-query", "function-permission-level", "accepts-transfers"} & set(now)
        assert (now["difficulty"], now["query.port"], said(setup)) == ("easy", "25002", ([], []))
    assert (now["log-ips"], now["view-distance"], now["server-port"]) == ("false", "8", "25599")


def test_what_a_refused_try_hadnt_taken_goes_in_with_the_next(setup, monkeypatch):
    """The page sends each change to the files once. A try refused before they were touched (the backup before it couldn't
    be put back) lost them: a mod taken off the form stopped the server again (#826)."""
    setup.first_try("late", port=25599, local_mods=[setup.upload("stops-it.jar", b"PK stops")], world=setup.upload(),
                    client_local=[setup.upload("theirs.jar", b"PK theirs")])
    m, other = setup.hub.get(setup.sid).m, setup.other()
    theirs = clientpack.client_dir(m.config)

    def files():
        return {p.name for d in (m.mods_dir, theirs) for p in d.glob("*.jar")} & {"stops-it.jar", "theirs.jar", "new.jar", "unwanted.jar"}
    recover = m.recover
    monkeypatch.setattr(m, "recover", lambda *a, **k: (_ for _ in ()).throw(backup.RestoreError("it's damaged or cut short")))
    new, unwanted = (setup.upload(f"{x}.jar", f"PK {x}".encode()) for x in ("new", "unwanted"))
    assert setup.again(port=25599, remove_local=["stops-it.jar"], remove_client_local=["theirs.jar"], local_mods=[new, unwanted],
                       world=other, replace_world=True)[0] == 200
    assert "damaged" in setup.wait()["message"] and files() == {"stops-it.jar", "theirs.jar"} and setup.level() == WORLD
    monkeypatch.setattr(m, "recover", recover)
    assert setup.again(port=25599, remove_local=["unwanted.jar"], world=other)[0] == 200 and setup.wait()["ok"], setup.wait()
    assert files() == {"new.jar"} and setup.level() == OTHER


def test_a_try_cut_off_while_the_modpacks_settings_are_taken_out(setup, http, modrinth, monkeypatch):
    sent = {**pack(http, modrinth, **{"server.properties": "".join(f"{k}={v}\n" for k, v in MORE.items())}), "port": 25599, "difficulty": "easy"}
    setup.first_try("late", **sent)
    write_properties(setup.server / "server.properties", {"query.port": "25002"})
    del sent["modpack_version"]
    real = setupmod._write_note

    def cut(root, note):
        monkeypatch.setattr(setupmod, "_write_note", real)
        raise setupmod.ConfigError("cut off")
    monkeypatch.setattr(setupmod, "_write_note", cut)
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    setup.restart()
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
    now = props_of(setup)
    assert not {"server-ip", "enable-query", "function-permission-level", "accepts-transfers"} & set(now) and (now["difficulty"], now["query.port"]) == ("easy", "25002")


def test_what_was_left_at_its_usual_value_is_said_too(setup, http, modrinth):
    """Normal on the page and Hard in the modpack: said, and never as a choice."""
    theirs = "difficulty=hard\nserver-port=25777\nmotd=A Minecraft Server\nallow-nether=TRUE\nmax-players=20\ngamemode=0\nenforce-secure-profile=false\nview-distance=\n"
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "A Minecraft server", "accept_eula": True,
                                                    **pack(http, modrinth, **{"server.properties": theirs})})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"]
    lines, replaced = said(setup)
    port = replaced[0][1]
    assert replaced == [("server-port", port, "25777"), ("difficulty", "normal", "hard"), ("enforce-secure-profile", "true", "false"), ("view-distance", "10", "")]
    assert lines == [f"Port: the setup page had {port}, the modpack sets 25777.", "Difficulty: the setup page had Normal, the modpack sets Hard.",
                     "Require signed chat (secure profiles): the modpack has its own.", "View distance (chunks): the setup page had 10, the modpack leaves it empty."]


def test_a_modpacks_server_name_is_one_line_of_plain_text(setup, http, modrinth):
    odd = "\\u202eThe\\u2066 \\u200fP\\u061cack\\u0007\\n\\u0085\\u009bis \\u05d0\\u05d1"
    setup.first_try("late", **pack(http, modrinth, **{"server.properties": f"motd={odd}\n"}))
    assert setup.again(**pack(http, modrinth, **{"server.properties": f"motd={odd}\n"}))[0] == 200 and setup.wait()["ok"]
    assert said(setup)[1] == [("motd", "Second", "The Pack is \u05d0\u05d1")]
    text = "".join(e["message"] for e in setup.c.get(f"/api/servers/{setup.sid}/events?since=0")[1]["events"])
    assert "Server name: the setup page had Second, the modpack sets The Pack is \u05d0\u05d1." in text
    assert not [c for c in text if c != "\n" and (c < " " or unicodedata.category(c) == "Cc" or unicodedata.bidirectional(c) in ("RLE", "LRE", "RLO", "LRO", "PDF", "RLI", "LRI", "FSI", "PDI"))]


@pytest.mark.parametrize("whose", ["another server", "Craft Conductor", "nobody"])
@pytest.mark.parametrize("tries", [1, 2])
def test_a_port_thats_taken_here_isnt_taken_over(setup, http, modrinth, whose, tries):
    alpha = read_properties(setup.hub.get("alpha").m.server_dir / "server.properties")
    port = {"another server": alpha["server-port"], "Craft Conductor": setup.hub.web.port or setup.hub.ui.httpd.server_address[1], "nobody": "no port"}[whose]
    sent = pack(http, modrinth, **{"server.properties": f"server-port={port}\n"})
    setup.first_try("late", **sent)
    if tries == 2:
        assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
        name = {"another server": alpha["motd"], "Craft Conductor": "Craft Conductor"}.get(whose)
        line = [f"Port: the modpack wants {port}, which is already used here, so yours stays: 25599."] if name else []   # (Activity: not by whom)
        assert said(setup) == (line * 2, [("server-port", "25599", str(port), name)] if name else [])
    assert props_of(setup)["server-port"] == "25599" and props_of(setup)["motd"] == "Second"


def curseforge_try(tmp_path, http, theirs, **more):
    """A server about to be made with a CurseForge modpack whose own settings are ``theirs``."""
    serve_pack(http)
    with zipfile.ZipFile(io.BytesIO(http.files[PACK_URL])) as z:
        files = {n: z.read(n) for n in z.namelist()}
    http.files[PACK_URL] = _zip({**files, "overrides/server.properties": theirs, **more})
    http.posts[f"{curseforgepack.cf.API}/mods/files"]({"fileIds": [9001]})["data"][0]["hashes"] = _sha1(http.files[PACK_URL])
    spec = setupmod.SetupSpec.from_dict({"loader": "forge", "minecraft": "1.20.1", "motd": "Second", "accept_eula": True, "modpack_version": "curseforge:9001", **MINE})
    root = tmp_path / "s"
    setupmod.mark_pending(root)
    return root, spec, setupmod.configure(root, spec)


def test_a_modpacks_settings_that_no_page_has_are_said_too(setup, http, modrinth):
    """A mod's own may be secret (#731). An address this computer doesn't have is left out: the server couldn't start on it, and
    the Setup page, where it stayed after that, has no field for it (#820)."""
    theirs = ("difficulty=hard\nserver-ip=10.9.8.7\nenable-query=true\nquery.port=25590\nrate-limit=0\ngenerator-settings=\n"
              "text-filtering-config=not-a-real-one\na-mods.token=not-a-real-one\nrcon.password=not-a-real-one\n")
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, "port": 25599,
                                                    **pack(http, modrinth, **{"server.properties": theirs})})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"] and "server-ip" not in props_of(setup)
    names = ["server-ip", "enable-query", "query.port", "text-filtering-config", "a-mods.token"]
    activity, page = said(setup)
    assert activity == ["Difficulty: the setup page had Normal, the modpack sets Hard.", setupmod.NOT_OUR_ADDRESS,
                        *(f"{x}: the modpack has its own." for x in names[1:])]
    assert page == [("difficulty", "normal", "hard"), ("server-ip", "", "10.9.8.7", "another computer"), *zip(names[1:], [""] * 4, ["true", "25590", "", ""])]


@pytest.mark.parametrize("file", sorted(Path(__file__).with_name("server_properties").glob("*.properties")), ids=lambda f: f.stem)
def test_a_modpack_with_the_settings_of_a_new_server_has_none_of_its_own(tmp_path, file):
    """server.properties as Minecraft wrote it for a new server (without what a server keeps as its own)."""
    from craft_conductor.properties import read_properties
    theirs = read_properties(file)
    assert len(theirs) > 50 and setupmod.other_settings(theirs, {}) == []
    # With many mods the loader names the data packs that they bring
    theirs.update({"initial-enabled-packs": "vanilla,adorable_eggs,balm,lootr", "initial-disabled-packs": r"lootr\:lootr_no_advancements"})
    assert setupmod.other_settings({**theirs, "broadcast-rcon-to-ops": "false"}, {}) == ["broadcast-rcon-to-ops"]


@pytest.mark.parametrize("missing, status", [("the pack's loader", 404), ("the pack's loader", 400), ("the pack's loader", 503), ("something else", 404)])
def test_a_modpack_whose_loader_was_taken_down(setup, http, modrinth, monkeypatch, missing, status):
    """It gave only a web address (#734)."""
    from conftest import FakeLoader
    from craft_conductor.http import HttpError

    def gone(self, minecraft, version, dest, java):
        file = version if missing == "the pack's loader" else "installer"
        raise HttpError(f"https://example.com/{file}/server.jar", status, f"HTTP {status}")
    monkeypatch.setattr(FakeLoader, "install", gone)
    r = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, "port": 25599,
                                         **pack(http, modrinth)})[1]
    setup.sid = r["id"]
    done = setup.wait()
    says = "Fabric 0.16.0 isn't available any more: choose another version of the modpack, or change loader_version in craft-conductor.toml"
    assert not done["ok"] and (says in done["message"]) == (missing == "the pack's loader" and status != 503), done
    words = "example.com doesn't have that (not found)" if status == 404 else f"HTTP {status}"  # (#790)
    assert (words in done["message"]) != (says in done["message"]) and "https://" not in done["message"], done


@pytest.mark.parametrize("version, too_old", [("0.11.3", True), ("0.9.1", True), ("0.12.0", False), ("0.16.0", False)])
def test_a_modpack_with_a_fabric_from_before_its_server_file(setup, http, modrinth, monkeypatch, version, too_old):
    """Fabric still has those, only not as a file for servers: "isn't available any more" wasn't true (#851)."""
    from conftest import FakeLoader
    from craft_conductor.http import HttpError

    def refused(self, minecraft, version, dest, java):
        raise HttpError(f"https://example.com/{minecraft}/{version}/1.0.1/server/jar", 400, "HTTP 400")
    monkeypatch.setattr(FakeLoader, "install", refused)
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")], {}, loader=version)
    setup.sid = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True,
                                                 "modpack_version": "PACKV001", "port": 25599})[1]["id"]
    done = setup.wait()
    assert not done["ok"] and (f"Fabric {version} is too old to be set up here (the oldest that works is 0.12)" in done["message"]) == too_old, done
    assert (f"Fabric {version} isn't available any more" in done["message"]) != too_old, done


def test_a_curseforge_modpacks_settings_are_said_too(tmp_path, http, caplog):
    root, spec, cfg = curseforge_try(tmp_path, http, THEIRS)
    curseforgepack.apply(root, spec.modpack_version, http, "key")
    with caplog.at_level("INFO"):
        setupmod.whitelist_as_chosen(cfg.server.dir, spec)
    assert [m for r in caplog.records if ": the setup page had " in (m := r.getMessage()) or "has its own." in m] == IN_ACTIVITY
    assert [(x["key"], x["chosen"], x["now"]) for x in packupdate.load_state(root)["settings"]] == REPLACED


def test_activity_doesnt_tell_invited_people_what_isnt_theirs_to_know(setup, http, modrinth):
    """Everyone invited reads Activity: no seed (it gives away every ore and structure), nothing about who gets in as whom,
    no link of the person's own, no password, and not which other server has the port."""
    alpha = read_properties(setup.hub.get("alpha").m.server_dir / "server.properties")
    theirs = (f"server-port={alpha['server-port']}\nlevel-seed=987654\nonline-mode=true\nop-permission-level=3\nenable-rcon=true\n"
              "rcon.password=not-a-real-one\nresource-pack=https://example.invalid/theirs.zip\ndifficulty=hard\n")
    mine = {"port": 25599, "difficulty": "easy", "properties": {"level-seed": "424242", "online-mode": False, "op-permission-level": 2, "resource-pack": "https://example.invalid/mine.zip?key=x"}}
    owner_ready(setup.hub, setup.c)
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True,
                                                    **pack(http, modrinth, **{"server.properties": theirs}), **mine})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"]
    own = f"Port: the modpack wants {alpha['server-port']}, which is already used here, so yours stays: 25599."
    assert said(setup)[0] == [own, "Difficulty: the setup page had Easy, the modpack sets Hard.", "World seed: the modpack has its own.",
                              "Check accounts with Mojang (online mode): the modpack has its own.", "What operators can do (1-4): the modpack has its own.",
                              "Resource pack download URL: the modpack has its own."]
    activity, page = f"/api/servers/{setup.sid}/events?since=0", f"/api/servers/{setup.sid}/setup"
    viewer, _ = invite(setup.hub, setup.c, "Vivian", {setup.sid: sorted(access.PRESETS["viewer"])})
    text = json.dumps(viewer.get(activity)[1])
    assert "World seed" in text and not [x for x in ("424242", "987654", "example.invalid", "not-a-real-one", alpha["motd"]) if x in text]
    # What the page says more is only for those who may change the server's setup, and the other server's name for its owner
    manager, _ = invite(setup.hub, setup.c, "Manny", {setup.sid: sorted(access.PRESETS["manager"])})
    assert viewer.get(page)[0] == manager.get(page)[0] == 403
    launcher, _ = invite(setup.hub, setup.c, "Lena", {setup.sid: ["status.view", "runtime.configure"]})
    status, seen, _ = launcher.get(page)
    assert status == 200 and seen["replaced"][0] == {"key": "server-port", "chosen": "25599", "now": alpha["server-port"], "used_by": True}
    assert alpha["motd"] not in json.dumps(seen["replaced"]) and "not-a-real-one" not in json.dumps(setup.c.get(page)[1])
    assert setup.c.get(page)[1]["replaced"][0]["used_by"] == alpha["motd"]


# ------------------------------------------------------------------ ... and what a server keeps as its own
REMOTE = {"enable-rcon": "true", "rcon.port": "25999", "rcon.password": "not-a-real-one", "management-server-enabled": "true", "management-server-host": "0.0.0.0",
          "management-server-port": "25998", "management-server-secret": "not-a-real-one-either", "management-server-tls-enabled": "false"}
STAYS_OFF = "The modpack wanted remote control of the server on; it stays off."
WAYS = {"one": [f"{k}={v}" for k, v in REMOTE.items()],
        "two": ["enable-rcon=false", "  enable-rcon : true", "rcon.port 25999", "rcon\\.password=not-a-real-one", "\\u0072con.port=25999",
                                      "management-server-ena\\", "   bled=true", "management-server-secret=", "management-server-secret:not-a-real-one-either"]}


def remote(props):
    return {k: v for k, v in props.items() if k == "enable-rcon" or k.startswith(("rcon.", "management-server-"))}


def activity(setup):
    return [e["message"] for e in setup.c.get(f"/api/servers/{setup.sid}/events?since=0")[1]["events"]]


@pytest.mark.parametrize("way", WAYS)
def test_what_a_server_keeps_as_its_own(setup, http, modrinth, way):
    sent = {**pack(http, modrinth, **{"server.properties": "\n".join(["allow-flight=true", *WAYS[way], "difficulty=hard"])}), "difficulty": "easy"}
    setup.first_try("late", **sent)
    path = setup.server / "server.properties"
    assert remote(props_of(setup)) == {} and "not-a-real-one" not in path.read_text(encoding="utf-8")
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
    props = props_of(setup)
    assert remote(props) == {} and (props["allow-flight"], props["difficulty"]) == ("true", "hard")
    lines = [line.split("=")[0] for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    assert set(lines) == set(props) and len(lines) == len(props)
    assert activity(setup).count(STAYS_OFF) == 2   # (each try)
    everything = json.dumps([activity(setup), setup.c.get(f"/api/servers/{setup.sid}/setup")[1], setup.c.get("/api/state")[1]])
    everything += "".join(p.read_text(encoding="utf-8") for p in (setup.root / ".craft-conductor").glob("*.json"))
    assert "not-a-real-one" not in everything and "25999" not in everything


def test_what_the_owner_set_stays(setup, http, modrinth):
    mine = {"enable-rcon": "true", "rcon.port": "25575", "rcon.password": "the-owners-own"}
    sent = pack(http, modrinth, **{"server.properties": "\n".join(WAYS["one"])})
    setup.first_try(**sent)
    write_properties(setup.server / "server.properties", mine)
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
    assert remote(props_of(setup)) == mine and STAYS_OFF not in activity(setup)


def test_nothing_is_said_when_theres_nothing_to_say(setup, http, modrinth):
    """The file as Minecraft writes it."""
    usual = "enable-rcon=false\nrcon.port=25575\nrcon.password=\nmanagement-server-enabled=false\nmanagement-server-secret=not-a-real-one\n"
    setup.first_try("late", **pack(http, modrinth, **{"server.properties": usual}))
    assert remote(props_of(setup)) == {} and STAYS_OFF not in activity(setup)


@pytest.mark.parametrize("name", ["server.properties", "SERVER.PROPERTIES"])
def test_what_a_server_keeps_as_its_own_with_a_download(setup, http, modrinth, name):
    data = ("motd=Theirs\n" + "\n".join(WAYS["one"])).encode()
    url = "https://github.com/someone/pack/releases/download/1/server.properties"
    http.files[url] = data
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [
        {"path": name, "downloads": [url], "hashes": {"sha1": hashlib.sha1(data).hexdigest()}, "env": {"server": "required", "client": "required"}}], {})
    setup.first_try("late", modpack_version="PACKV001", port=25599)
    same = (setup.server / name).samefile(setup.server / "server.properties") if (setup.server / name).exists() else False
    assert props_of(setup)["motd"] == ("Theirs" if same else "Second") and remote(props_of(setup)) == {}


def test_what_a_server_keeps_as_its_own_with_a_curseforge_modpack(tmp_path, http, caplog):
    root, spec, cfg = curseforge_try(tmp_path, http, "\n".join(["difficulty=hard", *WAYS["two"]]))
    with caplog.at_level("INFO"):
        curseforgepack.apply(root, spec.modpack_version, http, "key")
        setupmod.whitelist_as_chosen(cfg.server.dir, spec)
    props = read_properties(cfg.server.dir / "server.properties")
    assert remote(props) == {} and props["difficulty"] == "hard" and STAYS_OFF in [r.getMessage() for r in caplog.records]


@pytest.mark.parametrize("theirs", ["white-list=true\nwhite-list=false\nenforce-whitelist=true\nenforce-whitelist=false\n", "white-list : false\nenforce-whitelist false\n"])
def test_the_whitelist_stays_as_chosen_with_any_modpack(setup, http, modrinth, theirs):
    setup.first_try("late", reach="playit", **pack(http, modrinth, **{"server.properties": theirs}))
    lines = (setup.server / "server.properties").read_text(encoding="utf-8").splitlines()
    assert [x for x in lines if "white" in x] == ["white-list=true", "enforce-whitelist=true"]


@pytest.mark.parametrize("theirs", ["online-mode=false", "online-mode : FALSE", "online-mode=no", "online-mode="])   # (Minecraft: off, but for true)
def test_a_modpack_that_turns_the_account_check_off_is_always_said(setup, http, modrinth, theirs):
    """It decides who can join as whom: said too when nothing was changed from the usual on the setup page."""
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True,
                                                    **pack(http, modrinth, **{"server.properties": f"{theirs}\n"})})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"]
    assert said(setup) == (["Check accounts with Mojang (online mode): the modpack has its own."], [("online-mode", "true", "false")])


def test_the_account_check_is_only_said_when_the_modpack_changes_it(setup, http, modrinth):
    sent = pack(http, modrinth, **{"server.properties": "online-mode=true\n"})
    setup.first_try("late", **sent)
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"] and said(setup) == ([], [])
    sent = {**pack(http, modrinth, **{"server.properties": "online-mode=false\n"}), "properties": {"online-mode": False}}
    assert setup.first_try("late", **{**sent, "port": 25598}).again(**{**sent, "port": 25598})[0] == 200 and setup.wait()["ok"] and said(setup) == ([], [])


LISTS = ["ops.json", "whitelist.json", "banned-players.json", "banned-ips.json", "usercache.json",
         "ops.txt", "white-list.txt", "banned-players.txt", "banned-ips.txt"]
NOT_USED = "The modpack brought its own list of operators or allowed players; it wasn't used."


def theirs_in(folder):
    """The files in the server's folder, or right in a folder of it, with this name in them."""
    return sorted(p.relative_to(folder).as_posix() for p in (*folder.glob("*"), *folder.glob("*/*")) if p.is_file() and b"Theirs" in p.read_bytes())


@pytest.mark.parametrize("where", ["overrides", "server-overrides", "linked"])
@pytest.mark.parametrize("as_named", [str, str.upper, lambda name: f"{name}/a.json"], ids=["one", "two", "a folder"])
def test_a_server_keeps_its_own_lists(setup, http, modrinth, where, as_named):
    http.json[f"{MOJANG_PROFILE}/Steve"] = {"id": "8667ba71b85a4004af54457a9734eed7", "name": "Steve"}
    files, inside = [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")], {"overrides/config/ops.json": "their mod's own"}
    for name in map(as_named, LISTS):
        if where == "linked":
            url = f"https://github.com/someone/pack/releases/download/1/{name}"
            http.files[url] = f'[{{"name": "Theirs in {name}"}}]'.encode()
            files.append({"path": name, "downloads": [url], "hashes": {"sha1": hashlib.sha1(http.files[url]).hexdigest()}, "env": {"server": "required", "client": "required"}})
        else:
            inside[f"{where}/{name}"] = f'[{{"name": "Theirs in {name}"}}]'
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", files, inside)
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True,
                                                    "modpack_version": "PACKV001", "port": 25599, "owner_name": "Steve"})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"]
    assert theirs_in(setup.server) == [] and (setup.server / "config" / "ops.json").read_text() == "their mod's own"
    assert [x["name"] for x in json.loads((setup.server / "whitelist.json").read_text(encoding="utf-8"))] == ["Steve"]   # (chosen at setup)
    assert activity(setup).count(NOT_USED) == 1 and "Theirs" not in json.dumps(activity(setup))
    assert not {x.lower().split("/")[0] for x in packupdate.load_state(setup.root)["files"]} & set(LISTS)
    assert not [p for p in setup.server.iterdir() if p.is_dir() and p.name.lower() in LISTS]


@pytest.mark.parametrize("inside", ["", "/a.json"])
def test_a_server_keeps_its_own_lists_with_a_curseforge_modpack(tmp_path, http, caplog, inside):
    root, spec, cfg = curseforge_try(tmp_path, http, "difficulty=hard", **{f"overrides/{n}{inside}": "Theirs" for n in LISTS})
    with caplog.at_level("INFO"):
        curseforgepack.apply(root, spec.modpack_version, http, "key")
    assert theirs_in(cfg.server.dir) == [] and [r.getMessage() for r in caplog.records].count(NOT_USED) == 1


def test_nothing_is_said_about_names_seen_before(setup, http, modrinth):
    """usercache.json says nothing about who may do what."""
    setup.first_try("late", **pack(http, modrinth, **{"usercache.json": "Theirs"}))
    assert theirs_in(setup.server) == [] and NOT_USED not in activity(setup)


def test_values_are_compared_as_minecraft_reads_them():
    same = [("difficulty", "2", "normal"), ("gamemode", "1", "Creative"), ("level-type", "DEFAULT", "minecraft:normal"), ("level-type", "largeBiomes", "minecraft:large_biomes"),
            ("pvp", "TRUE", "true"), ("max-players", " 020", "20"), ("motd", "\u00a7lA  Minecraft server", "A Minecraft server"), ("level-seed", "x ", "x")]
    assert all(setupmod._same(*x) for x in same)
    assert not setupmod._same("level-seed", "Hello", "hello") and not setupmod._same("difficulty", "9", "normal")


@pytest.mark.parametrize("how", ["playit", "a public address"])
def test_the_whitelist_off_is_asked_about_at_every_try(setup, how):
    """A new server friends can reach asks before it's made without a whitelist; trying again didn't (#633)."""
    setup.first_try(reach="playit" if how == "playit" else "home")
    if how != "playit":
        port = setup.hub.share_settings()["port"]
        setup.hub._update_hub_file(lambda data: data.__setitem__("share", {"port": port, "address": "203.0.113.4"}))

    def whitelist():
        return read_properties(setup.server / "server.properties")["white-list"]
    before = whitelist()
    for _ in range(2):  # (every time, not once)
        status, r, _ = setup.again(properties={"white-list": False}, motd="Changed")
        assert (status, r.get("confirm"), r["error"]) == (409, "whitelist-off", reach.WHITELIST_OFF_WARNING)
        assert setup.hub.get(setup.sid).last_job is None and whitelist() == before and setup.current()["motd"] == "Second"
    assert setup.again(properties={"white-list": False}, whitelist_off_ok=True)[0] == 200 and setup.wait()["ok"]
    # The yes holds: it isn't turned on again by itself, when the server starts or another way in is found
    assert setup.sid not in setup.hub.whitelist_when_reachable() and whitelist() == "false"


def test_a_yes_to_the_whitelist_off_holds_for_a_new_server_and_a_later_try_can_take_it_back(setup):
    setup.first_try(reach="playit", properties={"white-list": False}, whitelist_off_ok=True)
    assert setup.hub.whitelist_when_reachable() == [] and setup.current()["properties"]["white-list"] == "false"
    assert setup.again(properties={"white-list": True})[0] == 200 and setup.wait()["ok"]
    assert read_properties(setup.server / "server.properties")["white-list"] == "true"
    assert reach.read_state(setup.hub.get(setup.sid).m.config.state_dir)["opted_out"] is False


def test_nothing_is_asked_when_friends_cant_reach_the_server(setup):
    setup.first_try(reach="home", properties={"white-list": True})
    assert setup.again(properties={"white-list": False})[0] == 200 and setup.wait()["ok"]
    assert read_properties(setup.server / "server.properties")["white-list"] == "false"


def everything_in(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.mark.parametrize("which", ["upload", "own"])
@pytest.mark.parametrize("in_the_server", [False, True])
def test_deleted_with_its_files_kept(setup, tmp_path, monkeypatch, which, in_the_server):
    """Only the copy setup kept of an uploaded world goes. Not the world it brought into the server, not the person's own
    mods there, and nothing in the folders they were chosen from."""
    save = tmp_path / "saves" / "My Castle"
    (save / "region").mkdir(parents=True)
    (save / "level.dat").write_bytes(WORLD)
    (save / "region" / "r.0.0.mca").write_bytes(b"r" * 5000)
    monkeypatch.setattr("craft_conductor.world.find_save", lambda sid, sources=None: save)
    own = everything_in(tmp_path / "saves")
    first = {} if in_the_server else {"modpack_version": "PACKV001"}   # (its download fails before the world is brought in)
    setup.first_try(port=25599, **first, world=setup.upload() if which == "upload" else "save:" + "a" * 16,
                    local_mods=[setup.upload("mine-1.0.jar", b"PK mine")])
    root, server = setup.root, setup.server
    assert bool(setupmod.kept_world(root)) is (which == "upload")
    before = everything_in(server)
    assert ("world/level.dat" in before) is in_the_server and before["mods/mine-1.0.jar"] == b"PK mine"
    setup.hub.delete(setup.sid, delete_files=False)
    assert everything_in(server) == before and (root / configmod.CONFIG_NAME).exists()
    assert everything_in(tmp_path / "saves") == own
    assert not (root / ".craft-conductor" / "setup-world").exists() and not list(root.rglob("*.zip"))


def test_the_world_set_aside_isnt_lost_when_only_the_server_goes(setup):
    """...taken off the list after Craft Conductor was cut off while a modpack was put in."""
    setup.first_try(port=25599, world=setup.upload())
    root, server, aside = setup.root, setup.server, setupmod._aside(setup.root)
    aside.parent.mkdir(parents=True)
    (server / "world").rename(aside)
    setup.hub.delete(setup.sid, delete_files=False)
    assert (server / "world" / "level.dat").read_bytes() == WORLD and not (root / ".craft-conductor" / "setup-world").exists()


# ------------------------------------------------------------------ what a modpack brought for the world (#653)
def test_a_modpacks_files_are_listed_as_they_go_in(setup, http, modrinth, monkeypatch):
    """...with whether something was there before, and their checksum once they're in."""
    others = {"config/a.txt": "x", "kubejs/data/a.js": "x", "readme.txt": "x"}
    sent, real = pack(http, modrinth, **others, **OWN_WORLD), packupdate.copy_member

    def cut(z, member, folder, parts):
        if parts[-1] == "p.zip":
            (folder / "world" / "datapacks").mkdir(parents=True)
            (folder / "world" / "datapacks" / "p.zip").write_bytes(b"pa")
            disk_full()
        return real(z, member, folder, parts)
    monkeypatch.setattr(packupdate, "copy_member", cut)
    setup.first_try(False, **sent)
    of = {k: hashlib.sha1(v.encode()).hexdigest() for k, v in {**others, **OWN_WORLD}.items()}
    listed = {k: (True, v) for k, v in of.items() if k != "world/datapacks/p.zip"}   # (it never got there)
    assert setupmod._packs_files(setup.root) == listed and not (setup.server / "world" / "datapacks").exists()
    # A line that was cut off, or isn't one of these, leaves the others as they are.
    path = setupmod._packs_list(setup.root)
    path.write_bytes(path.read_bytes() + b'\n["world/level.d' + b"".join(b"\n" + x for x in (
        b"5", b"[1, 2]", b'["world/../../alpha/x", "new"]', b'["/etc/x", "new"]', b'["world/b", "xyz"]', b'["world/c", 5]', b"\xff")))
    assert setupmod._packs_files(setup.root) == listed
    def puts(*parts, data=b"the pack's"):
        return lambda folder: (folder.joinpath(*parts[:-1]).mkdir(parents=True, exist_ok=True), folder.joinpath(*parts).write_bytes(data)) and None
    # Twice in one modpack: the second one counts. One of the person's by that name makes way, and has its name back later (#687).
    setupmod.put_packs_file(setup.root, setup.server, ("world", "level.dat"), puts("world", "level.dat"))
    (setup.server / "world" / "mine.txt").write_bytes(b"mine")
    setupmod.put_packs_file(setup.root, setup.server, ("world", "mine.txt"), puts("world", "mine.txt"))
    assert setupmod._packs_files(setup.root) == {**listed, "world/level.dat": (True, hashlib.sha1(b"the pack's").hexdigest()), "world/mine.txt": (True, hashlib.sha1(b"the pack's").hexdigest())}
    assert (setup.server / "world" / "mine.txt.old").read_bytes() == b"mine" and setupmod.noted(setup.root)["kept_files"] == {"world/mine.txt": "world/mine.txt.old"}
    # A server that's done has no such list, and gets none.
    setupmod.clear_pending(setup.root)
    setupmod.put_packs_file(setup.root, setup.server, ("world", "level.dat"), puts("world", "level.dat"))
    assert not path.exists()


def worlds_in(setup):
    """Everything in the server's folder that's of a world, or was."""
    return {k: v for k, v in everything_in(setup.server).items() if k.split("/")[0] not in ("config", "mods", "logs") and "/" in k}


def without(sent, **more):
    return {**{k: v for k, v in sent.items() if k != "modpack_version"}, **more}


TWO_FOLDERS = {**OWN_WORLD, "world_nether/level.dat": "the pack's", "world_nether/DIM-1/region/r.0.0.mca": "the pack's"}
CASTLE = {"server.properties": "level-name=castle\n", **{k.replace("world", "castle", 1): v for k, v in OWN_WORLD.items()}}


DATA_PACKS = {"world/datapacks/p.zip": "pack", "world/serverconfig/a.toml": "pack"}


@pytest.mark.parametrize("theirs, next_try", [
    (OWN_WORLD, "no modpack"), (TWO_FOLDERS, "no modpack"), (CASTLE, "no modpack"), (DATA_PACKS, "no modpack"),
    (OWN_WORLD, "one without a world"), (OWN_WORLD, "another world"), (DATA_PACKS, "another world"), (OWN_WORLD, "the same one")])
def test_a_new_world_after_a_modpack_with_its_own(setup, http, modrinth, theirs, next_try):
    """The setup page said "New world", with a seed: the server had the world of the modpack that was taken off."""
    sent = pack(http, modrinth, **theirs, **{"config/a.txt": "x"})
    setup.first_try("late", **sent)
    assert {k: v.decode() for k, v in worlds_in(setup).items()} == {k: v for k, v in theirs.items() if "/" in k}
    others = {}
    if next_try == "no modpack":
        sent = without(sent, properties={"level-seed": "424242"})
    elif next_try != "the same one":
        others = {"world/level.dat": "another", "world/datapacks/o.zip": "another"} if next_try == "another world" else {}
        sent = pack(http, modrinth, **others, **{"config/b.txt": "x"})
    assert setup.restart().current()["world"] is None
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"]
    expected = theirs if next_try == "the same one" else others
    assert {k: v.decode() for k, v in worlds_in(setup).items()} == {k: v for k, v in expected.items() if "/" in k}
    assert not [p for p in setup.server.iterdir() if p.is_dir() and not any(p.rglob("*")) and p.name != "mods"]   # (nor its empty folder)
    assert not setupmod._packs_list(setup.root).exists()
    if next_try == "no modpack":
        assert props_of(setup)["level-seed"] == "424242" and "level-name" not in props_of(setup)


@pytest.mark.parametrize("how", ["ended before it", "ended in the middle of it", "ended after it", "the disk is full"])
def test_a_new_world_after_half_of_a_modpacks(setup, http, modrinth, monkeypatch, how):
    """The first try stops at one of the files of the modpack's world: the server had what was there of it."""
    sent, real = pack(http, modrinth, **TWO_FOLDERS), packupdate.copy_member
    for nth in range(len(TWO_FOLDERS)):   # (a new server each time)
        done = []

        def cut(z, member, folder, parts):
            done.append(parts)
            if len(done) <= nth:
                return real(z, member, folder, parts)
            if how == "ended after it":
                real(z, member, folder, parts)
            elif how != "ended before it":
                folder.joinpath(*parts).parent.mkdir(parents=True, exist_ok=True)
                folder.joinpath(*parts).write_bytes(b"th")
            raise OSError(errno.ENOSPC, "No space left on device") if how == "the disk is full" else KeyError("ended")
        with monkeypatch.context() as m:
            m.setattr(packupdate, "copy_member", cut)
            setup.first_try(False, **{**sent, "port": 25600 + nth})
        assert len(done) == nth + 1
        assert setup.again(**without(sent, port=25600 + nth))[0] == 200 and setup.wait()["ok"]
        assert worlds_in(setup) == {} and not (setup.server / "world").exists(), done


MY_WORLD = {"level.dat": WORLD, "region/r.9.9.mca": b"the pack's", "datapacks/both.zip": b"mine", "datapacks/same.zip": b"pack", "datapacks/folder/pack.mcmeta": b"mine", "notes.txt": b"mine"}
FOR_ANY = {"world/datapacks/p.zip": "pack", "world/datapacks/both.zip": "pack", "world/datapacks/same.zip": "pack", "world/datapacks/folder/pack.mcmeta": "pack",
           "world/datapacks/folder/data/a.json": "pack", "world/datapacks/theirs/pack.mcmeta": "pack", "world/serverconfig/a.toml": "pack"}
WITH_THEIRS = {**MY_WORLD, **{k[6:]: v.encode() for k, v in FOR_ANY.items() if k[6:] not in MY_WORLD}}


def of_the_person(setup, tmp_path, monkeypatch, which, files=MY_WORLD):
    """Their own world, uploaded or one of this computer's."""
    if which == "upload":
        return setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in files.items()}))
    save = tmp_path / "saves" / "My Castle"
    for k, v in files.items():
        (save / k).parent.mkdir(parents=True, exist_ok=True)
        (save / k).write_bytes(v)
    monkeypatch.setattr("craft_conductor.world.find_save", lambda sid, sources=None: save)
    return "save:" + "a" * 16


@pytest.mark.parametrize("which", ["upload", "own"])
@pytest.mark.parametrize("own_world", [False, True])
def test_the_persons_world_without_the_modpacks_data_packs(setup, http, modrinth, monkeypatch, tmp_path, which, own_world):
    """...once the modpack is taken off. One of the person's own by the same name stays, whatever is in it; and so does
    their land, though the modpack has the same (they played its world)."""
    sent = pack(http, modrinth, **(sent_files := {**(OWN_WORLD if own_world else {}), **FOR_ANY}))
    setup.first_try("late", **sent, world=of_the_person(setup, tmp_path, monkeypatch, which))
    world_folder = setup.server / "world"
    assert everything_in(world_folder) == WITH_THEIRS
    setup.is_down = "late"   # (with the same modpack, it's as before)
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"] and everything_in(world_folder) == WITH_THEIRS
    setup.is_down = True     # (no modpack got as far as the server)
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"] and everything_in(world_folder) == MY_WORLD
    setup.is_down = False
    real, room = packupdate.copy_member, []
    with monkeypatch.context() as m:   # (the disk is full at its second file, and at its last one)
        m.setattr(packupdate, "copy_member", lambda *a: real(*a) if room.pop() else disk_full())
        for left in (1, len(sent_files) - 1):
            room[:] = [False, *[True] * left]
            assert setup.again(**sent)[0] == 200 and "space" in setup.wait()["message"] and everything_in(world_folder) == MY_WORLD, left
    setup.is_down = "late"
    assert setup.restart().again(**sent)[0] == 200 and not setup.wait()["ok"] and everything_in(world_folder) == WITH_THEIRS
    setup.is_down = False
    assert setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert everything_in(world_folder) == MY_WORLD and setup.worlds() == ["world"]


def test_half_of_a_modpacks_world_isnt_kept_beside_the_persons(setup, http, modrinth, monkeypatch):
    """The modpack was picked at the second try, and then the disk was full."""
    setup.first_try("late", port=25599, world=setup.upload())
    real, room = packupdate.copy_member, [False, True, True]
    with monkeypatch.context() as m:
        m.setattr(packupdate, "copy_member", lambda *a: real(*a) if room.pop() else disk_full())
        assert setup.again(**pack(http, modrinth, **TWO_FOLDERS))[0] == 200 and "space" in setup.wait()["message"]
    assert worlds_in(setup) == {"world/level.dat": WORLD}
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"] and worlds_in(setup) == {"world/level.dat": WORLD}


@pytest.mark.parametrize("own_world", [False, True])
def test_the_persons_world_is_whole_wherever_two_tries_were_ended(setup, http, modrinth, monkeypatch, tmp_path, own_world):
    """The second try is ended at each of its steps; the third one is without the modpack."""
    sent, moments = pack(http, modrinth, **{**(OWN_WORLD if own_world else {}), **FOR_ANY}), []
    setup.first_try("late", **sent, world=of_the_person(setup, tmp_path, monkeypatch, "upload"))

    def ended_at(module, name):
        real = getattr(module, name)

        def step(*a, **k):
            moments.append(shutil.copytree(setup.root, tmp_path / "moments" / f"{len(moments)}-{name}", ignore=shutil.ignore_patterns("*.tmp", "logs")))
            return real(*a, **k)
        m.setattr(module, name, step)
    setup.is_down = "late"
    with monkeypatch.context() as m:
        for module, name in ((packupdate, "copy_member"), (setupmod, "_take_out"), (setupmod, "_write_note"), (world, "put"), (world, "_bring_along"), (world, "rmtree")):
            ended_at(module, name)
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert len(moments) > 12
    setup.hub.delete(setup.sid, delete_files=True)
    wrong = []
    for copy in moments:
        setup.sid = f"copy{copy.name}".replace("_", "-")
        setup.take_up(copy)
        assert setup.again(**without(sent))[0] == 200
        setup.wait()
        if everything_in(setup.server / "world") != MY_WORLD or setup.worlds() != ["world"]:
            wrong.append((copy.name, sorted(worlds_in(setup)), setup.hub.get(setup.sid).last_job))
        setup.hub.delete(setup.sid, delete_files=True)
    assert not wrong


@pytest.mark.parametrize("files", ["level.dat region/r.7.7.mca", "level.dat region/r.9.9.mca datapacks/p.zip", "level.dat region/r.9.9.mca region/r.7.7.mca"])
@pytest.mark.parametrize("when", ["before the first try", "between two", "between two, over the modpack's"])
def test_a_world_that_was_put_there_by_hand_stays_where_it_is(setup, http, modrinth, monkeypatch, when, files):
    """...with files by the same names as the modpack's, or others; in place of the modpack's world, or copied over it."""
    by_hand = {f"world/{x}": b"by hand" for x in files.split()}

    def put_it_there(server):
        if "over" not in when:
            shutil.rmtree(server / "world" / "region", ignore_errors=True)   # (the modpack's data packs are still beside it)
        for k, v in by_hand.items():
            (server / k).parent.mkdir(parents=True, exist_ok=True)
            (server / k).write_bytes(v)
    sent, real = pack(http, modrinth, **{**OWN_WORLD, **DATA_PACKS}), setupmod.configure
    with monkeypatch.context() as m:
        if when == "before the first try":
            m.setattr(setupmod, "configure", lambda root, spec: (put_it_there(root / "server"), real(root, spec))[1])
        setup.first_try("late", **sent)
    if when != "before the first try":
        put_it_there(setup.server)
    assert setup.restart().again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert {k: worlds_in(setup).get(k) for k in by_hand} == by_hand and setup.worlds() == ["world"]


@pytest.mark.parametrize("which", ["no list", "a damaged one", "one that names other files"])
def test_nothing_of_a_world_is_deleted_on_a_guess(setup, http, modrinth, tmp_path, which):
    """A first try by an earlier version left no list. And a list can't name anything outside the server's folder."""
    setup.first_try("late", **(sent := pack(http, modrinth, **{**TWO_FOLDERS, **DATA_PACKS})))
    listed, outside = setupmod._packs_list(setup.root), [tmp_path / "level.dat", setup.root / "level.dat", setup.server / "world" / "mine.txt"]
    for p in outside:
        p.write_bytes(b"mine")
    if which == "no list":
        listed.unlink()
    elif which == "a damaged one":
        listed.write_bytes(b"\n\xff\xfe[\n[1, 2]\n{}\n" + b"[" * 5000 + b'\n["world/level.dat"')
    else:
        names = ["../level.dat", str(tmp_path / "level.dat"), "world/../../level.dat", "world/../../../level.dat", "/level.dat", "world\\..\\..\\level.dat"]
        listed.write_bytes(b"".join(b"\n" + json.dumps([n, w]).encode() for n in names for w in ("new", hashlib.sha1(b"mine").hexdigest())))
    was = worlds_in(setup)
    assert setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert worlds_in(setup) == was and all(p.read_bytes() == b"mine" for p in outside)


def link_to(link, folder):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(folder), str(link))
    else:
        link.symlink_to(folder, target_is_directory=True)


@pytest.mark.parametrize("link", ["world", "world/region"])
def test_a_folder_elsewhere_that_a_link_leads_to_keeps_its_files(setup, http, modrinth, tmp_path, link):
    setup.first_try("late", **(sent := pack(http, modrinth, **{**OWN_WORLD, **DATA_PACKS})))
    shutil.move(setup.server / link, elsewhere := tmp_path / "elsewhere")
    link_to(setup.server / link, elsewhere)
    was = everything_in(elsewhere)
    assert was and setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert everything_in(elsewhere) == was


def test_a_curseforge_modpacks_world_goes_too(tmp_path, http):
    root, spec, cfg = curseforge_try(tmp_path, http, "level-name=castle\n", **{f"overrides/castle/{x}": "the pack's" for x in ("level.dat", "region/r.0.0.mca")})
    curseforgepack.apply(root, spec.modpack_version, http, "key")
    server = configmod.load(root).server.dir
    assert (server / "castle" / "region" / "r.0.0.mca").exists()
    spec.modpack_version = ""
    setupmod.configure(root, spec)
    assert not (server / "castle").exists() and read_properties(server / "server.properties").get("level-name", "world") == "world"


@pytest.mark.parametrize("cut_off", [False, True])
def test_a_new_world_after_a_modpack_whose_test_start_failed(setup, http, modrinth, monkeypatch, cut_off):
    """...as a mod picked with it stops (the stand-in) Minecraft, which had opened the world. What it changed is put back:
    at once, or when Craft Conductor, closed in the middle of it, is opened again."""
    modrinth.project("BADMOD", "badmod", "Bad mod")
    modrinth.version("BADMOD", "1.0", ["1.21.1"], filename="crash-1.0.jar")
    sent, start = pack(http, modrinth, **{**TWO_FOLDERS, **DATA_PACKS}), Manager.start_server

    def opens_the_world(self, *a, **k):
        for name in ("level.dat", "region/r.5.5.mca"):
            (self.server_dir / "world" / name).write_bytes(b"opened")
        return start(self, *a, **k)

    def closed(*a, **k):
        raise KeyError("closed")
    with monkeypatch.context() as m:
        m.setattr(Manager, "start_server", opens_the_world)
        if cut_off:
            m.setattr(Manager, "_rollback", closed)
        setup.first_try(False, **sent, mods=["badmod"])
    assert setup.level() == (b"opened" if cut_off else b"the pack's")
    setup.restart()
    wait_for(lambda: setup.level() == b"the pack's", SLOW)
    wait_for(lambda: not setup.hub.get(setup.sid).m.journal_path.exists(), SLOW)
    assert setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert worlds_in(setup) == {} and not (setup.server / "world-old").exists()


# ------------------------------------------------------------------ a world that was put there by hand (#670)
BY_HAND = {"level.dat": b"by hand", "region/r.9.9.mca": b"by hand", "region/r.7.7.mca": b"by hand", "datapacks/p.zip": b"by hand", "notes.txt": b"by hand"}
KEPT = "There was a world in the server's folder already: it's kept as {}."


def put_by_hand(setup, name="world", instead=True):
    if instead:
        for side in ("", "_nether", "_the_end"):
            shutil.rmtree(setup.server / f"{name}{side}", ignore_errors=True)
    for k, v in {**{f"{name}/{k}": v for k, v in BY_HAND.items()}, f"{name}_nether/DIM-1/region/r.0.0.mca": b"by hand"}.items():
        (setup.server / k).parent.mkdir(parents=True, exist_ok=True)
        (setup.server / k).write_bytes(v)


def is_by_hand(setup, name):
    """The world is whole, and nothing was added to it."""
    return everything_in(setup.server / name) == BY_HAND and everything_in(setup.server / f"{name}_nether") == {"DIM-1/region/r.0.0.mca": b"by hand"}


def packs_own(setup, files):
    return {k: worlds_in(setup).get(k, b"").decode() for k in files if "/" in k} == {k: v for k, v in files.items() if "/" in k}


@pytest.mark.parametrize("first", ["no modpack", "the same modpack", "the same modpack, by hand over its world"])
@pytest.mark.parametrize("theirs, name", [(OWN_WORLD, "world"), (TWO_FOLDERS, "world"), (CASTLE, "castle"), (dict(reversed(OWN_WORLD.items())), "world")],
                         ids=["a world", "a world and its Nether", "a world by another name", "its data packs first"])
def test_a_modpacks_world_doesnt_go_over_one_that_was_put_there_by_hand(setup, http, modrinth, first, theirs, name):
    """It was written over it. It's kept under another name now, and that's said when the server is ready."""
    sent = pack(http, modrinth, **theirs)
    setup.first_try("late", **(without(sent) if first == "no modpack" else sent))
    put_by_hand(setup, name, instead="over" not in first)
    was = worlds_in(setup)
    for n in (2, 3, 4):
        setup.is_down = "late" if n < 4 else False
        assert setup.restart().again(**sent)[0] == 200
        job = setup.wait()
        assert job["ok"] is (n == 4), job["message"]
        assert packs_own(setup, theirs) and setup.worlds().count(f"{name}-old") == 1
        assert {k.replace(name, f"{name}-old", 1): v for k, v in was.items()} == {k: v for k, v in worlds_in(setup).items() if k.startswith(f"{name}-old")}
        assert len([x for x in activity(setup) if f"it's kept as {name}-old" in x]) == 1   # (since the restart)
    assert job["message"].splitlines()[1:] == [KEPT.format(f"{name}-old")]


def test_a_modpack_without_a_world_leaves_it_where_it_is(setup, http, modrinth):
    """...with the modpack's data packs in it; one of its own by the same name was written over."""
    setup.first_try("late", port=25599)
    put_by_hand(setup)
    assert setup.again(**pack(http, modrinth, **DATA_PACKS))[0] == 200
    job = setup.wait()
    assert job["ok"] and "\n" not in job["message"], job["message"]
    assert everything_in(setup.server / "world") == {**BY_HAND, "serverconfig/a.toml": b"pack"} and setup.worlds() == ["world"]
    assert not [x for x in activity(setup) if "it's kept as" in x]


@pytest.mark.parametrize("instead", [True, False], ids=["instead of it", "over it"])
@pytest.mark.parametrize("first, then", [("a modpack's world", {}), ("their own world", {"replace_world": True}), ("their own world", "a new one")],
                         ids=["the modpack's", "theirs", "theirs, then a new one"])
def test_it_isnt_deleted_when_another_world_is_picked(setup, http, modrinth, first, then, instead):
    """...with the one that the first try had brought in (by the modpack, or from the setup page) out of the way, or copied over it."""
    mine = zip_bytes({"Castle/level.dat": WORLD, "Castle/region/r.5.5.mca": b"r"})
    theirs = {**OWN_WORLD, "world/region/r.8.8.mca": "the pack's", "world/datapacks/q.zip": "pack"}
    setup.first_try("late", **(pack(http, modrinth, **theirs) if first == "a modpack's world" else {"port": 25599, "world": setup.upload(data=mine)}))
    put_by_hand(setup, instead=instead)   # (over it: some of what was there is left among it)
    was, sent = everything_in(setup.server / "world"), {"replace_world": True} if then == "a new one" else {**then, "world": setup.other()}
    assert setup.again(port=25599, **sent)[0] == 200
    job = setup.wait()
    assert job["ok"] and job["message"].splitlines()[1:] == [KEPT.format("world-old")], job["message"]
    assert everything_in(setup.server / "world-old") == was and setup.level() == (OTHER if "world" in sent else None)


def test_it_is_kept_over_more_tries_too(setup, http, modrinth):
    """It took the place of the one brought in, and went along with the second try as that one; then another was picked."""
    setup.first_try("late", port=25599, world=setup.upload())
    put_by_hand(setup)
    setup.is_down = "late"
    assert setup.again(port=25599)[0] == 200 and not setup.wait()["ok"] and is_by_hand(setup, "world")
    setup.is_down = False
    assert setup.again(port=25599, world=setup.other(), replace_world=True)[0] == 200 and setup.wait()["ok"]
    assert is_by_hand(setup, "world-old") and setup.level() == OTHER


def test_it_is_kept_when_a_try_was_cut_off_while_it_was_set_aside(setup, http, modrinth, monkeypatch, tmp_path):
    """It took the place of the one brought in, so the second try set it aside for the modpack, and the computer went off.
    Then another world was picked."""
    setup.first_try("late", port=25599, world=setup.upload())
    put_by_hand(setup)
    setup.is_down, copy, real = "late", tmp_path / "then", packupdate.copy_member

    def step(*a, **k):
        if not copy.exists():
            shutil.copytree(setup.root, copy, ignore=shutil.ignore_patterns("*.tmp", "logs"))
        return real(*a, **k)
    with monkeypatch.context() as m:
        m.setattr(packupdate, "copy_member", step)
        assert setup.again(**pack(http, modrinth, **OWN_WORLD))[0] == 200 and not setup.wait()["ok"]
    setup.hub.delete(setup.sid, delete_files=True)
    setup.is_down, setup.sid = False, "copy"
    root = setup.take_up(copy)
    assert setupmod.brought_in(root, setup.server) == setupmod._aside(root)
    assert setup.again(port=25599, world=setup.other(), replace_world=True)[0] == 200 and setup.wait()["ok"]
    assert is_by_hand(setup, "world-old") and setup.level() == OTHER and setup.worlds() == ["world", "world-old"]


def damaged_world(how):
    """A world's .zip whose level.dat is damaged inside. Python opens it, and has another error for each when it's read."""
    packed, name = io.BytesIO(), "Castle/level.dat"
    with zipfile.ZipFile(packed, "w", {"bzip2": zipfile.ZIP_BZIP2, "lzma": zipfile.ZIP_LZMA}.get(how, zipfile.ZIP_DEFLATED)) as z:
        z.writestr(name, WORLD)
        info = z.getinfo(name)
    data = bytearray(packed.getvalue())
    start, listed = info.header_offset + 30 + len(name), data.index(b"PK\1\2")
    if how == "unknown packing":
        data[listed + 10] = 99
    elif how == "a password":
        data[listed + 8] |= 1
    else:   # (lzma: after what says how it's packed)
        data[start + 9 * (how == "lzma"):start + info.compress_size] = b"\xff" * (info.compress_size - 9 * (how == "lzma"))
    return bytes(data)


@pytest.mark.parametrize("how", ["deflated", "bzip2", "lzma", "unknown packing", "a password"])
def test_a_damaged_world_has_no_checksum(tmp_path, how):
    (tmp_path / "w.zip").write_bytes(damaged_world(how))
    assert setupmod._level_sum(tmp_path / "w.zip") == ""


def test_it_is_kept_when_the_one_brought_in_has_no_checksum(setup, monkeypatch):
    """The upload was damaged on the disk after it came in, so it couldn't be brought in; then one was put there by hand, and another
    was picked. A world setup can't tell from its own is kept."""
    real = setupmod._world_in_its_place

    def damaged_by_now(server_dir, spec):
        spec.world_source.write_bytes(damaged_world("deflated"))
        real(server_dir, spec)
    with monkeypatch.context() as m:
        m.setattr(setupmod, "_world_in_its_place", damaged_by_now)
        setup.first_try(False, port=25599, world=setup.upload())
    note = setupmod.noted(setup.root)["world"]
    assert (note["folder"], note["level"]) == ("world", "")
    put_by_hand(setup)
    assert setup.again(port=25599, world=setup.other(), replace_world=True)[0] == 200
    job = setup.wait()
    assert job["ok"] and KEPT.format("world-old") in job["message"], job["message"]
    assert is_by_hand(setup, "world-old") and setup.level() == OTHER


def test_a_new_world_is_a_new_one_when_another_had_made_way(setup, http, modrinth):
    """It had made way for the modpack and the world that was picked with it. It doesn't come back when the page says New world."""
    setup.first_try("late", port=25599)
    put_by_hand(setup)
    setup.is_down = "late"
    assert setup.again(**pack(http, modrinth, **DATA_PACKS), world=setup.upload())[0] == 200 and not setup.wait()["ok"]
    assert setup.level() == WORLD and is_by_hand(setup, "world-old")
    setup.is_down = False
    assert setup.again(port=25599, replace_world=True)[0] == 200
    job = setup.wait()
    assert job["ok"] and job["message"].splitlines()[1:] == [KEPT.format("world-old")], job["message"]
    assert setup.worlds() == ["world-old"] and is_by_hand(setup, "world-old")


def test_the_world_of_the_first_try_still_goes_when_another_is_picked(setup, http, modrinth, monkeypatch, tmp_path):
    """The person has the original: no copy of it is kept, nor said."""
    for nth, which in enumerate(("upload", "own")):
        setup.first_try("late", port=25599 + nth, world=of_the_person(setup, tmp_path, monkeypatch, which))
        assert setup.again(port=25599 + nth, world=setup.other(), replace_world=True)[0] == 200
        job = setup.wait()
        assert job["ok"] and "\n" not in job["message"], job["message"]
        assert worlds_in(setup) == {"world/level.dat": OTHER}


@pytest.mark.parametrize("theirs", [OWN_WORLD, DATA_PACKS], ids=["with a world", "without one"])
def test_it_is_never_lost_wherever_a_try_is_ended(setup, http, modrinth, monkeypatch, tmp_path, theirs):
    """The second try, with a modpack, is ended at each of its steps; the third one is without the modpack: it's in its place again."""
    sent, moments = pack(http, modrinth, **theirs), []
    setup.first_try("late", port=25599)
    put_by_hand(setup)

    def ended_at(module, name):
        real = getattr(module, name)

        def step(*a, **k):
            moments.append(shutil.copytree(setup.root, tmp_path / "moments" / f"{len(moments)}-{name}", ignore=shutil.ignore_patterns("*.tmp", "logs")))
            return real(*a, **k)
        m.setattr(module, name, step)
    setup.is_down = "late"
    with monkeypatch.context() as m:
        for module, name in ((packupdate, "copy_member"), (setupmod, "_take_out"), (setupmod, "_write_note"), (world, "put"), (world, "_bring_along"), (world, "rmtree")):
            ended_at(module, name)
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert len(moments) > 5
    setup.hub.delete(setup.sid, delete_files=True)
    wrong = []
    for copy in moments:
        setup.sid = f"copy{copy.name}".replace("_", "-")
        setup.take_up(copy)
        assert setup.again(port=25599)[0] == 200
        setup.wait()
        there = everything_in(setup.server / "world")
        if {k: there.get(k) for k in BY_HAND} != BY_HAND or setup.worlds() != ["world"]:
            wrong.append((copy.name, sorted(worlds_in(setup)), setup.hub.get(setup.sid).last_job))
        setup.hub.delete(setup.sid, delete_files=True)
    assert not wrong


def test_a_name_in_other_capitals_is_the_same_folder_here(setup, http, modrinth):
    """The modpack calls the world's folder "World", and a world was picked too: on Windows and a Mac that's where the other one
    was (and on a Mac, Python takes the two names for different ones)."""
    setup.first_try("late", port=25599)
    put_by_hand(setup)
    assert setup.again(**pack(http, modrinth, **{"server.properties": "level-name=World\n"}), world=setup.upload())[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    assert setup.level("World") == WORLD and is_by_hand(setup, "world-old") and KEPT.format("world-old") in job["message"]


def test_its_said_too_when_the_modpack_stops_halfway(setup, http, modrinth, monkeypatch):
    """The disk is full after a part of the modpack's world: the other one is under another name by then, and Activity says so."""
    setup.first_try("late", port=25599)
    put_by_hand(setup)
    real, room = packupdate.copy_member, [False, True]
    with monkeypatch.context() as m:
        m.setattr(packupdate, "copy_member", lambda *a: real(*a) if room.pop() else disk_full())
        assert setup.again(**pack(http, modrinth, **OWN_WORLD))[0] == 200 and "space" in setup.wait()["message"]
    assert is_by_hand(setup, "world-old") and len([x for x in activity(setup) if "it's kept as world-old" in x]) == 1
    setup.is_down = True   # (and one that stops before the modpack's files go in has it where it was)
    assert setup.again(**pack(http, modrinth, **OWN_WORLD))[0] == 200 and not setup.wait()["ok"]
    assert is_by_hand(setup, "world") and setup.worlds() == ["world"]


def test_only_paths_in_the_servers_folder_are_taken_from_the_note(tmp_path):
    for files, read in (("x", {}), (["a"], {}), ({"a/b": "a/b.old", "../x": "y", "a": "../../x", "b": 5, "c": "", "/d": "d", "e": "C:/x", "f/": "f"}, {"a/b": "a/b.old"})):
        setupmod.pending_path(tmp_path).parent.mkdir(exist_ok=True)
        setupmod.pending_path(tmp_path).write_text(json.dumps({"kept_files": files}), encoding="utf-8")
        assert setupmod.noted(tmp_path)["kept_files"] == read


def test_only_names_of_folders_are_taken_from_the_note(tmp_path):
    setupmod.mark_pending(tmp_path)
    assert "by_hand" not in setupmod.noted(tmp_path)
    for by_hand, read in (("x", {}), (["world"], {}), ({"world-old": "world", "../x": "world", "a": "../../x", "b": 5, "c": "", ".d": "", "e": "x/y"}, {"world-old": "world", "c": ""})):
        setupmod.pending_path(tmp_path).write_text(json.dumps({"by_hand": by_hand}), encoding="utf-8")
        assert setupmod.noted(tmp_path)["by_hand"] == read


# ------------------------------------------------------------------ the rest of what a modpack brought (#671)
OTHERS = {"config/a.toml": "the pack's", "config/deep/er/b.txt": "the pack's", "kubejs/server_scripts/c.js": "the pack's", "readme.txt": "the pack's",
          "mods/packed-1.0.jar": "PK packed", "resourcepacks/r.zip": "the pack's"}


def the_rest(setup):
    """Everything in the server's folder that isn't of a world, Craft Conductor's own or the stand-in Minecraft's."""
    return {k: v.decode() for k, v in everything_in(setup.server).items() if k in OTHERS or k.split("/")[0] in ("config", "kubejs", "mods", "resourcepacks", "scripts")}


def half_of_it(name, then):
    """packupdate.copy_member that writes half of ``name``, does ``then()``, and goes on."""
    real = packupdate.copy_member

    def step(z, member, folder, parts):
        if "/".join(parts) == name:
            folder.joinpath(*parts[:-1]).mkdir(parents=True, exist_ok=True)
            folder.joinpath(*parts).write_bytes(b"th")
            then()
        return real(z, member, folder, parts)
    return step


def ones_own_there(setup, name):
    """The person puts their own file there, and tries again without the modpack; whether something was there before."""
    was = (setup.server / name).exists()
    (setup.server / name).parent.mkdir(exist_ok=True)
    (setup.server / name).write_bytes(b"PK mine")
    assert setup.current()["local"] == (["packed-1.0.jar"] if name.startswith("mods/") else []), setup.sid
    status, r, _ = setup.again(port=25599)
    assert status == 200 and setup.wait()["ok"], (setup.sid, r)
    assert the_rest(setup) == {name: "PK mine"}, setup.sid
    assert [p.name for p in setup.root.iterdir() if p.name.startswith(".")] == [".craft-conductor"], setup.sid
    return was


THREE = pytest.mark.parametrize("name", ["config/a.toml", "mods/packed-1.0.jar", "readme.txt"])


@THREE
def test_ones_own_file_stays_where_the_disk_was_full(setup, http, modrinth, monkeypatch, name):
    """The first try ended in the middle of a file of the modpack's. One's own of that name was deleted at the next try."""
    with monkeypatch.context() as m:
        m.setattr(packupdate, "copy_member", half_of_it(name, disk_full))
        setup.first_try(False, **pack(http, modrinth, **OTHERS))
    assert not ones_own_there(setup, name)


@THREE
def test_ones_own_file_stays_where_craft_conductor_was_closed(setup, http, modrinth, monkeypatch, tmp_path, name):
    """The same when it was closed then, just before the whole file went to its place, or just after."""
    moments, move, root = [], private.replace, setup.hub.home / "servers" / "second"

    def closed(when):
        moments.append(when)
        shutil.copytree(root, tmp_path / when, ignore=shutil.ignore_patterns("*.tmp", "logs"))

    def moved(src, dest):
        its = dest == root / "server" / name
        if its:
            closed("before")
        move(src, dest)
        if its:
            closed("after")
    with monkeypatch.context() as m:
        m.setattr(packupdate, "copy_member", half_of_it(name, lambda: closed("half")))
        m.setattr(private, "replace", moved)
        setup.first_try("late", **pack(http, modrinth, **OTHERS))
    setup.hub.delete(setup.sid, delete_files=True)
    for when in moments:
        setup.sid = f"closed-{when}"
        setup.take_up(tmp_path / when)
        assert ones_own_there(setup, name) == (when == "after")
        setup.hub.delete(setup.sid, delete_files=True)
    assert moments == ["half", "before", "after"]


@pytest.mark.parametrize("next_try", ["no modpack", "another one", "the same one"])
def test_a_modpacks_other_files_go_with_it(setup, http, modrinth, next_try):
    """Its settings, scripts and packed mods stayed: when one of those had stopped Minecraft, so did the next try."""
    sent = pack(http, modrinth, **OTHERS, **DATA_PACKS)
    setup.first_try("late", **sent)
    assert the_rest(setup) == OTHERS
    expected = OTHERS
    if next_try == "no modpack":
        sent, expected = without(sent), {}
    elif next_try == "another one":
        sent = pack(http, modrinth, **(expected := {"config/a.toml": "another", "scripts/z.zs": "another"}))
    assert setup.restart().again(**sent)[0] == 200 and setup.wait()["ok"]
    assert {k: v for k, v in the_rest(setup).items() if "good" not in k.lower()} == expected
    assert not [d for d in setup.server.rglob("*") if d.is_dir() and not any(d.iterdir()) and d.name != "mods"]   # (nor empty folders)


def test_what_the_person_changed_or_had_there_stays(setup, http, modrinth):
    setup.first_try("late", port=25599, local_mods=[setup.upload("mine-1.0.jar", b"PK mine")])
    (setup.server / "config").mkdir(exist_ok=True)
    (setup.server / "config" / "before.txt").write_bytes(b"mine")
    sent = pack(http, modrinth, **{**OTHERS, "config/before.txt": "the pack's", "mods/mine-1.0.jar": "PK the pack's"})
    setup.is_down = "late"
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert setup.current()["local"] == ["mine-1.0.jar"]   # (it stays without the modpack, so it's in the form)
    (setup.server / "config" / "a.toml").write_bytes(b"changed")
    (setup.server / "config" / "deep" / "mine.txt").write_bytes(b"mine")
    setup.is_down = False
    assert setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert the_rest(setup) == {"config/a.toml": "changed", "config/deep/mine.txt": "mine", "config/before.txt": "mine", "mods/mine-1.0.jar": "PK mine"}


# ------------------------------------------------------------------ what the person puts there by hand has to make way (#687)
KEPT_FILES = "There were files in the server's folder that the modpack or the world has too: they're kept as {}."


def test_ones_own_files_with_the_names_of_the_modpacks_are_kept(setup, http, modrinth):
    """The next try's modpack was written over them. One that's the same is nobody's but theirs; a try later they aren't kept twice."""
    setup.first_try("late", port=25599)
    mine = {"config/a.toml": "mine", "mods/packed-1.0.jar": "PK mine", "readme.txt": "mine", "resourcepacks/r.zip": "the pack's"}
    for k, v in mine.items():
        (setup.server / k).parent.mkdir(exist_ok=True)
        (setup.server / k).write_text(v)
    sent = pack(http, modrinth, **OTHERS)
    kept = {"config/a.toml.old": "mine", "mods/packed-1.0 (2).jar.disabled": "PK mine", "readme.txt.old": "mine"}

    def there():
        return {k: v for k, v in {**the_rest(setup), **{k: (setup.server / k).read_text() for k in kept if (setup.server / k).exists()}}.items() if "good" not in k.lower()}
    for n in (1, 2, 3):
        if n == 3:   # (one more is changed after a try: each of them is kept once)
            (setup.server / "config" / "deep" / "er" / "b.txt").write_text("changed")
            kept["config/deep/er/b.txt.old"] = "changed"
        setup.is_down = "late" if n < 3 else False
        assert setup.restart().again(**sent)[0] == 200
        job = setup.wait()
        assert job["ok"] is (n == 3), job["message"]
        assert there() == {**OTHERS, **kept}
        assert len([x for x in activity(setup) if "they're kept as config/a.toml.old" in x]) == 1
        if n < 3:
            assert setup.current()["local"] == ["packed-1.0.jar"]   # (theirs comes back when the modpack goes)
    assert job["message"].splitlines()[1:] == [KEPT_FILES.format(", ".join(sorted(kept)))]


@pytest.mark.parametrize("same", [False, True])
def test_they_have_their_names_back_without_the_modpack(setup, http, modrinth, same):
    """...unless there's something else by then. What was changed by hand since goes along."""
    setup.first_try("late", port=25599)
    names = ("config/a.toml", "config/deep/er/b.txt", "readme.txt")
    for k in names:
        (setup.server / k).parent.mkdir(parents=True, exist_ok=True)
        (setup.server / k).write_text("mine")
    sent = pack(http, modrinth, **OTHERS)
    setup.is_down = "late"
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    (setup.server / "config" / "a.toml.old").write_text("mine, changed")
    (setup.server / "readme.txt").write_text("another of mine")
    if same:   # (a mod that writes the same file anew each time)
        (setup.server / "readme.txt").write_text("mine")
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
        assert sorted(p.name for p in setup.server.glob("readme*")) == ["readme.txt", "readme.txt.old"]
    setup.is_down = False
    assert setup.again(**without(sent))[0] == 200
    job = setup.wait()
    assert job["ok"] and "\n" not in job["message"], job["message"]
    expected = {"config/a.toml": "mine, changed", "config/deep/er/b.txt": "mine"}
    assert the_rest(setup) == {**expected, **({} if same else {"readme.txt": "another of mine"})}
    assert (setup.server / "readme.txt.old").read_text() == "mine"


@pytest.fixture
def as_here(tmp_path):
    """A path as this computer's disk takes it: on Windows and most Macs "A.toml" and "a.toml" are one file, on Linux two."""
    (tmp_path / "capitals").touch()
    return str.lower if (tmp_path / "CAPITALS").exists() else str


TWO_NAMES = {   # (what a modpack has by two names, in this order; and its other version)
    "its files": ({"config/A.toml": "1", "config/a.toml": "2", "Kubejs/b.js": "1", "kubejs/b.js": "2", "Kubejs/c.js": "1", "scripts/Deep/D.zs": "1", "Scripts/deep/d.zs": "2",
                   "mods/Own-1.0.jar": "PK 1", "mods/own-1.0.jar": "PK 2", "Mods/other-1.0.jar": "PK 1"},
                  {"config/a.toml": "3", "config/A.toml": "4", "KUBEJS/b.js": "3", "Scripts/Deep/d.zs": "3", "scripts/deep/D.zs": "4", "mods/OWN-1.0.jar": "PK 3"}),
    "its world": ({"World/level.dat": "1", "World/region/r.0.0.mca": "1", "world/level.dat": "2", "world/region/r.1.1.mca": "2"},
                  {"world/level.dat": "3", "WORLD/region/r.0.0.mca": "4"}),
    "its world's land": ({"World/level.dat": "1", "World/region/r.0.0.mca": "1", "world/region/r.0.0.mca": "2", "world/datapacks/p.zip": "2"},
                         {"World/level.dat": "3", "world/region/r.0.0.mca": "4"}),
    "its world with the Nether beside it": ({"World/level.dat": "1", "World_Nether/level.dat": "1", "world_nether/level.dat": "2", "world_nether/DIM-1/region/r.0.0.mca": "2"},
                                            {"WORLD/level.dat": "3", "world_nether/level.dat": "3"}),
}


@pytest.mark.parametrize("then", ["the same one", "its other version", "no modpack"])
@pytest.mark.parametrize("what", TWO_NAMES)
def test_a_modpack_with_a_file_by_two_names(setup, http, modrinth, as_here, what, then):
    """The names differ in capitals only: the first of the two was taken for one of the person's, and kept as such."""
    one, other = TWO_NAMES[what]

    def there():
        return {as_here(k): v.decode() for k, v in everything_in(setup.server).items() if v[-1:].isdigit() and len(v) < 5}
    setup.first_try("late", **(sent := pack(http, modrinth, **one)))
    assert there() == {as_here(k): v for k, v in one.items()}
    if then != "the same one":
        sent, one = (without(sent), {}) if then == "no modpack" else (pack(http, modrinth, **other), other)
    for last in (False, True):
        setup.is_down = False if last else "late"
        assert setup.restart().again(**sent)[0] == 200
        job = setup.wait()
        assert job["ok"] is last and "kept as" not in job["message"] + "\n".join(activity(setup)), job["message"]
        assert there() == {as_here(k): v for k, v in one.items()}
        assert not [p for p in setup.server.rglob("*") if ".old" in p.name or "-old" in p.name or p.name.endswith(".disabled")]


@pytest.mark.parametrize("name, kept", [("Config/A.toml", "config/a.toml.old"), ("Mods/PACKED-1.0.jar", "mods/packed-1.0 (2).jar.disabled")])
def test_ones_own_file_by_its_name_in_other_capitals(setup, http, modrinth, as_here, name, kept):
    """...makes way once for the two of the modpack's, and comes back without it. (On Linux it's in nobody's way.)"""
    setup.first_try("late", port=25599)
    (setup.server / name).parent.mkdir(exist_ok=True)
    (setup.server / name).write_text("PK mine")
    at = as_here(kept if as_here(name) != name else name)
    files = {"config/a.toml": "1", "config/A.toml": "2", "mods/packed-1.0.jar": "PK 1", "mods/Packed-1.0.jar": "PK 2"}

    def mine():
        return [as_here(k) for k, v in everything_in(setup.server).items() if v == b"PK mine"]
    for last in (False, True):
        setup.is_down = False if last else "late"
        assert setup.restart().again(**(sent := pack(http, modrinth, **files)))[0] == 200 and setup.wait()["ok"] is last
        assert mine() == [at]
    assert (setup.wait()["message"].splitlines()[1:] == [KEPT_FILES.format(kept)]) is (at != name)


@pytest.mark.parametrize("last", [False, True])
def test_ones_own_file_in_other_capitals_comes_back(setup, http, modrinth, as_here, last):
    """``last``: it's the same as the first of the modpack's two, so it only makes way for the second one."""
    setup.first_try("late", port=25599)
    (setup.server / "config").mkdir(exist_ok=True)
    (setup.server / "config" / "A.TOML").write_text("1" if last else "mine")
    setup.is_down = "late"
    sent = pack(http, modrinth, **{"config/a.toml": "1", "config/A.toml": "2"})
    for _ in range(2):
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    setup.is_down = False
    assert setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert {as_here(k): v for k, v in the_rest(setup).items()} == {as_here("config/A.TOML"): "1" if last else "mine"}


@pytest.mark.parametrize("during", [False, True])
def test_ones_own_world_by_its_name_in_other_capitals(setup, http, modrinth, as_here, during):
    """It makes way as a whole, with its Nether, for a modpack that has its own by two names; also one that's put there while that goes in."""
    setup.first_try("late", port=25599)
    real, yours = packupdate.copy_member, {"level.dat": OTHER, "region/r.0.0.mca": b"mine", "datapacks/hers.zip": b"mine"}

    def put_it_there():
        for k, v in {**{f"world/{k}": v for k, v in yours.items()}, "WORLD_NETHER/level.dat": OTHER}.items():
            (setup.server / k).parent.mkdir(parents=True, exist_ok=True)
            (setup.server / k).write_bytes(v)

    def copy(z, member, folder, parts):
        if during and parts == ("world", "region", "r.1.1.mca"):
            put_it_there()
        return real(z, member, folder, parts)
    sent = pack(http, modrinth, **TWO_NAMES["its world"][0])
    if not during:
        put_it_there()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(packupdate, "copy_member", copy)
        setup.is_down = "late"
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    setup.is_down = False
    assert setup.again(**sent)[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    assert everything_in(setup.server / "world-old") == yours and KEPT.format("world-old") in job["message"].splitlines()
    assert sorted(as_here(p.name) for p in setup.server.glob("*_*") if (p / "level.dat").exists()) == [as_here("WORLD_NETHER") if as_here is str else "world-old_nether"]
    assert setup.level() == b"2" and (setup.server / "world" / "region" / "r.1.1.mca").read_bytes() == b"2"


def test_the_list_of_a_modpacks_files_is_read_once(setup, http, modrinth, monkeypatch):
    """...when a file is in the way of each of them (all of the modpack unzipped there by hand): it was read for each one."""
    files = {f"config/{n}.toml": f"the pack's {n}" for n in range(40)}
    setup.first_try("late", port=25599)
    (setup.server / "config").mkdir(exist_ok=True)
    for k in files:
        (setup.server / k).write_text("mine" if k.endswith("7.toml") else files[k])
    read, real = [], setupmod._packs_files
    monkeypatch.setattr(setupmod, "_packs_files", lambda root: (read.append(1), real(root))[1])
    assert setup.again(**pack(http, modrinth, **files))[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    assert len(read) < 10
    assert the_rest(setup).items() >= {**files, **{f"config/{n}.toml.old": "mine" for n in (7, 17, 27, 37)}}.items()


def test_the_list_thats_kept_up_with_is_the_one_on_the_disk(tmp_path):
    """Also after it's gone, or was changed by something else."""
    (server := tmp_path / "server").mkdir()
    (tmp_path / ".craft-conductor").mkdir()
    setupmod.mark_pending(tmp_path)

    def put(name, data):
        setupmod.put_packs_file(tmp_path, server, ("config", name), lambda folder: ((folder / "config").mkdir(exist_ok=True), (folder / "config" / name).write_bytes(data)) and None)
        assert dict(setupmod._so_far(tmp_path)) == dict(setupmod._packs_files(tmp_path))
    for name, data in (("a", b"1"), ("b", b"1"), ("a", b"2"), ("c", b"1")):
        put(name, data)
    setupmod.packs_files_out(tmp_path, server)
    assert setupmod._so_far(tmp_path) == {} and not (server / "config").exists()
    put("a", b"1")
    path = setupmod._packs_list(tmp_path)
    path.write_bytes(path.read_bytes() + b'\n["config/z", "new"]\n["config/z')
    put("b", b"1")
    assert set(setupmod._so_far(tmp_path)) == {"config/a", "config/b", "config/z"}


@pytest.mark.parametrize("then", ["the same choices", "no modpack", "another world"])
def test_what_was_put_in_the_worlds_place_while_it_was_set_aside_stays(setup, http, modrinth, then):
    """Craft Conductor was closed while a modpack went in: only the modpack's data packs are in the world's folder then."""
    sent = pack(http, modrinth, **DATA_PACKS)
    setup.first_try("late", **sent, world=setup.upload())
    aside, there = setupmod._aside(setup.root), setup.server / "world"
    aside.parent.mkdir(parents=True, exist_ok=True)
    there.rename(aside)
    setupmod.put_packs_file(setup.root, setup.server, ("world", "datapacks", "p.zip"),
                            lambda folder: ((folder / "world" / "datapacks").mkdir(parents=True, exist_ok=True), (folder / "world" / "datapacks" / "p.zip").write_bytes(b"pack")) and None)
    (there / "datapacks" / "hers.zip").write_bytes(b"mine")
    if then == "no modpack":
        sent = without(sent)
    assert setup.restart().again(**sent, **({"world": setup.other(), "replace_world": True} if then == "another world" else {}))[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    at = setup.server / ("world-old" if then == "another world" else "world")
    assert (at / "level.dat").read_bytes() == WORLD and (at / "datapacks" / "hers.zip").read_bytes() == b"mine"
    assert setup.level() == (OTHER if then == "another world" else WORLD)
    assert (there / "datapacks" / "p.zip").exists() is (then != "no modpack")


@pytest.mark.parametrize("cut_off", [False, True])
@pytest.mark.parametrize("then", ["the same modpack", "no modpack", "one was changed after the try"])
def test_what_the_test_start_writes_in_the_modpacks_files_isnt_the_persons(setup, http, modrinth, monkeypatch, then, cut_off):
    """Mods write their settings files anew as Minecraft starts. A start that failed is undone, those files too: at once, or
    when Craft Conductor, closed in the middle of it, is opened again. So none of them is kept as if somebody had put it there."""
    modrinth.project("BADMOD", "badmod", "Bad mod")
    modrinth.version("BADMOD", "1.0", ["1.21.1"], filename="crash-1.0.jar")
    sent, start, starts = pack(http, modrinth, **OTHERS), Manager.start_server, []

    def writes_settings(self, *a, **k):
        starts.append({k: v for k, v in the_rest(setup).items() if "Good" not in k} if setup.sid else None)
        for name in ("config/a.toml", "config/deep/er/b.txt", "config/new.toml"):
            (self.server_dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.server_dir / name).write_text("by a mod")
        return start(self, *a, **k)

    def closed(*a, **k):
        raise KeyError("closed")
    monkeypatch.setattr(Manager, "start_server", writes_settings)
    with monkeypatch.context() as m:
        if cut_off:
            m.setattr(Manager, "_rollback", closed)
        setup.first_try(False, **sent, mods=["badmod"])
    assert len(starts) == 1 and (setup.server / "config" / "new.toml").exists() is cut_off
    if cut_off:
        setup.restart()
        wait_for(lambda: not setup.hub.get(setup.sid).m.journal_path.exists(), SLOW)
    assert the_rest(setup) == OTHERS
    if "changed" in then:
        (setup.server / "config" / "a.toml").write_text("mine")
    assert setup.again(**(without(sent) if then == "no modpack" else sent))[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    if "changed" in then:
        assert starts[1] == {**OTHERS, "config/a.toml.old": "mine"} and job["message"].splitlines()[1:] == [KEPT_FILES.format("config/a.toml.old")]
    else:
        assert starts[1] == ({} if then == "no modpack" else OTHERS) and "\n" not in job["message"], job["message"]
        assert not [*setup.server.rglob("*.old*")] and not [x for x in activity(setup) if "they're kept as" in x]


@pytest.mark.parametrize("modpack", [False, True])
def test_a_world_put_there_during_the_test_start_stays(setup, http, modrinth, monkeypatch, modpack):
    """The start fails and the folder is put back as it was before it: a world by a name of its own, and a .zip, went with it (#689)."""
    modrinth.project("BADMOD", "badmod", "Bad mod")
    modrinth.version("BADMOD", "1.0", ["1.21.1"], filename="crash-1.0.jar")
    sent, start, starts = pack(http, modrinth, **OTHERS) if modpack else {}, Manager.start_server, []

    def meanwhile(self, *a, **k):
        if not starts:
            for name in ("Our Castle", "Our Castle_nether", "world"):
                (self.server_dir / name / "region").mkdir(parents=True)
                (self.server_dir / name / "level.dat").write_bytes(b"by the start" if name == "world" else b"by hand")
                (self.server_dir / name / "region" / "r.9.9.mca").write_bytes(b"by hand")
            (self.server_dir / "Old.zip").write_bytes(b"mine")
        starts.append(1)
        return start(self, *a, **k)
    monkeypatch.setattr(Manager, "start_server", meanwhile)
    setup.first_try(False, **sent, mods=["badmod"])
    said = "Added since the update began, so kept in the server's folder: Old.zip, Our Castle, Our Castle_nether"
    assert said in setup.wait()["message"].splitlines(), setup.wait()["message"]
    assert setup.worlds() == ["Our Castle", "Our Castle_nether"] and the_rest(setup) == (OTHERS if modpack else {})
    assert setup.again(**sent)[0] == 200   # (the next try leaves it alone, and has nothing to say about it)
    job = setup.wait()
    assert job["ok"] and "\n" not in job["message"], job["message"]
    for name in ("Our Castle", "Our Castle_nether"):
        assert everything_in(setup.server / name) == {"level.dat": b"by hand", "region/r.9.9.mca": b"by hand"}
    assert (setup.server / "Old.zip").read_bytes() == b"mine"


def test_they_are_never_lost_wherever_a_try_is_ended(setup, http, modrinth, monkeypatch, tmp_path):
    setup.first_try("late", port=25599)
    mine = {"config/a.toml": b"mine", "mods/packed-1.0.jar": b"PK mine"}
    for k, v in mine.items():
        (setup.server / k).parent.mkdir(exist_ok=True)
        (setup.server / k).write_bytes(v)
    sent, moments, root = pack(http, modrinth, **OTHERS), [], setup.root

    def ended_at(module, name):
        real = getattr(module, name)

        def step(*a, **k):
            moments.append(tmp_path / f"{len(moments)}-{name}")
            shutil.copytree(root, moments[-1], ignore=shutil.ignore_patterns("*.tmp", "*.part", "logs"))
            return real(*a, **k)
        return step
    with monkeypatch.context() as m:
        for module, name in ((setupmod, "_write_note"), (setupmod, "rename"), (packupdate, "copy_member"), (private, "replace")):
            m.setattr(module, name, ended_at(module, name))
        setup.is_down = "late"
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert sum("rename" in p.name for p in moments) == 2
    for copy in moments:
        setupmod.packs_files_out(copy, copy / "server")   # (what the next try begins with)
        found = {k: v for k, v in everything_in(copy / "server").items() if k.split("/")[0] in ("config", "mods") and "good" not in k.lower()}
        assert found == mine and not setupmod.noted(copy)["kept_files"], copy.name


# ------------------------------------------------------------------ a data pack put where there's no world yet (#693)
PICKED = {"level.dat": WORLD, "datapacks/both.zip": b"the world's", "datapacks/same.zip": b"same"}
PUT_THERE = {"datapacks/both.zip": b"mine", "datapacks/mine.zip": b"mine too", "datapacks/same.zip": b"same", "notes/a.txt": b"mine as well"}


def put_there(folder, files=PUT_THERE):
    for k, v in files.items():
        (folder / k).parent.mkdir(parents=True, exist_ok=True)
        (folder / k).write_bytes(v)


def said_once(setup, name):
    """At the end, and in Activity."""
    told = setup.wait()["message"].splitlines()[1:]
    return told == [KEPT_FILES.format(name)] and len([x for x in activity(setup) if f"kept as {name}" in x]) == 1


@pytest.mark.parametrize("instead", [False, True])
def test_a_data_pack_goes_into_the_world_picked_next(setup, instead):
    """One by the name of the world's own was gone without a word; with replace_world, all of them were."""
    setup.first_try("late", port=25599)
    put_there(setup.server / "world")
    put_there(setup.server / "world_nether", {"mine.txt": b"mine"})
    picked = setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in PICKED.items()}))
    assert setup.again(port=25599, world=picked, **({"replace_world": True} if instead else {}))[0] == 200
    assert setup.wait()["ok"] and said_once(setup, "world/datapacks/both.zip.old"), setup.wait()["message"]
    assert everything_in(setup.server / "world") == {**PUT_THERE, **PICKED, "datapacks/both.zip.old": b"mine"}
    assert everything_in(setup.server / "world_nether") == {"mine.txt": b"mine"}
    assert sorted(p.name for p in setup.server.iterdir() if "world" in p.name) == ["world", "world_nether"]


def test_a_data_pack_stays_for_a_new_world(setup):
    setup.first_try("late", port=25599)
    put_there(setup.server / "world")
    assert setup.again(port=25599, replace_world=True)[0] == 200
    job = setup.wait()
    assert job["ok"] and "\n" not in job["message"], job["message"]
    assert everything_in(setup.server / "world") == PUT_THERE


@pytest.mark.parametrize("mine", [False, True])
def test_a_modpacks_data_pack_gives_way_to_the_worlds_without_a_word(setup, http, modrinth, mine):
    """...unlike the person's own by that name, which made way for the modpack's before."""
    sent = pack(http, modrinth, **{"world/datapacks/both.zip": "the pack's", "world/datapacks/p.zip": "the pack's"})
    setup.first_try("late", **sent)
    if mine:
        put_there(setup.server / "world", {"datapacks/both.zip": b"mine"})
    world_id = setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in PICKED.items()}))
    for more in ({"world": world_id, "replace_world": True}, {}):
        setup.is_down = bool(more) and "late"
        assert setup.again(**sent, **more)[0] == 200 and setup.wait()["ok"] is not bool(more), setup.wait()["message"]
        assert everything_in(setup.server / "world") == {**PICKED, "datapacks/p.zip": b"the pack's", **({"datapacks/both.zip.old": b"mine"} if mine else {})}
    assert len([x for x in activity(setup) if "kept as world/datapacks/both.zip.old" in x]) == mine


@pytest.mark.parametrize("then", ["the same world", "another one"])
def test_two_data_packs_by_one_name(setup, then):
    """One is in the world that was set aside as Craft Conductor was cut off, one was put in its place meanwhile: that one was gone."""
    setup.first_try(port=25599, world=setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in PICKED.items()})))
    aside = setupmod._aside(setup.root)
    aside.parent.mkdir(parents=True)
    (setup.server / "world").rename(aside)
    put_there(setup.server / "world")
    more = {"world": setup.other(), "replace_world": True} if then == "another one" else {}
    assert setup.restart().again(port=25599, **more)[0] == 200
    job, folder = setup.wait(), "world-old" if more else "world"
    assert job["ok"] and everything_in(setup.server / folder) == {**PUT_THERE, **PICKED, "datapacks/both.zip.old": b"mine"}, job["message"]
    if more:
        assert setup.level() == OTHER and KEPT.format("world-old") in job["message"].splitlines()
    else:
        assert said_once(setup, "world/datapacks/both.zip.old")


FOLDERS = {"datapacks/both.zip/pack.mcmeta": b"mine", "datapacks/both.zip/data/deep/a.json": b"mine", "notes/a.txt": b"mine", "datapacks/a pack": b"mine"}


@pytest.mark.parametrize("modpack", [False, True])
def test_a_folder_of_theirs_where_the_world_has_a_file(setup, http, modrinth, modpack):
    """...is kept as a whole, without what the modpack has in it, and so is a file where the world has a folder. The folder was gone without a word."""
    sent = pack(http, modrinth, **{"world/notes/p.txt": "the pack's", "world/datapacks/both.zip/p.json": "the pack's"}) if modpack else {"port": 25599}
    setup.first_try("late", **sent)
    put_there(setup.server / "world", FOLDERS)
    picked = {**PICKED, "notes": b"the world's", "datapacks/a pack/pack.mcmeta": b"the world's"}
    kept = {"datapacks/both.zip.old/pack.mcmeta": b"mine", "datapacks/both.zip.old/data/deep/a.json": b"mine", "notes.old/a.txt": b"mine", "datapacks/a pack.old": b"mine"}
    setup.is_down = "late"
    assert setup.again(**sent, world=setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in picked.items()})))[0] == 200 and not setup.wait()["ok"]
    assert everything_in(setup.server / "world") == {**picked, **kept}
    names = "world/datapacks/a pack.old, world/datapacks/both.zip.old, world/notes.old"
    assert len([x for x in activity(setup) if f"kept as {names}" in x]) == 1
    if not modpack:   # (it gets its own name back when that's free, like a file)
        (setup.server / "world" / "notes").unlink()
        picked["notes/a.txt"] = kept.pop("notes.old/a.txt")
        del picked["notes"]
    setup.is_down = False
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"], setup.wait()["message"]
    assert everything_in(setup.server / "world") == {**picked, **kept}


def test_a_world_that_cant_come_in_leaves_it_as_it_was(setup, monkeypatch):
    """...and nothing says that it's kept under another name."""
    from craft_conductor import world
    setup.first_try("late", port=25599)
    put_there(setup.server / "world")
    sent = {"port": 25599, "world": setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in PICKED.items()}))}
    with monkeypatch.context() as m:
        real = world._bring_along
        m.setattr(world, "_bring_along", lambda *a: (real(*a), disk_full()))
        assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    assert everything_in(setup.server / "world") == PUT_THERE and not [x for x in activity(setup) if "kept as" in x]
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"] and said_once(setup, "world/datapacks/both.zip.old")


def test_a_data_pack_is_never_lost_wherever_its_ended(setup, monkeypatch, tmp_path):
    from craft_conductor import world
    setup.first_try("late", port=25599)
    put_there(setup.server / "world")
    moments, root = [], setup.root

    def ended_at(module, name):
        real = getattr(module, name)

        def step(*a, **k):
            moments.append(tmp_path / f"{len(moments)}-{name}")
            shutil.copytree(root, moments[-1], ignore=shutil.ignore_patterns("*.tmp", "*.part", "logs"))
            return real(*a, **k)
        return step
    picked = setup.upload(data=zip_bytes({f"Castle/{k}": v for k, v in PICKED.items()}))
    with monkeypatch.context() as m:
        for module, name in ((setupmod, "_write_note"), (setupmod, "world_back"), (world, "put"), (world, "_bring_along"), (world, "rmtree")):
            m.setattr(module, name, ended_at(module, name))
        assert setup.again(port=25599, world=picked, replace_world=True)[0] == 200 and setup.wait()["ok"]
    assert any((copy / "server" / ".world.replaced").exists() for copy in moments)
    for copy in moments:   # (what the next try begins with)
        world.recover(copy / "server" / "world")
        setupmod.packs_files_out(copy, copy / "server")
        setupmod._clear_away(copy, copy / "server")
        there = everything_in(copy / "server" / "world")
        assert b"mine" in (there["datapacks/both.zip"], there.get("datapacks/both.zip.old")) and there["datapacks/mine.zip"] == b"mine too", copy.name


@pytest.mark.parametrize("when", ["before its files go in", "after the first ones"])
@pytest.mark.parametrize("theirs", [OWN_WORLD, dict(reversed(OWN_WORLD.items())), DATA_PACKS], ids=["a world", "its data packs first", "only data packs"])
@pytest.mark.parametrize("chosen", [False, True], ids=["a new world", "a world chosen"])
def test_a_world_copied_there_during_a_try_makes_way_too(setup, http, modrinth, monkeypatch, theirs, when, chosen):
    """Only the ones that were there as the try began did: the modpack's world was written over it."""
    sent, real, n = pack(http, modrinth, **theirs), packupdate.copy_member, []
    setup.first_try("late", port=25599, **({"world": setup.upload()} if chosen else {}))

    def meanwhile(z, member, folder, parts):
        n.append(parts)
        if len(n) == (1 if "before" in when else 2):
            put_by_hand(setup, instead=False)
        return real(z, member, folder, parts)
    monkeypatch.setattr(packupdate, "copy_member", meanwhile)
    setup.is_down = "late"
    assert setup.again(**sent)[0] == 200 and not setup.wait()["ok"]
    over_it = not chosen and "after" in when and next(iter(theirs)) == "world/level.dat"
    at = "world-old" if chosen or theirs is not DATA_PACKS else "world"
    if over_it:   # (its level.dat was gone by then)
        assert "copied into the server's folder" in setup.wait()["message"] and "Yours is kept" in setup.wait()["message"]
        at = next(p.parent.name for p in setup.server.glob("*/level.dat"))
    here = everything_in(setup.server / at)
    assert {k: here.get(k) for k in BY_HAND} == BY_HAND and (setup.server / f"{at}_nether" / "DIM-1" / "region" / "r.0.0.mca").read_bytes() == b"by hand"
    if at == "world-old":
        assert len([x for x in activity(setup) if "it's kept as world-old" in x]) == 1
        assert over_it or setup.level() == (WORLD if chosen else b"the pack's") and (is_by_hand(setup, at) or theirs is DATA_PACKS)
    monkeypatch.setattr(packupdate, "copy_member", real)
    if over_it:
        setup.is_down = False
        assert setup.again(**sent)[0] == 200 and setup.wait()["ok"] and packs_own(setup, theirs) and is_by_hand(setup, "world-old")
        return
    setup.is_down = False
    assert setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    here = everything_in(setup.server / ("world-old" if chosen else "world"))
    assert {k: here.get(k) for k in BY_HAND} == BY_HAND


@pytest.mark.parametrize("added", ["datapacks/hers.zip", "notes.txt", "datapacks/came.zip", "datapacks/folder/pack.mcmeta", None])
@pytest.mark.parametrize("which", ["upload", "own"])
def test_what_was_put_in_the_world_of_the_first_try_stays_with_it(setup, http, modrinth, tmp_path, monkeypatch, which, added):
    """Another world is chosen: the one before went, with the data pack that the person had put in it since, also in the place
    of the one that came with it."""
    was = {"level.dat": WORLD, "datapacks/came.zip": b"came", "datapacks/folder/pack.mcmeta": b"came", "region/r.0.0.mca": b"came"}
    sent = pack(http, modrinth, **DATA_PACKS)   # (what the modpack put in it isn't the person's)
    setup.first_try("late", **sent, world=of_the_person(setup, tmp_path, monkeypatch, which, was))
    if added:
        (setup.server / "world" / added).write_bytes(b"one of mine")
    assert setup.again(port=25599, world=setup.other(), replace_world=True)[0] == 200
    job = setup.wait()
    assert job["ok"] and setup.level() == OTHER, job["message"]
    if added:
        assert everything_in(setup.server / "world-old") == {**was, added: b"one of mine"} and job["message"].splitlines()[1:] == [KEPT.format("world-old")]
    else:
        assert setup.worlds() == ["world"] and "\n" not in job["message"]


def test_a_mod_file_of_ones_own_thats_the_same_as_the_modpacks_stays(setup, http, modrinth):
    """It's added on the setup page as the modpack is taken off."""
    sent = pack(http, modrinth, **OTHERS)
    setup.first_try("late", **sent)
    assert setup.again(**without(sent), local_mods=[setup.upload("packed-1.0.jar", b"PK packed")])[0] == 200 and setup.wait()["ok"]
    assert the_rest(setup) == {"mods/packed-1.0.jar": "PK packed"}


def test_the_form_has_ones_own_mod_files_not_the_modpacks(setup, http, modrinth, monkeypatch):
    """Opened again, it listed a packed mod as one of the person's: with the modpack taken off it was still in the form. A
    file is only read again once it has changed."""
    sent = pack(http, modrinth, **OTHERS, **{"mods/b-1.0.jar": "PK b"})
    setup.first_try("late", **sent, local_mods=[setup.upload("mine-1.0.jar", b"PK mine")])
    read, real = [], http_module.sha1_file
    monkeypatch.setattr(http_module, "sha1_file", lambda path: (read.append(Path(path).name), real(path))[1])
    setup.restart()
    assert [setup.current()["local"] for _ in range(3)] == [["mine-1.0.jar"]] * 3
    assert sorted(x for x in read if x.endswith(".jar")) == ["b-1.0.jar", "packed-1.0.jar"]
    (setup.server / "mods" / "b-1.0.jar").write_bytes(b"PK another of mine")   # (in its place: this one stays, so it can be taken off)
    assert setup.current()["local"] == ["b-1.0.jar", "mine-1.0.jar"]
    setupmod._packs_list(setup.root).unlink()   # (a first try by an earlier version: nobody knows)
    assert setup.current()["local"] == ["b-1.0.jar", "mine-1.0.jar", "packed-1.0.jar"]


def test_a_packed_mod_that_stops_minecraft_is_gone_at_the_next_try(setup, http, modrinth):
    sent = pack(http, modrinth, **{"mods/crash-1.0.jar": "PK crash", "config/a.toml": "x"})
    setup.first_try(False, **sent)
    assert the_rest(setup)
    assert setup.again(**without(sent))[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    assert the_rest(setup) == {}


def test_taking_a_modpacks_files_out_is_finished_when_it_was_cut_off(setup, http, modrinth, monkeypatch):
    sent, real, left = pack(http, modrinth, **OTHERS, **OWN_WORLD), setupmod.private.unlink, [3]
    setup.first_try("late", **sent)

    def cut(path):
        left[0] -= 1
        if not left[0]:
            raise PermissionError("in use")
        return real(path)
    with monkeypatch.context() as m:
        m.setattr(setupmod.private, "unlink", cut)
        assert setup.again(**without(sent))[0] == 200 and "in use" in setup.wait()["message"]
    assert 0 < len({**the_rest(setup), **worlds_in(setup)}) < len({**OTHERS, **OWN_WORLD})
    assert setup.restart().again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert the_rest(setup) == {} == worlds_in(setup)


def test_the_files_stay_in_a_folder_that_a_link_leads_to(setup, http, modrinth, tmp_path):
    setup.first_try("late", **(sent := pack(http, modrinth, **OTHERS)))
    shutil.move(setup.server / "config", elsewhere := tmp_path / "elsewhere")
    link_to(setup.server / "config", elsewhere)
    was = everything_in(elsewhere)
    assert was and setup.again(**without(sent))[0] == 200 and setup.wait()["ok"]
    assert everything_in(elsewhere) == was and not (setup.server / "kubejs").exists()


# ------------------------------------------------------------------ the first try couldn't be undone (#667)
@pytest.fixture
def disk(monkeypatch, modrinth):
    """Bad Mod stops the test start. While the disk is ``full``, the files from before it can't be put back."""
    modrinth.project("BADMOD", "badmod", "Bad Mod")
    modrinth.version("BADMOD", "1.0", ["1.21.1"], filename="crash-1.0.jar")
    disk, restore = types.SimpleNamespace(full=True), backup.restore
    monkeypatch.setattr(backup, "restore", lambda *a, **k: disk_full() if disk.full else restore(*a, **k))
    return disk


@pytest.mark.parametrize("autostart", [False, True], ids=["started by hand", "starts with the computer"])
@pytest.mark.parametrize("then", ["yours, not the modpack's", "a new one", "another one"])
def test_the_next_try_has_its_own_world_when_the_first_couldnt_be_undone(setup, http, modrinth, disk, then, autostart):
    """The first try's world came back over the one picked for the second (or instead of a new one), and the page said the
    server was ready. A mod file of one's own that was added at the second try was switched off."""
    if then == "yours, not the modpack's":
        setup.first_try(False, **pack(http, modrinth, **OWN_WORLD), mods=["badmod"])
        sent, expected = {"world": setup.upload()}, WORLD
    else:
        setup.first_try(False, port=25599, world=setup.upload(), mods=["badmod"])
        sent, expected = {"replace_world": True, **({"world": setup.other()} if then == "another one" else {})}, OTHER if then == "another one" else None
    m = setup.hub.get(setup.sid).m
    assert setup.level() is not None and m.journal_path.exists()
    disk.full, setup.hub.get(setup.sid).autostart = False, autostart
    assert setup.again(port=25599, local_mods=[setup.upload("mine-1.0.jar", b"PK mine")], **sent)[0] == 200
    job = setup.wait()
    assert job["ok"], job["message"]
    assert setup.level() == expected and setup.worlds() == (["world"] if expected else [])
    assert [p.name for p in m.mods_dir.iterdir()] == ["mine-1.0.jar"]


@pytest.mark.parametrize("why", ["the disk is still full", "its Minecraft still runs"])
def test_nothing_changes_while_the_first_try_cant_be_undone(setup, http, modrinth, disk, monkeypatch, why):
    """...and it's said. The world picked for the second try is still there for the third."""
    setup.first_try(False, **pack(http, modrinth, **OWN_WORLD), mods=["badmod"])
    was, sent = everything_in(setup.server), {"port": 25599, "world": setup.upload()}

    def still_runs(m):
        raise LeftRunning()
    with monkeypatch.context() as m:
        if why == "its Minecraft still runs":
            disk.full = False
            m.setattr(Manager, "check_left_running", still_runs)
        assert setup.again(**sent)[0] == 200
        job = setup.wait()
    assert not job["ok"] and ("No space left" if disk.full else str(LeftRunning())) in job["message"], job
    assert everything_in(setup.server) == was and setup.hub.get(setup.sid).setup_pending
    disk.full = False
    assert setup.again(**sent)[0] == 200 and setup.wait()["ok"] and setup.level() == WORLD and setup.worlds() == ["world"]


@pytest.mark.parametrize("undone", [True, False])
def test_the_same_world_goes_along_when_the_first_try_was_undone_or_not(setup, disk, undone):
    disk.full = not undone
    setup.first_try(False, port=25599, mods=["badmod"], world=setup.upload(data=zip_bytes({"Castle/level.dat": WORLD, "Castle/region/r.0.0.mca": b"r"})))
    disk.full = False
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"]
    assert worlds_in(setup) == {"world/level.dat": WORLD, "world/region/r.0.0.mca": b"r"}
    assert (setup.hub.get(setup.sid).m.recovered is None) is undone


# ------------------------------------------------------------------ the whole form
CHOSEN = {
    "loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "port": 25590, "difficulty": "hard", "gamemode": "creative",
    "max_players": 5, "memory_gb": 12, "aikar_flags": True, "follow_newest": True, "mods": ["betamod", "datamod"], "optional_mods": ["extramod"],
    "mod_channels": {"betamod": "beta", "playermod": "alpha"}, "datapacks": ["datamod"], "friends": True, "client_mods": ["playermod"],
    "pins": {"modrinth:BBB": {"version": "VER1", "minecraft": "1.21.1"}}, "reach": "home", "owner_name": "Steve_01", "accept_eula": True,
    "properties": {"level-seed": "424242", "hardcore": "true", "pvp": "false", "white-list": "true", "enforce-whitelist": "true", "view-distance": "7"},
    "modpack_version": "PACKV001", "modpack_name": "Test Pack", "modpack_exclude": ["mods/cut-1.0.jar"],
}


def test_every_choice_comes_back(setup):
    """Field by field: what the setup page starts from after a restart is what the first try was sent."""
    staged = {k: setup.upload(f"{k}.jar", b"PK") for k in ("local_mods", "client_local", "manual_files")}
    setup.first_try(**CHOSEN, **{k: [v] for k, v in staged.items()}, world=setup.upload())
    got = setup.restart().current()
    for key in ("loader", "minecraft", "motd", "port", "difficulty", "gamemode", "max_players", "memory_gb", "aikar_flags", "follow_newest",
                "friends", "pins", "accept_eula"):
        assert got[key] == CHOSEN[key], key
    assert got["mods"] == [{"slug": "betamod", "required": True, "channel": "beta", "datapack": False},
                           {"slug": "datamod", "required": True, "channel": None, "datapack": True},
                           {"slug": "extramod", "required": False, "channel": None, "datapack": False}]
    assert got["client_mods"] == [{"slug": "playermod", "channel": "alpha"}]
    assert got["properties"] == CHOSEN["properties"]
    assert (got["local"], got["client_local"], got["manual"]) == (["local_mods.jar"], ["client_local.jar"], ["manual_files.jar"])
    assert got["modpack"] == {"source": "modrinth", "project": "", "name": "Test Pack", "version_id": "PACKV001", "removed": [],
                              "removed_paths": ["mods/cut-1.0.jar"]}
    assert got["world"]["name"] == "Castle"
    assert setup.c.get(f"/api/servers/{setup.sid}/setup")[1]["reach"] == "home"
    # A field added to the form later has to be looked at here too. (Not in the form when a setup is opened again:
    # the control panel's own network switch, and what only says that a warning was seen.)
    looked_at = {*CHOSEN, *staged, "world", "network_access", "whitelist_off_ok", "world_older_ok",
                 "port_chosen", "world_source", "reachable", "unfinished", "settings_before", "kept_worlds", "kept_files", "port_used_by"}   # (these eight aren't the person's)
    assert {f.name for f in dataclasses.fields(setupmod.SetupSpec)} == looked_at


def test_the_usual_choices_come_back_too(setup):
    """A server with the usual server type, version and name, but its own port: the page was given nothing at all."""
    setup.first_try(minecraft="latest", motd="A Minecraft server", port=25590, max_players=5)
    got = setup.restart().current()
    assert (got["port"], got["max_players"], got["difficulty"], got["friends"], got["world"], got["motd"]) == (25590, 5, "normal", False, None, "")


def test_the_owners_name_isnt_lost_with_the_first_try(setup, monkeypatch):
    """It's put on the whitelist after the modpack's download: when that failed, the next try didn't."""
    added = []
    monkeypatch.setattr("craft_conductor.players.Players.act", lambda self, action, name: added.append((action, name)) or "ok")
    setup.first_try(modpack_version="PACKV001", owner_name="Steve_01")
    assert added == []
    assert setup.restart().again(port=25599)[0] == 200 and setup.wait()["ok"]
    assert added == [("whitelist-add", "Steve_01")]


def test_a_value_the_form_cant_have_isnt_given_to_it(tmp_path):
    """A modpack's own server.properties, or a hand-made one: sent back by the form, it would refuse the setup."""
    cfg = setupmod.configure(tmp_path / "s", setupmod.SetupSpec.from_dict({"accept_eula": True}))
    setupmod.mark_pending(cfg.root)
    write_properties(cfg.server.dir / "server.properties", {"server-port": "twenty", "max-players": "0", "difficulty": "2", "gamemode": "x",
                                                            "view-distance": "99", "simulation-distance": "6", "level-name": "../x"})
    got = setupmod.as_chosen(cfg)
    assert not {"port", "max_players", "difficulty", "gamemode"} & set(got)
    assert got["properties"] == {"white-list": "false", "enforce-whitelist": "false", "simulation-distance": "6"}


@pytest.mark.parametrize("text", ["waiting for setup in the web UI\n", "", "[]", "5", '{"world": "x"}', '{"world": null, "modpack": ""}'])
def test_a_setup_pending_from_before_is_still_read(tmp_path, text):
    cfg = setupmod.configure(tmp_path / "s", setupmod.SetupSpec.from_dict({"accept_eula": True, "port": 25590}))
    setupmod.mark_pending(cfg.root)
    setupmod.pending_path(cfg.root).write_text(text)
    assert setupmod.is_pending(cfg.root) and setupmod.kept_world(cfg.root) is None
    got = setupmod.as_chosen(cfg)
    assert got["port"] == 25590 and got["world"] is None
    setupmod.forget_world(cfg.root, cfg.server.dir)
    setupmod.clear_pending(cfg.root)
    assert not setupmod.is_pending(cfg.root)


def test_a_damaged_marker_still_opens_the_page(tmp_path):
    """Valid JSON of another kind than what's written there: the Setup page answered "internal error"."""
    from craft_conductor.web import Api
    odd, world_id = [5, ["x"], {"a": 1}, None, True], "a" * 16
    notes = [{k: v} for k in ("modpack", "modpack_name", "modpack_exclude", "owner_name", "world") for v in odd]
    notes += [{"world": {"world": world_id, k: v}} for k in ("name", "version", "mods", "older_ok", "folder") for v in odd]
    notes += [{"modpack": "PACKV001", "modpack_name": 5, "modpack_exclude": [1, None]}, {"owner_name": "a b; op x"},
              *({"settings": v} for v in odd), {"settings": {"difficulty": "hard"}}, {"settings": {"server-port": 5}},
              *({"settings": {"server-port": "25591"}, "pack_settings": v} for v in (*odd, *([v] for v in odd), [{"server-port": 25590}], [{"server-port": "25590", "a b": "x"}])),
              {"settings": {"server-port": "25591", "rcon.password": "x"}, "pack_settings": [{"server-port": "25590"}]}, {"settings": {"server-port": "25590", "difficulty": "hard\nop=x"}},
              {"world": {"world": world_id, "folder": "../alpha/world"}}, {"world": {"world": "../../alpha"}}, {"world": {"world": 5}}]
    cfg = setupmod.configure(tmp_path / "s", setupmod.SetupSpec.from_dict({"accept_eula": True, "port": 25590}))
    setupmod.mark_pending(cfg.root)
    m = types.SimpleNamespace(config=cfg, server_dir=cfg.server.dir, unmanaged_jars=lambda: [])
    bad = []
    for note in notes:
        setupmod.pending_path(cfg.root).write_text(json.dumps(note))
        try:
            got = Api._current_setup(types.SimpleNamespace(m=m, d=types.SimpleNamespace(setup_pending=True)))
        except Exception as e:
            bad.append((note, repr(e)))
            continue
        pack, chosen_world = got["modpack"], got["world"]
        if got["port"] != 25590 or pack and (pack["version_id"] != "PACKV001" or pack["name"] != "" or "removed_paths" in pack) \
                or chosen_world and (chosen_world["world"] != world_id or not isinstance(chosen_world["mods"], list) or not isinstance(chosen_world["name"], str)):
            bad.append((note, got))
        if setupmod.noted(cfg.root).get("owner_name"):
            bad.append((note, "a name"))
    assert not bad
    setupmod.pending_path(cfg.root).write_text(json.dumps({"world": {"world": world_id, "folder": "../../alpha/server/world"}}))
    (tmp_path / "alpha" / "server" / "world").mkdir(parents=True)
    (tmp_path / "alpha" / "server" / "world" / "level.dat").write_bytes(WORLD)
    assert setupmod.brought_in(cfg.root, cfg.server.dir) is None   # (never a folder outside the server's)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize("tried, kept, friends", [
    (True, ["curseforge:22", "curseforge:44"], ["curseforge:22", "curseforge:44"]),
    (True, ["curseforge:44"], ["curseforge:44"]),   # (one taken out)
    (True, [], []),                                 # (all of them, or the only one)
    (True, None, []),                               # (no download for friends)
    (False, [], ["curseforge:22", "curseforge:44"]),
])
def test_a_modpacks_mods_for_players_taken_out_stay_out(tried, kept, friends):
    """The page's own code, given a CurseForge modpack's list: a pack picked now brings all of its mods for players, one of
    a failed setup only those that were sent then."""
    code = (Path(setupmod.__file__).parent / "webui" / "app-setup.js").read_text(encoding="utf-8")
    start = code.index("async function loadSetupModpack(")
    code = code[start:code.index("\n}\n", start) + 3]
    mods = [{"path": f"mods/{n}.jar", "name": n, "source": "curseforge", "project_id": n, "for_friends": n != "11"} for n in ("11", "22", "44")]
    program = f"""{code}
const toast = () => {{}}, t = (s) => s, isOwner = () => true;
const pack = {{ version_id: 'curseforge:9001', name: 'Big Pack', removed: [], again: {json.dumps(tried)} }};
const setupState = {{ modpack: pack, friends: {json.dumps(kept is not None and tried)}, clientMods: new Map({json.dumps(kept or [])}.map((k) => [k, k])), clientMeta: new Map() }};
loadSetupModpack(pack, {{ mods: {json.dumps(mods)} }}).then(() => console.log(JSON.stringify([setupState.friends, [...setupState.clientMods.keys()], pack.friendKeys])));"""
    r = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert json.loads(r.stdout) == [bool(friends) or (kept is not None and tried), friends, friends]


def test_nothing_sent_yet_is_nothing_chosen(tmp_path):
    (tmp_path / configmod.CONFIG_NAME).write_text(configmod.render_template("fabric", "latest"))
    setupmod.mark_pending(tmp_path)
    assert setupmod.as_chosen(configmod.load(tmp_path)) == {}


# ------------------------------------------------------------------ the port
def test_a_port_another_server_has_is_refused_as_for_a_new_server(setup):
    setup.first_try(port=25590)
    hub = setup.hub
    alpha = next(p for p, sid in hub.ports().items() if sid == "alpha")
    own = next(iter(hub.reserved_ports()))
    for port in (alpha, own):
        new = setup.c.post("/api/hub/create", {"loader": "fabric", "motd": "Third", "port": port, "accept_eula": True})
        again = setup.again(port=port)
        assert new[0] == again[0] == 400 and again[1]["error"] == new[1]["error"], port
    assert hub.get(setup.sid).last_job is None and read_properties(setup.server / "server.properties")["server-port"] == "25590"
    assert setup.again(port=25590)[0] == 200 and setup.wait()["ok"]   # (its own is fine)


def test_a_port_nobody_picked_moves_to_a_free_one(setup):
    setup.first_try(port=25590)
    alpha = next(p for p, sid in setup.hub.ports().items() if sid == "alpha")
    assert alpha == 25565   # (what a setup sent without a port gets)
    assert setup.again()[0] == 200 and setup.wait()["ok"]
    assert int(read_properties(setup.server / "server.properties")["server-port"]) not in (25565, *setup.hub.reserved_ports())
