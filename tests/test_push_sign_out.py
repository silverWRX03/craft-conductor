"""Signing out also turns off notifications: a paired phone, all of them, the owner's other devices after a new
password, and everyone after a reset. The push service is a stand-in: nothing is sent out."""

import json
import time

import pytest

from craft_conductor import access, push, webauth

from test_hub import login
from test_push import phone as browser_keys
from test_remote import STRONG, as_other_device, invite, pair_phone
from test_web import Client

ADDRESS = "https://fcm.googleapis.com/fcm/send/"
MODERATOR = {"alpha": sorted(access.PRESETS["moderator"])}


@pytest.fixture
def panel(hub_env, monkeypatch):
    hub, owner = hub_env
    login(owner)
    assert owner.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    sent = []
    monkeypatch.setattr(hub.push, "_post", lambda key, sub, payload, tag: sent.append(sub["name"]) or 201)

    def hears():
        """Who a server's message reaches."""
        sent.clear()
        hub.push.send_now({"title": "Alpha", "body": "Steve asks to join", "kind": "join", "sid": "alpha"})
        return sorted(sent)
    return hub, owner, hears


def turn_on(client, name, **more):
    _, key, auth = browser_keys()
    status, body, _ = client.post("/api/hub/phone/subscribe", {"endpoint": ADDRESS + name, "keys": {"p256dh": key, "auth": auth},
                                                               "name": name, **more})
    assert status == 200, body
    return body["device"]


def opened(client, name):
    """What the page does when it's opened (pushSync): asks whether this device is on, and if not hands it in."""
    status, body, _ = client.post("/api/hub/phone/prefs", {"endpoint": ADDRESS + name})
    return "yours" if status == 200 and body["yours"] else turn_on(client, name, auto=True)


def older(hub, *names):
    """As these were kept before they remembered their phone."""
    data = json.loads(hub.push.path.read_text(encoding="utf-8"))
    for s in data["subscriptions"]:
        if s["name"] in names:
            s.pop("device", None)
    hub.push.path.write_text(json.dumps(data), encoding="utf-8")


def sign_out(owner, name):
    found = next(d["id"] for d in owner.get("/api/hub/remote")[1]["devices"] if d["name"] == name)
    assert owner.post("/api/hub/devices/remove", {"id": found})[0] == 200


def two_phones(hub, owner):
    sam, pid = invite(hub, owner, "Sam", MODERATOR)
    a, b = pair_phone(hub, owner, pid, "A"), pair_phone(hub, owner, pid, "B")
    turn_on(a, "A"), turn_on(b, "B")
    return sam, pid, a, b


def test_signing_out_one_phone_leaves_the_others(panel):
    hub, owner, hears = panel
    _, _, a, b = two_phones(hub, owner)
    alex, _ = invite(hub, owner, "Alex", MODERATOR)
    turn_on(alex, "Alex"), turn_on(owner, "Owner")
    assert hears() == ["A", "Alex", "B", "Owner"]
    sign_out(owner, "A")
    assert hears() == ["Alex", "B", "Owner"]
    assert a.get("/api/hub")[0] == 401 and opened(b, "B") == "yours"
    assert sorted(d["name"] for d in owner.get("/api/hub/phone")[1]["devices"]) == ["Alex", "B", "Owner"]


def test_older_entries_of_that_person_go_and_come_back_when_opened(panel):
    hub, owner, hears = panel
    _, _, a, b = two_phones(hub, owner)
    alex, _ = invite(hub, owner, "Alex", MODERATOR)
    turn_on(alex, "Alex"), turn_on(owner, "Owner")
    assert b.post("/api/hub/phone/prefs", {"endpoint": ADDRESS + "B", "kinds": ["join", "crash"]})[0] == 200
    older(hub, "A", "B", "Alex", "Owner")
    sign_out(owner, "A")
    assert hears() == ["Alex", "Owner"]
    assert opened(b, "B")["kinds"] == ["crash", "join"]   # (by itself, with what was chosen there)
    assert hears() == ["Alex", "B", "Owner"]


def test_an_older_entry_learns_its_phone_when_opened(panel):
    hub, owner, hears = panel
    _, _, a, b = two_phones(hub, owner)
    older(hub, "A", "B")
    assert opened(b, "B") == "yours"
    sign_out(owner, "A")
    assert hears() == ["B"]
    sign_out(owner, "B")
    assert hears() == []


def test_a_phone_paired_again(panel):
    """Its notifications belong to the new pairing, once it's opened; signed out and paired again, they come back."""
    hub, owner, hears = panel
    _, pid, a, _ = two_phones(hub, owner)
    again = pair_phone(hub, owner, pid, "A again")
    assert opened(again, "A") == "yours"
    sign_out(owner, "A")
    assert hears() == ["A", "B"]
    sign_out(owner, "A again")
    assert hears() == ["B"]
    assert opened(pair_phone(hub, owner, pid, "A third"), "A")["name"] == "A"
    assert hears() == ["A", "B"]


def test_the_owner_asking_about_a_persons_device_doesnt_change_whose_phone_it_is(panel):
    hub, owner, hears = panel
    two_phones(hub, owner)
    assert owner.post("/api/hub/phone/prefs", {"endpoint": ADDRESS + "A"})[1]["yours"] is False
    sign_out(owner, "B")
    assert hears() == ["A"]


def test_a_persons_computer_keeps_its_own(panel):
    """Signed in there with their password: signing out a phone doesn't concern it, nor one from before once it's opened."""
    hub, owner, hears = panel
    sam, _, a, _ = two_phones(hub, owner)
    turn_on(sam, "Computer")
    sign_out(owner, "A")
    assert hears() == ["B", "Computer"]
    older(hub, "Computer")
    assert opened(sam, "Computer") == "yours"
    sign_out(owner, "B")
    assert hears() == ["Computer"]


def test_a_phone_that_is_signed_in_with_a_password_too(panel):
    """Paired after signing in there: it's that phone all the same."""
    hub, owner, hears = panel
    sam, _, a, b = two_phones(hub, owner)
    both = as_other_device(Client(owner.base))
    both.cookie = f"{sam.cookie}; {a.cookie}"
    assert opened(both, "A") == "yours"
    turn_on(both, "A's other browser")
    sign_out(owner, "A")
    assert hears() == ["B"]


def test_the_phones_file_cant_be_read_for_a_moment(panel, monkeypatch):
    """What isn't on a phone hears it all the same, and nothing is dropped."""
    hub, owner, hears = panel
    sam, _, _, _ = two_phones(hub, owner)
    turn_on(sam, "Computer"), turn_on(owner, "Owner")

    def busy():
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(hub.ui.devices, "_read", busy)
        assert hears() == ["Computer", "Owner"]
    assert hears() == ["A", "B", "Computer", "Owner"]


def test_signing_out_all_phones(panel):
    hub, owner, hears = panel
    two_phones(hub, owner)
    alex, _ = invite(hub, owner, "Alex", MODERATOR)   # (no phone: signed in with a password)
    turn_on(alex, "Alex"), turn_on(owner, "Owner")
    older(hub, "B")
    assert owner.post("/api/hub/devices/remove", {"id": "all"})[0] == 200
    assert hears() == ["Alex", "Owner"]


def test_a_phone_signing_out_itself(panel):
    hub, owner, hears = panel
    _, _, a, _ = two_phones(hub, owner)
    assert a.post("/api/logout")[0] == 200
    assert hears() == ["B"]


def test_a_phone_whose_pairing_ran_out(panel):
    hub, owner, hears = panel
    two_phones(hub, owner)
    devices = hub.ui.devices._read()
    next(d for d in devices if d["name"] == "A")["expires"] = time.time() - 1
    hub.ui.devices._write(devices)
    assert hears() == ["B"]
    assert [d["name"] for d in hub.push.subscriptions()] == ["B"]


def test_the_owners_new_password(panel):
    hub, owner, hears = panel
    two_phones(hub, owner)
    mobile = as_other_device(Client(owner.base))
    assert mobile.post("/api/login", {"password": STRONG})[0] == 200
    turn_on(mobile, "Owner's phone"), turn_on(owner, "This computer")
    assert owner.post("/api/auth/change", {"mode": "password", "secret": STRONG + "2"})[0] == 200
    assert mobile.get("/api/hub")[0] == 401
    assert hears() == ["A", "B"]
    opened(owner, "This computer")   # (still signed in: the page does this right after the change)
    assert hears() == ["A", "B", "This computer"]
    assert mobile.post("/api/login", {"password": STRONG + "2"})[0] == 200
    opened(mobile, "Owner's phone")
    assert hears() == ["A", "B", "Owner's phone", "This computer"]


def test_a_reset_password(panel):
    hub, owner, hears = panel
    _, _, a, _ = two_phones(hub, owner)
    turn_on(owner, "Owner")
    older(hub, "B")
    hub.ui.reset_to_default()
    assert a.get("/api/hub")[0] == 401 and hears() == []
    login(owner)
    opened(owner, "Owner")
    assert hears() == ["Owner"]


def test_a_damaged_entry_doesnt_stop_signing_out(tmp_path):
    p = push.Push(tmp_path)
    _, key, auth = browser_keys()
    p.subscribe(ADDRESS + "1", key, auth, "Phone", who="user:sam", device="aa")
    data = json.loads(p.path.read_text(encoding="utf-8"))
    data["subscriptions"].append({**data["subscriptions"][0], "id": "x", "device": ["odd"], "who": {}})
    p.path.write_text(json.dumps(data), encoding="utf-8")
    assert p.phones_signed_out([{"id": "aa", "user_id": "sam"}]) == 1


def test_a_phone_is_signed_in_until_it_is_removed_or_runs_out(tmp_path):
    devices = webauth.Devices(tmp_path)
    _, d = devices.pair(devices.new_code(1000.0, "u1"), "Phone", "10.0.0.5", 1000.0)
    assert devices.signed_in(1001.0) == [d["id"]]
    assert devices.signed_in(1001.0 + webauth.DEVICE_DAYS * 86400) == []
    devices.remove(d["id"])
    assert devices.signed_in(1001.0) == []
