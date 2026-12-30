"""Phone notifications: subscriptions, what's sent, and what the phone gets."""

import hashlib
import hmac
import json
import os
import struct
import urllib.error

import pytest

from craft_conductor import push, webpush, web

FCM = "https://fcm.googleapis.com/fcm/send/abc123"


def phone():
    """A browser's subscription keys (and its private key, to read what it's sent)."""
    private = webpush.new_private()
    return private, webpush.b64u(webpush.public_bytes(webpush.public_of(private))), webpush.b64u(b"0123456789abcdef")


def read(private, auth_b64, body):
    """Decrypt a push message the way the phone does (AES-GCM decryption is the same keystream)."""
    ua_public = webpush.public_bytes(webpush.public_of(private))
    salt, idlen = body[:16], body[20]
    as_public, ciphertext = body[21:21 + idlen], body[21 + idlen:]
    shared = webpush.ecdh(private, webpush.point_from(as_public))
    mac = lambda k, d: hmac.new(k, d, hashlib.sha256).digest()  # noqa: E731
    prk = mac(salt, mac(mac(webpush.unb64u(auth_b64), shared), b"WebPush: info\0" + ua_public + as_public + b"\x01"))
    cek, nonce = mac(prk, b"Content-Encoding: aes128gcm\0\x01")[:16], mac(prk, b"Content-Encoding: nonce\0\x01")[:12]
    data = ciphertext[:-16]
    plain = webpush.aes_gcm_encrypt(cek, nonce, data)[:len(data)]  # (CTR: encrypting again decrypts)
    assert webpush.aes_gcm_encrypt(cek, nonce, plain)[-16:] == ciphertext[-16:]  # the tag checks out
    return json.loads(plain.rstrip(b"\x02"))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(push, "NEW_WAITS", (0, 0, 0))  # (a new address that's refused is tried again, #867)


def test_only_push_services_are_accepted(tmp_path):
    p = push.Push(tmp_path)
    _, key, auth = phone()
    for bad in ("http://fcm.googleapis.com/x", "https://evil.example/x", "https://fcm.googleapis.com:8443/x",
                "https://169.254.169.254/latest", "file:///etc/passwd", "https://fcm.googleapis.com.evil.com/x"):
        with pytest.raises(push.PushError):
            p.subscribe(bad, key, auth, "x")
    with pytest.raises(push.PushError):
        p.subscribe(FCM, webpush.b64u(b"\x04" + bytes(64)), auth, "x")  # not a real key
    for good in (FCM, "https://web.push.apple.com/QGuQyavXutnMH", "https://updates.push.services.mozilla.com/wpush/v2/x",
                 "https://wns2-par02p.notify.windows.com/w/?token=x"):
        assert p.subscribe(good, key, auth, "Kyle's <iPhone>")["name"] == "Kyle's iPhone"
    assert len(p.subscriptions()) == 4
    if os.name != "nt":  # (Windows has no Unix permissions)
        assert oct((tmp_path / "push.json").stat().st_mode)[-3:] == "600"  # (the private key)


def test_sending_and_forgetting_gone_devices(tmp_path, monkeypatch):
    p = push.Push(tmp_path)
    private, key, auth = phone()
    p.subscribe(FCM, key, auth, "Phone")
    p.subscribe("https://web.push.apple.com/gone", key, auth, "Old iPad")
    sent = []

    class Resp:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        sent.append(req)
        if "gone" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 410, "Gone", {}, None)
        return Resp()
    monkeypatch.setattr(push._OPENER, "open", urlopen)
    results = p.send_now({"title": "Weekend Survival", "body": "The server crashed", "url": "/#s/alpha/dashboard", "tag": "alpha"})
    assert [r["ok"] for r in results] == [True, False]
    assert [s["name"] for s in p.subscriptions()] == ["Phone"]  # the gone one is forgotten
    req = sent[0]
    headers = {k.lower(): v for k, v in req.header_items()}
    assert headers["content-encoding"] == "aes128gcm" and headers["ttl"] == str(push.TTL) and headers["topic"] == "alpha"
    token = headers["authorization"].split("t=")[1].split(",")[0]
    claims = json.loads(webpush.unb64u(token.split(".")[1]))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == push.SUBJECT
    assert headers["authorization"].endswith("k=" + p.public_key())
    assert read(private, auth, req.data) == {"title": "Weekend Survival", "body": "The server crashed",
                                             "url": "/#s/alpha/dashboard", "tag": "alpha", "who": "owner"}
    assert struct.unpack(">I", req.data[16:20])[0] == 4096


def test_phones_manage_their_own_notifications():
    from craft_conductor import access
    for path in ("/api/hub/phone/subscribe", "/api/hub/phone/unsubscribe", "/api/hub/phone/test", "/api/hub/phone/prefs"):
        assert access.allows(access.PRESETS["viewer"], "POST", path)
    for path in ("/api/hub/phone/remove", "/api/hub/phone/tailscale"):
        assert not access.allows(access.CAPS, "POST", path)


def test_a_servers_messages_reach_phones(hub_env, monkeypatch):
    from test_hub import login
    hub, c = hub_env
    login(c)
    info = c.get("/api/hub/phone")[1]
    assert info["devices"] == [] and len(webpush.unb64u(info["public_key"])) == 65 and info["tailscale"] is None
    _, key, auth = phone()
    assert c.post("/api/hub/phone/subscribe", {"endpoint": "https://evil.example/x", "keys": {"p256dh": key, "auth": auth}})[0] == 400
    status, r, _ = c.post("/api/hub/phone/subscribe", {"endpoint": FCM, "keys": {"p256dh": key, "auth": auth}, "name": "Phone"})
    assert status == 200, r
    queued = []
    monkeypatch.setattr(hub.push, "notify", lambda title, body, url="/", tag="", sid=None: queued.append((title, body, url, tag, sid)))
    hub.get("alpha").m.notifier.send("Server is up (Minecraft 1.21.1)")
    assert queued == [("Alpha", "Server is up (Minecraft 1.21.1)", "/#s/alpha/dashboard", "alpha", "alpha")]
    assert c.post("/api/hub/phone/test", {"endpoint": "https://fcm.googleapis.com/fcm/send/other"})[0] == 404
    prefs = c.post("/api/hub/phone/prefs", {"endpoint": FCM})[1]
    assert "status" not in prefs["kinds"] and "crash" in prefs["kinds"] and "computer" in prefs["all"]
    assert c.post("/api/hub/phone/prefs", {"endpoint": FCM, "kinds": ["crash", "nonsense"]})[1]["kinds"] == ["crash"]
    assert c.post("/api/hub/phone/prefs", {"endpoint": FCM, "kinds": "crash"})[0] == 400
    assert c.post("/api/hub/phone/prefs", {"endpoint": "https://fcm.googleapis.com/fcm/send/other"})[0] == 404
    assert c.post("/api/hub/phone/subscribe", {"endpoint": FCM, "keys": {"p256dh": key, "auth": auth}, "name": "Phone"})[0] == 200
    assert c.post("/api/hub/phone/prefs", {"endpoint": FCM})[1]["kinds"] == ["crash"]  # (kept when it signs up again)
    assert c.post("/api/hub/phone/unsubscribe", {"endpoint": FCM})[1]["removed"] == 1
    assert c.post("/api/hub/phone/tailscale", {"on": True})[0] == 400  # (no strong password yet)


def test_messages_are_sorted_into_kinds():
    assert push.kind_of("The server crashed") == "crash"
    assert push.kind_of("Steve asks to join") == "join"
    assert push.kind_of("Minecraft 1.21.2 is out") == "updates"
    assert push.kind_of("Server is up (Minecraft 1.21.1)") == "status"
    assert push.kind_of("Hello") == "other"


def test_a_device_only_gets_the_kinds_it_chose(tmp_path, monkeypatch):
    p = push.Push(tmp_path)
    _, key, auth = phone()
    p.subscribe(FCM, key, auth, "Phone")
    posted = []
    monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag: posted.append(json.loads(payload)) or 201)
    p.send_now({"title": "A", "body": "Server is up", "url": "/", "tag": "", "kind": "status"})
    assert posted == []  # (off by default)
    p.set_kinds(FCM, ["status"])
    p.send_now({"title": "A", "body": "Server is up", "url": "/", "tag": "", "kind": "status"})
    assert posted == [{"title": "A", "body": "Server is up", "url": "/", "tag": "", "who": "owner"}]
    p.send_now({"title": "A", "body": "crashed", "url": "/", "tag": "", "kind": "crash"})
    assert len(posted) == 1


def test_a_push_says_whose_device_and_which_server_for_the_bell(tmp_path, monkeypatch):
    """The page's bell keeps a phone notification only for the person whose device it is."""
    p = push.Push(tmp_path)
    p.audience = lambda who, sid: who == "user:u1" and sid == "alpha"
    for who in ("owner", "user:u1", "user:u2"):
        _, key, auth = phone()
        p.subscribe(f"{FCM}-{who.replace(':', '-')}", key, auth, who, who=who)
    posted = []
    monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag: posted.append((sub["who"], json.loads(payload))) or 201)
    p.send_now({"title": "Alpha", "body": "The server crashed", "url": "/#s/alpha/dashboard", "tag": "alpha", "kind": "crash",
                "sid": "alpha"})
    assert sorted(posted) == [(who, {"title": "Alpha", "body": "The server crashed", "url": "/#s/alpha/dashboard", "tag": "alpha",
                                     "sid": "alpha", "who": who}) for who in ("owner", "user:u1")]
    posted.clear()
    p.send_now({"title": "Craft Conductor", "body": "Little disk space left", "url": "/", "tag": "disk", "kind": "computer"})
    assert posted == [("owner", {"title": "Craft Conductor", "body": "Little disk space left", "url": "/", "tag": "disk", "who": "owner"})]


def test_a_damaged_list_of_phones_is_read_as_none(tmp_path):
    """push.json whose list of phones isn't one (or holds entries missing their address) raised
    wherever it was read: sending, and the notifications page."""
    p = push.Push(tmp_path)
    for subs in (5, None, [{"id": "a"}, 7, {"id": 3, "endpoint": "https://fcm.googleapis.com/x", "name": "Phone"}]):
        p.path.write_text(json.dumps({"subscriptions": subs}))
        assert p.send_now({"title": "t", "body": "b"}) == []  # (nobody to send to, and nothing raised)


def test_a_device_another_person_signed_in_on_says_its_not_yours(hub_env):
    """A phone turned on as an invited person, then signed in on as the owner: the page said "Notifications are
    on" though the server still had it as the invited person's (#313). The page asks whose it is (yours), and
    turns it on again for whoever is signed in; signing out takes it away from the person leaving."""
    import time
    from test_hub import login
    from test_web import Client
    hub, owner = hub_env
    hub.ui.host = "0.0.0.0"   # (people can be invited)
    token, _ = hub.ui.users.invite("Sam", {"alpha": ["status.view"]}, time.time())
    hub.ui.users.accept(token, "sam", "Sam-Strong-Pass-4", time.time())
    sam = Client(owner.base)
    assert sam.post("/api/login", {"username": "sam", "password": "Sam-Strong-Pass-4"})[0] == 200
    _, key, auth = phone()
    device = {"endpoint": FCM, "keys": {"p256dh": key, "auth": auth}, "name": "Phone"}
    assert sam.post("/api/hub/phone/subscribe", device)[0] == 200
    assert sam.post("/api/hub/phone/prefs", {"endpoint": FCM})[1]["yours"] is True
    login(owner)   # (the owner signs in on the same phone)
    prefs = owner.post("/api/hub/phone/prefs", {"endpoint": FCM})[1]
    assert prefs["yours"] is False   # (the page shows Turn on notifications here, or turns them on again itself)
    assert owner.post("/api/hub/phone/subscribe", device)[0] == 200
    assert owner.post("/api/hub/phone/prefs", {"endpoint": FCM})[1]["yours"] is True
    assert [d["who"] for d in hub.push.subscriptions()] == ["owner"]
    assert sam.post("/api/hub/phone/prefs", {"endpoint": FCM})[0] == 404   # (no longer Sam's)
    # Signing out: the page takes the device away from the person signing out.
    assert owner.post("/api/hub/phone/unsubscribe", {"endpoint": FCM})[1]["removed"] == 1
    assert hub.push.subscriptions() == []


def test_an_invited_person_cant_fill_the_owners_devices(tmp_path):
    """The 20 devices were for everyone together: an invited person could turn notifications on
    for 20 and the owner then couldn't. Each invited person has 5 of their own now."""
    p = push.Push(tmp_path)
    _, key, auth = phone()
    for n in range(push.PERSON_SUBSCRIPTIONS):
        p.subscribe(f"{FCM}sam{n}", key, auth, "Sam's", who="user:sam")
    with pytest.raises(push.PushError, match="up to 5"):
        p.subscribe(f"{FCM}sam-more", key, auth, "Sam's", who="user:sam")
    assert p.subscribe(f"{FCM}owner", key, auth, "Owner's")["name"] == "Owner's"


def gone(monkeypatch, p, status=410):
    """The push service says every address with "gone" in it is closed for good."""
    monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag: status if "gone" in sub["endpoint"] else 201)


@pytest.mark.parametrize("no, tries, works", [(1, 2, True), (3, 4, True), (4, 4, False)])
def test_a_new_address_that_isnt_known_yet(tmp_path, monkeypatch, no, tries, works):
    """Google's push service answers 410 to some brand-new addresses for a few seconds. The device was forgotten then,
    and "Send a test" said that it didn't go through (#867)."""
    p, asked = push.Push(tmp_path), []
    monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag: asked.append(1) or (410 if len(asked) <= no else 201))
    turn_on(p)
    assert p.send_now({"title": "t", "body": "b"})[0]["ok"] is works
    assert len(asked) == tries and len(p.subscriptions()) == works


def test_an_address_thats_been_on_for_a_while_isnt_asked_again(tmp_path, monkeypatch):
    p, asked = push.Push(tmp_path), []
    monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag: asked.append(1) or 410)
    turn_on(p)
    now = push.time.time()
    monkeypatch.setattr(push.time, "time", lambda: now + push.NEW_ADDRESS + 1)
    p.send_now({"title": "t", "body": "b"})
    assert len(asked) == 1 and p.subscriptions() == []


@pytest.mark.parametrize("status", [404, 410])
def test_an_address_that_is_gone_isnt_taken_again(tmp_path, monkeypatch, status):
    """A phone whose push address had died handed the same one in each time notifications were turned on: "on",
    and every notification failed (HTTP 410). Craft Conductor says so now, and the page makes a new one (#581)."""
    p = push.Push(tmp_path)
    gone(monkeypatch, p, status)
    _, key, auth = phone()
    p.subscribe(FCM + "gone", key, auth, "Phone")
    p.set_kinds(FCM + "gone", ["crash", "status"])
    assert p.send_now({"title": "t", "body": "b"})[0]["status"] == status
    assert p.subscriptions() == [] and FCM not in p.path.read_text()   # (remembered as a hash, not the address)
    again = push.Push(tmp_path)   # (also after a restart)
    assert again.subscribe(FCM + "gone", key, auth, "Phone") == again.subscribe(FCM + "gone", key, auth, "Phone", who="user:sam") == {"gone": True}
    assert again.subscriptions() == []
    # Someone else signing in there doesn't get what the person before them had chosen; that person does, later.
    assert again.subscribe(FCM + "new", key, auth, "Phone", who="user:sam", was=FCM + "gone")["kinds"] == push.DEFAULT_KINDS
    assert again.subscribe(FCM + "new", key, auth, "Phone")["kinds"] == ["crash", "status"]
    assert again.subscribe(FCM + "gone", key, auth, "Phone") == {"gone": True}


def test_an_error_that_isnt_for_good_keeps_the_device(tmp_path, monkeypatch):
    p = push.Push(tmp_path)
    _, key, auth = phone()
    p.subscribe(FCM, key, auth, "Phone")
    for status in (400, 403, 413, 429, 500, 503):
        monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag, status=status: status)
        assert p.send_now({"title": "t", "body": "b"})[0]["ok"] is False
    assert len(p.subscriptions()) == 1 and "id" in p.subscribe(FCM, key, auth, "Phone")


def test_the_devices_that_arent_on_are_a_short_list_for_each_person(tmp_path, monkeypatch):
    p = push.Push(tmp_path)
    gone(monkeypatch, p)
    _, key, auth = phone()
    p.subscribe(FCM + "gone-owner", key, auth, "Phone")
    p.send_now({"title": "t", "body": "b"})
    for n in range(push.PAST_KEPT + 3):   # (an invited person's can't push the owner's out)
        made = p.subscribe(f"{FCM}gone{n}", key, auth, "Sam's", who="user:sam")
        p.send_now({"title": "t", "body": "b"}, only=made["id"])
    assert len(p._load()["past"]) == push.PAST_KEPT + 1
    assert "gone" in p.subscribe(FCM + "gone-owner", key, auth, "Phone")
    assert "gone" in p.subscribe(f"{FCM}gone{push.PAST_KEPT + 2}", key, auth, "Sam's", who="user:sam")
    assert "id" in p.subscribe(f"{FCM}gone0", key, auth, "Sam's", who="user:sam")   # (the oldest is forgotten)


def test_a_device_turned_on_again_while_a_notification_was_on_its_way(tmp_path, monkeypatch):
    """The same dead address handed in again (a new id) before the push service's answer came: it goes too, with
    what it has chosen by then."""
    p = push.Push(tmp_path)
    _, key, auth = phone()
    p.subscribe(FCM, key, auth, "Phone")

    def post(k, sub, payload, tag):
        p.subscribe(FCM, key, auth, "Phone")
        p.set_kinds(FCM, ["join"])
        return 410
    monkeypatch.setattr(p, "_post", post)
    p.send_now({"title": "t", "body": "b"})
    assert p.subscriptions() == [] and p.subscribe(FCM, key, auth, "Phone") == {"gone": True}
    assert p.subscribe(FCM + "2", key, auth, "Phone", was=FCM)["kinds"] == ["join"]


def test_an_older_or_damaged_push_file_still_loads(tmp_path):
    _, key, auth = phone()
    device = {"id": "a1", "endpoint": FCM, "p256dh": key, "auth": auth, "name": "Phone", "created": 1.0,
              "service": "fcm.googleapis.com", "who": "owner"}
    for extra in ({}, {"past": None}, {"past": 5}, {"past": [7, {}, {"hash": 3}, {"hash": "a", "who": "owner"}]}):   # ({}: from before 0.31.5)
        p = push.Push(tmp_path)
        p.path.write_text(json.dumps({"vapid": "1f", "subscriptions": [device], **extra}))
        assert [d["name"] for d in p.subscriptions()] == ["Phone"]
        assert p.subscribe(FCM + "2", key, auth, "Tablet")["name"] == "Tablet"
        p._forget_gone([device])
        assert "gone" in p.subscribe(FCM, key, auth, "Phone") and [d["name"] for d in p.subscriptions()] == ["Tablet"]


# ------------------------------------------------------------------ turned off, removed, and on again (#605, #606)
def turn_on(p, address=FCM, who="owner", **more):
    _, key, auth = phone()
    return p.subscribe(address, key, auth, "Phone", who=who, **more)


def on(p):
    return [(s["who"], s["kinds"]) for s in p.subscriptions()]


@pytest.mark.parametrize("by", ["id", "endpoint"])
def test_a_device_that_was_removed_doesnt_come_back_by_itself(tmp_path, by):
    """Remove in the list of devices: the next time Craft Conductor was opened on the phone, it was on again (#605)."""
    p = push.Push(tmp_path)
    device = turn_on(p)
    p.set_kinds(FCM, ["join"])
    p.unsubscribe(off=True, **({"sub_id": device["id"]} if by == "id" else {"endpoint": FCM}))
    p = push.Push(tmp_path)   # (also after a restart)
    assert turn_on(p, auto=True) == {"off": True} == turn_on(p, auto=True) and on(p) == [] and FCM not in p.path.read_text()
    assert turn_on(p)["kinds"] == ["join"]   # (someone pressed Turn on notifications here: with its choices)
    assert turn_on(p, auto=True)["kinds"] == ["join"] and len(on(p)) == 1


def test_a_device_nobody_removed_comes_back_by_itself(tmp_path):
    """The list was lost or damaged, or Craft Conductor installed again (#309)."""
    p = push.Push(tmp_path)
    assert "id" in turn_on(p, auto=True)
    p.path.write_text(json.dumps({**json.loads(p.path.read_text()), "subscriptions": 5}))
    assert on(p) == [] and "id" in turn_on(p, auto=True)
    p.path.unlink()
    assert "id" in turn_on(p, auto=True)


def test_removed_is_for_that_person_only(tmp_path):
    """Someone else signing in on the device gets theirs by itself, as before; the one it was removed for doesn't."""
    p = push.Push(tmp_path)
    p.unsubscribe(sub_id=turn_on(p)["id"], off=True)
    assert "id" in turn_on(p, who="user:sam", auto=True) and on(p) == [("user:sam", push.DEFAULT_KINDS)]
    # The owner signs in there again, with Sam's still on: Sam's stop there (someone else is signed in), the owner's stay off.
    assert turn_on(p, auto=True) == {"off": True} and on(p) == []
    assert "id" in turn_on(p, who="user:sam", auto=True)
    # Once someone turns notifications on there, it isn't off for anyone.
    turn_on(p, who="user:sam")
    assert "id" in turn_on(p, auto=True) and on(p) == [("owner", push.DEFAULT_KINDS)]


def test_each_person_keeps_their_own_choices_on_a_device(tmp_path):
    p = push.Push(tmp_path)
    turn_on(p)
    p.set_kinds(FCM, ["join"])
    assert turn_on(p, who="user:sam", auto=True)["kinds"] == push.DEFAULT_KINDS   # (they got the owner's before)
    p.set_kinds(FCM, ["lag"])
    assert turn_on(p, auto=True)["kinds"] == ["join"]
    p.unsubscribe(endpoint=FCM)   # (signs out: on again at the next sign-in)
    assert turn_on(p, who="user:sam", auto=True)["kinds"] == ["lag"] and turn_on(p, auto=True)["kinds"] == ["join"]


def test_the_choices_go_along_to_the_devices_next_address(tmp_path):
    """Turn off drops the browser's address, and turning on makes another one: the choices were lost (#606)."""
    p = push.Push(tmp_path)
    turn_on(p)
    p.set_kinds(FCM, ["join"])
    p.unsubscribe(endpoint=FCM, off=True)
    assert turn_on(p, FCM + "2", who="user:sam", was=FCM)["kinds"] == push.DEFAULT_KINDS   # (someone else first)
    p.set_kinds(FCM + "2", ["lag"])
    p.unsubscribe(endpoint=FCM + "2", off=True)
    assert turn_on(p, FCM + "3", was=FCM + "2")["kinds"] == ["join"]
    assert turn_on(p, FCM + "3", who="user:sam", auto=True)["kinds"] == ["lag"]
    for odd in (5, None, "", ["x"], {"a": 1}, FCM + "never", "x" * 5000, "\ud800"):
        assert turn_on(p, FCM + "4", was=odd)["kinds"] == push.DEFAULT_KINDS
        p.unsubscribe(endpoint=FCM + "4")


NEXT = FCM + "2"


def closed_for_good(p, address=FCM):
    p._forget_gone([{"endpoint": address}])


@pytest.mark.parametrize("kinds", [["join"], push.DEFAULT_KINDS])
def test_the_newer_address_says_what_was_chosen(tmp_path, kinds):
    """Something is remembered for both addresses, and the page still names the older one (the answer to its last hand-in
    was lost): "list.remove(x): x not in list", at every try. The newer one, this address's own, counts."""
    p = push.Push(tmp_path)
    turn_on(p)
    p.set_kinds(FCM, kinds)
    closed_for_good(p)
    assert turn_on(p, NEXT, was=FCM, auto=True)["kinds"] == kinds
    p.set_kinds(NEXT, ["lag"])
    p.unsubscribe(sub_id=p.subscriptions()[0]["id"], off=True)
    assert turn_on(p, NEXT, was=FCM, auto=True) == {"off": True} == turn_on(p, NEXT, was=FCM, auto=True) and on(p) == []
    assert turn_on(p, NEXT, was=FCM)["kinds"] == ["lag"] == turn_on(p, NEXT, was=FCM)["kinds"]
    assert turn_on(p, FCM) == {"gone": True} and on(p) == [("owner", ["lag"])]


def test_a_device_that_is_on_isnt_turned_off_by_its_older_address(tmp_path):
    """Removed while its address was found dead, then turned on there with a press: the page hands in the older address
    once more, by itself, and what counts is that it's on."""
    p = push.Push(tmp_path)
    turn_on(p)
    p.set_kinds(FCM, ["join"])
    p.unsubscribe(endpoint=FCM, off=True)
    closed_for_good(p)
    turn_on(p, NEXT, was=FCM)
    p.set_kinds(NEXT, ["lag"])
    assert turn_on(p, NEXT, was=FCM, auto=True)["kinds"] == ["lag"] and on(p) == [("owner", ["lag"])]


def test_turn_off_that_didnt_reach_craft_conductor(tmp_path):
    """The browser dropped the address, and here it's still on the list: turned on again it's one device, with its choices."""
    p = push.Push(tmp_path)
    turn_on(p)
    p.set_kinds(FCM, ["join"])
    assert turn_on(p, NEXT, was=FCM)["kinds"] == ["join"]
    assert [s["endpoint"] for s in p._load()["subscriptions"]] == [NEXT]


def test_the_address_before_is_someone_elses_now(tmp_path):
    """Naming an address gives nobody someone else's choices, and doesn't stop their notifications."""
    p = push.Push(tmp_path)
    turn_on(p, who="user:sam")
    p.set_kinds(FCM, ["join"])
    assert turn_on(p, NEXT, was=FCM)["kinds"] == push.DEFAULT_KINDS
    assert turn_on(p, NEXT, was=FCM, auto=True)["kinds"] == push.DEFAULT_KINDS
    assert on(p) == [("user:sam", ["join"]), ("owner", push.DEFAULT_KINDS)]


def test_several_people_are_remembered_for_both_addresses(tmp_path):
    p = push.Push(tmp_path)
    people = ["owner", "user:sam", "user:kim", "user:lee"]
    for address, kinds in ((FCM, "join"), (NEXT, "lag")):
        for who in people[:3] if address == FCM else people[1:]:
            turn_on(p, address, who=who, auto=True)
            p.set_kinds(address, [kinds])
            p.unsubscribe(endpoint=address, off=who != "user:kim")
    p.path.write_text(json.dumps({**json.loads(p.path.read_text()), "past": p._load()["past"] * 2}))   # (and each of them twice)
    assert turn_on(p, NEXT, who="user:sam", was=FCM, auto=True) == {"off": True}
    assert sorted(x["who"] for x in p._load()["past"]) == sorted(people)   # (one for each: the newer)
    assert turn_on(p, NEXT, who="user:kim", was=FCM, auto=True)["kinds"] == ["lag"]   # (signed out there, not off)
    assert turn_on(p, NEXT, who="owner", was=FCM)["kinds"] == ["join"]
    assert [turn_on(p, NEXT, who=who, was=FCM, auto=True)["kinds"] for who in people[1:]] == [["lag"]] * 3


def test_a_full_list_of_devices_that_arent_on(tmp_path):
    p = push.Push(tmp_path)
    for n in range(push.PAST_KEPT):
        turn_on(p, f"{FCM}-{n}")
        p.set_kinds(f"{FCM}-{n}", ["join"] if n else ["lag"])
        p.unsubscribe(endpoint=f"{FCM}-{n}", off=True)
    closed_for_good(p, f"{FCM}-1")
    assert turn_on(p, f"{FCM}-0", was=f"{FCM}-1")["kinds"] == ["lag"]
    assert len(p._load()["past"]) == push.PAST_KEPT - 1


@pytest.mark.parametrize("odd", ["", "nonsense", "https://[", "https://fcm.googleapis.com:port/x", "https://example.com/x", 5, None, True, ["a"],
                                 {"a": 1}, "\ud800", FCM + "x" * 2_000_000], ids=lambda x: repr(x)[:20])
def test_an_address_before_that_isnt_one(tmp_path, odd):
    p = push.Push(tmp_path)
    assert turn_on(p, was=odd)["kinds"] == push.DEFAULT_KINDS == turn_on(p, was=odd, auto=True)["kinds"]
    assert len(on(p)) == 1 and not p._load().get("past")
    if odd is not None:
        with pytest.raises(push.PushError, match="isn't a push service"):
            turn_on(p, odd)


def test_removed_while_its_address_was_found_dead(tmp_path, monkeypatch):
    """A notification is on its way when the owner removes the device, and its address turns out to be gone: the new one
    the page makes doesn't bring it back."""
    p = push.Push(tmp_path)
    device = turn_on(p)
    monkeypatch.setattr(p, "_post", lambda k, sub, payload, tag: p.unsubscribe(sub_id=device["id"], off=True) and 410)
    p.send_now({"title": "t", "body": "b"})
    assert turn_on(p, auto=True) == {"gone": True} and turn_on(p, FCM + "2", auto=True, was=FCM) == {"off": True} and on(p) == []
    assert "id" in turn_on(p, FCM + "2")


def test_the_page_can_remove_turn_off_and_sign_out(hub_env):
    """The same through Craft Conductor's own addresses for the page: Remove and Turn off keep it off, Sign out doesn't."""
    from test_hub import login
    hub, c = hub_env
    login(c)
    _, key, auth = phone()
    device = {"endpoint": FCM, "keys": {"p256dh": key, "auth": auth}, "name": "Phone"}

    def hand_in(**more):
        return c.post("/api/hub/phone/subscribe", {**device, **more})[1]["device"]
    made = hand_in()
    assert c.post("/api/hub/phone/remove", {"id": made["id"]})[0] == 200
    assert hand_in(auto=True) == {"off": True} and "id" in hand_in()
    assert c.post("/api/hub/phone/unsubscribe", {"endpoint": FCM})[1]["removed"] == 1
    assert hand_in(auto=True) == {"off": True} and "id" in hand_in()
    assert c.post("/api/hub/phone/unsubscribe", {"endpoint": FCM, "signing_out": True})[1]["removed"] == 1
    assert "id" in hand_in(auto=True)


def test_nothing_is_kept_about_someone_who_was_removed(hub_env):
    """A new sign-in link keeps what was removed off; removing the person forgets their devices."""
    import time
    from test_hub import login
    hub, owner = hub_env
    login(owner)
    hub.ui.host = "0.0.0.0"   # (people can be invited)
    token, person = hub.ui.users.invite("Sam", {"alpha": ["status.view"]}, time.time())
    who = f"user:{person['id']}"
    turn_on(hub.push)
    hub.push.set_kinds(FCM, ["join"])
    hub.push.unsubscribe(sub_id=turn_on(hub.push, FCM + "sam", who=who)["id"], off=True)
    turn_on(hub.push, FCM + "sam2", who=who)
    hub.ui.sign_out_person(person["id"])
    assert turn_on(hub.push, FCM + "sam", who=who, auto=True) == {"off": True} and on(hub.push) == [("owner", ["join"])]
    assert owner.post("/api/hub/users/remove", {"id": person["id"]})[0] == 200
    assert who not in hub.push.path.read_text() and on(hub.push) == [("owner", ["join"])]
