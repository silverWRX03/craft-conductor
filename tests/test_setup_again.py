"""A server's setup failed and is opened again (#613): everything chosen the first time comes back in the form, and
what isn't changed stays as it was. Nothing goes over the internet: Modrinth is the tests' stand-in."""
import dataclasses
import tarfile
import threading
import types
import zipfile

import pytest

from craft_conductor import backup, config as configmod, setup as setupmod, transfer, world

from craft_conductor.daemon import Daemon
from craft_conductor.hub import Hub
from craft_conductor.http import HttpError
from craft_conductor.properties import read_properties, write_properties

from test_hub import login
from test_manager import manager
from test_web import Client, wait_for
from test_world import level_dat, zip_bytes

SLOW = 60
WORLD = level_dat(name="Our Castle", version="1.21.1")


class Setup:
    """The control panel, and a server whose setup fails while the mod site is ``down``."""

    def __init__(self, hub, c, http, monkeypatch):
        self.hub, self.c, self.http, self.sid = hub, c, http, None
        self.is_down = False
        get_json = http.get_json

        def answer(url, *a, **kw):
            if self.is_down and "modrinth" in url:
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

    def wait(self):
        wait_for(lambda: self.hub.get(self.sid).job is None and self.hub.get(self.sid).last_job, SLOW)
        return self.hub.get(self.sid).last_job

    def first_try(self, **body):
        """Create a new server, while the mod site is down: its setup fails."""
        self.is_down = True
        status, r, _ = self.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True, **body})
        assert status == 200, r
        self.sid = r["id"]
        assert not self.wait()["ok"] and self.hub.get(self.sid).setup_pending
        self.is_down = False
        return self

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

    def level(self):
        path = self.server / "world" / "level.dat"
        return path.read_bytes() if path.exists() else None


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
    other = level_dat(name="Other", version="1.21.1")
    second = setup.upload("Other.zip", zip_bytes({"level.dat": other}))
    setup.is_down = True
    assert setup.again(port=25599, modpack_version="PACKV001", world=second, replace_world=True)[0] == 200 and not setup.wait()["ok"]
    folder = setupmod.kept_world(setup.hub.get(setup.sid).m.config.root).parent.parent
    assert [p.name for p in folder.rglob("*.zip")] == ["Other.zip"] and setup.current()["world"]["name"] == "Other"
    setup.is_down = False
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"]
    assert setup.level() == other


def test_a_singleplayer_world_is_only_read(setup, tmp_path, monkeypatch):
    save = tmp_path / "saves" / "My Castle"
    save.mkdir(parents=True)
    (save / "level.dat").write_bytes(WORLD)
    monkeypatch.setattr("craft_conductor.world.find_save", lambda sid, sources=None: save)
    setup.first_try(modpack_version="PACKV001", world="save:" + "a" * 16)
    assert setup.current()["world"]["name"] == "Our Castle"
    assert setup.again(port=25599)[0] == 200 and setup.wait()["ok"]
    assert setup.level() == WORLD and [p.name for p in save.iterdir()] == ["level.dat"]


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
                 "port_chosen", "world_source", "reachable"}   # (these three aren't the person's)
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
    setupmod.forget_world(cfg.root)
    setupmod.clear_pending(cfg.root)
    assert not setupmod.is_pending(cfg.root)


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
