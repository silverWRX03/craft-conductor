"""`craft-conductor web-password` signs out whom the page's own reset and password change do, with the control panel
running (before the next answer, and the next notification) or at its next start, and each time once."""
import getpass
import json
import os
import stat
from pathlib import Path

import pytest

from craft_conductor import cli, private, web, webauth

from test_hub import login
from test_passkeys import RP, Phone
from test_push_sign_out import MODERATOR, opened, panel, turn_on  # noqa: F401 (panel: a fixture)
from test_remote import PERSON_PASSWORD, STRONG, as_other_device, invite, pair_phone
from test_web import Client, running_default  # noqa: F401 (a fixture)

NEW = STRONG + "-new"


@pytest.fixture
def command(panel, tmp_path, monkeypatch):  # noqa: F811
    """Runs `craft-conductor web-password ...` for this panel."""
    hub = panel[0]
    monkeypatch.setenv("CRAFT_CONDUCTOR_HOME", str(hub.home))

    def run(*args, typed=NEW):
        monkeypatch.setattr(getpass, "getpass", lambda *a: typed)
        assert cli.main(["-C", str(tmp_path / "elsewhere"), "web-password", *args]) == 0
    return run


class Everyone:
    """The owner in two browsers, Sam in a browser and on a paired phone, all with notifications on; passkeys of both,
    a link and a pairing code that weren't used."""

    def __init__(self, hub, owner):
        self.hub, self.owner = hub, owner
        assert owner.post("/api/hub/network", {"enabled": True})[0] == 200
        self.sam, self.sam_id = invite(hub, owner, "Sam", MODERATOR)
        self.phone = pair_phone(hub, owner, self.sam_id, "Sam's phone")
        self.away = as_other_device(Client(owner.base))
        assert self.away.post("/api/login", {"password": STRONG})[0] == 200
        for client, name in ((owner, "Owner"), (self.away, "Away"), (self.sam, "Sam"), (self.phone, "Phone")):
            turn_on(client, name)
        for who in ("owner", f"user:{self.sam_id}"):
            hub.ui.passkeys.add(RP, {f"https://{RP}"}, *Phone().create(hub.ui.passkeys.creation_options(RP, owner=who)),
                                name="Key", owner=who)
        self.link = owner.post("/api/hub/users/invite", {"name": "Alex", "grants": MODERATOR, "host": "mc.example.com"})[1]["url"].split("#invite=")[1]
        self.code = owner.post("/api/hub/devices/pair", {"host": "mc.example.com", "user": self.sam_id})[1]["code"]

    def signed_in(self):
        return [name for name, c in (("owner", self.owner), ("away", self.away), ("sam", self.sam), ("phone", self.phone))
                if c.get("/api/hub")[0] == 200]

    def passkeys(self):
        return [p["owner"].split(":")[0] for p in self.hub.ui.passkeys.list(owner=None)]

    def unused(self):
        """How the link and the pairing code are answered."""
        c = as_other_device(Client(self.owner.base))
        return (c.post("/api/invite/accept", {"token": self.link, "username": "alex", "password": PERSON_PASSWORD})[0],
                c.post("/api/pair", {"code": self.code, "name": "Another"})[0])

    def close(self):
        self.hub.ui.stop()

    def open(self):
        """Craft Conductor opened again (its sign-ins in browsers are only kept while it's open)."""
        host = self.hub.ui.host
        self.hub.ui = web.WebUI(self.hub, host="127.0.0.1", port=0)
        self.hub.ui.start()
        self.hub.ui.host = host
        for c in (self.owner, self.away, self.sam, self.phone):
            c.base = Client(self.hub.ui.url.rstrip("/")).base


def test_reset_while_its_running(panel, command, capsys):  # noqa: F811
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    assert all_.signed_in() == ["owner", "away", "sam", "phone"] and all_.passkeys() == ["owner", "user"]
    command("--reset")
    assert all_.signed_in() == []
    assert "everyone is signed out" in capsys.readouterr().out
    assert all_.passkeys() == ["user"] and hears() == []
    # Whoever signs in now stays signed in, and so does a phone paired now, also over a restart.
    login(owner)
    assert owner.post("/api/auth/change", {"mode": "password", "secret": NEW})[0] == 200
    assert all_.unused() == (400, 400)
    assert all_.sam.post("/api/login", {"username": "sam", "password": PERSON_PASSWORD})[0] == 200
    all_.phone = pair_phone(hub, owner, all_.sam_id, "Sam's phone")
    assert opened(all_.phone, "Phone")["name"] == "Phone"
    assert all_.signed_in() == ["owner", "sam", "phone"]
    all_.close(), all_.open()
    assert all_.signed_in() == ["phone"] and hears() == ["Phone"]
    assert owner.post("/api/login", {"password": NEW})[0] == 200


def test_reset_while_its_closed(panel, command):  # noqa: F811
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    all_.close()
    command("--reset")
    all_.open()
    assert hub.push.subscriptions() == [] and all_.passkeys() == ["user"]   # (at the start, before anyone asks)
    assert all_.signed_in() == []
    login(owner)
    assert owner.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    assert all_.unused() == (400, 400)
    all_.phone = pair_phone(hub, owner, all_.sam_id, "Sam's phone")
    all_.close(), all_.open()
    assert all_.signed_in() == ["phone"]


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("how, typed", [("--set", NEW), ("--pin", "2468")])
def test_a_new_password_or_pin(panel, command, capsys, how, typed, closed):  # noqa: F811
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    if closed:
        all_.close()
    command(how, typed=typed)
    said = capsys.readouterr().out
    if closed:
        all_.open()
        assert all_.sam.post("/api/login", {"username": "sam", "password": PERSON_PASSWORD})[0] == 200
    assert all_.signed_in() == ["sam", "phone"] and all_.passkeys() == ["user"]
    assert hears() == ["Phone", "Sam"]
    assert owner.post("/api/login", {"password": typed})[0] == 200
    opened(owner, "Owner")
    assert "owner" in all_.signed_in() and hears() == ["Owner", "Phone", "Sam"]
    assert closed or all_.unused() == (200, 200 if how == "--set" else 403)   # (no phones with a PIN)
    assert "signed out everywhere" in said


def test_a_notification_before_anyone_asks_for_a_page(panel, command):  # noqa: F811
    hub, owner, hears = panel
    Everyone(hub, owner)
    assert hears() == ["Away", "Owner", "Phone", "Sam"]
    command("--set")
    assert hears() == ["Phone", "Sam"]
    command("--reset")
    assert hears() == []


def test_a_reset_isnt_lost_to_a_later_password(panel, command):  # noqa: F811
    hub, owner, _ = panel
    all_ = Everyone(hub, owner)
    all_.close()
    command("--reset"), command("--set")
    all_.open()
    assert all_.signed_in() == [] and all_.passkeys() == ["user"]
    command("--reset")
    hub.ui.store.set("password", STRONG)   # (chosen on the page at the same moment)
    login_again = as_other_device(Client(owner.base))
    assert login_again.post("/api/login", {"password": STRONG})[0] == 200
    assert login_again.get("/api/hub")[0] == 200


def test_the_same_command_twice_signs_out_twice(panel, command):  # noqa: F811
    hub, owner, _ = panel
    for _ in range(2):
        command("--reset")
        assert owner.get("/api/hub")[0] == 401
        login(owner)
        assert owner.get("/api/hub")[0] == 200


def test_nothing_is_answered_until_its_done(panel, command, monkeypatch):  # noqa: F811
    """A file that can't be written just now: nobody gets in meanwhile, and the next request does it."""
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    command("--reset")
    real = hub.ui.users.cancel_all_links

    def busy():
        raise PermissionError(13, "in use")
    monkeypatch.setattr(hub.ui.users, "cancel_all_links", busy)
    assert all_.signed_in() == []
    with pytest.raises(OSError):
        hears()
    monkeypatch.setattr(hub.ui.users, "cancel_all_links", real)
    assert all_.signed_in() == [] and all_.unused()[0] == 400 and hears() == []
    login(owner)
    assert all_.signed_in() == ["owner"]


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("trouble", ["read-only", "a folder"])
def test_what_was_done_cant_be_noted(panel, command, trouble, closed):  # noqa: F811
    """It's done all the same, and Craft Conductor opens."""
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    note = hub.state_dir / webauth.SIGNED_OUT_FILE
    if trouble == "a folder":
        note.mkdir()
    else:
        note.write_text("{}")
        os.chmod(note, stat.S_IREAD)
    try:
        if closed:
            all_.close()
        command("--reset")
        if closed:
            all_.open()
        assert all_.signed_in() == [] and hears() == [] and all_.passkeys() == ["user"]
        login(owner)
        assert all_.signed_in() == ["owner"] and all_.signed_in() == ["owner"]
        all_.close(), all_.open()
        login(owner)
        assert all_.signed_in() == ["owner"]
    finally:
        os.chmod(note, stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.parametrize("name, closed", [("devices.json", True), ("devices.json", False), ("passkeys.json", True),
                                          ("users.json", False), ("push.json", True)])
def test_a_file_that_cant_be_opened(panel, command, monkeypatch, name, closed):  # noqa: F811
    """Craft Conductor opens, the sign-in page works, and whoever signs in is told what to do, in words."""
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    real = Path.read_text

    def busy(self, *args, **kwargs):
        if self.name == name:
            raise PermissionError(13, "in use", str(self))
        return real(self, *args, **kwargs)
    if closed:
        all_.close()
    command("--reset")
    with monkeypatch.context() as m:
        m.setattr(private, "_BUSY_WAITS", ())
        m.setattr(Path, "read_text", busy)
        for cached in (hub.ui.devices, hub.ui.users):
            cached._cache = None
        if closed:
            all_.open()
        assert all_.signed_in() == []
        new = Client(owner.base)
        assert new.get("/api/auth")[0] == 200
        said = [new.get("/api/hub")]
        assert said[0][0] == 401
        for path, body in (("/api/login", {"password": "PASSWORD"}), ("/api/pair", {"code": all_.code}),
                           ("/api/invite", {"token": all_.link}), ("/api/passkey/options", {})):
            said.append(new.post(path, body))
            assert said[-1][0] == 503, path
        assert {x[1]["error"] for x in said} == {said[0][1]["error"]}
        assert said[0][1]["error"].startswith("Signing out isn't finished yet") and name not in said[0][1]["error"]
        with pytest.raises(OSError):
            hears()
    login(new)   # (by itself, once the file is free)
    assert new.get("/api/hub")[0] == 200
    assert all_.signed_in() == [] and all_.passkeys() == ["user"] and hears() == []


def test_a_sign_in_file_from_before_signs_nobody_out(panel, tmp_path):  # noqa: F811
    hub, owner, hears = panel
    all_ = Everyone(hub, owner)
    assert "sign_out" not in json.loads((hub.state_dir / webauth.FILE).read_text())
    all_.close(), all_.open()
    assert all_.signed_in() == ["phone"] and hears() == ["Away", "Owner", "Phone", "Sam"]
    assert not (hub.state_dir / webauth.SIGNED_OUT_FILE).exists()


@pytest.mark.parametrize("odd", ["null", "[]", '{"everyone": 5, "other": "x"}', '{"owner": ["x"]}'])
def test_damaged_marks_are_none(tmp_path, odd):
    path = tmp_path / webauth.SIGNED_OUT_FILE
    path.write_text(odd)
    assert webauth._sign_outs(path) == {}
    path.write_text('{"sign_out": %s}' % odd)
    assert webauth._sign_outs(path, "sign_out") == {}


def test_a_server_folder_of_its_own(running_default, capsys):  # noqa: F811
    """`craft-conductor run`: the command there is for that folder's control panel."""
    _, c, cfg = running_default
    login(c)
    assert c.get("/api/status")[0] == 200
    assert cli.main(["-C", str(cfg.root), "web-password", "--reset"]) == 0
    assert c.get("/api/status")[0] == 401
    login(c)
    assert c.get("/api/status")[0] == 200
