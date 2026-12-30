"""A push address that died (its push service answers 404 or 410) is made again, in a real browser (optional, like
test_ui_browser.py): the browser keeps handing in the dead one until the page drops it (#581). The browser's push
service and the one Craft Conductor sends to are stand-ins: nothing goes over the internet.

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_push_gone.py
"""
import os
import subprocess
import time
from pathlib import Path

import pytest

from craft_conductor import push
from test_push import FCM, phone

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")

DEAD = FCM + "-dead"


def run(client, monkeypatch, hub, scenario, unknown=0):
    """The page in a browser whose subscription is DEAD; what Craft Conductor sent, as (address, status). ``unknown``: how
    often a new address is refused before its push service knows it (#867)."""
    sent = []
    monkeypatch.setattr(push, "NEW_WAITS", (0, 0, 0) if unknown else ())  # (DEAD has been on for long)

    def post(key, sub, payload, tag):
        status = 410 if sub["endpoint"] == DEAD and scenario != "removed" else 201
        if status == 201 and sum(a != DEAD for a, _ in sent) < unknown:
            status = 410
        sent.append((sub["endpoint"], status))
        return status
    monkeypatch.setattr(hub.push, "_post", post)
    _, key, auth = phone()
    if scenario != "press-turn-on":  # (it had notifications on, with its own choices)
        who = "owner"
        if scenario == "invited":
            who = f"user:{hub.ui.users.list(0)[0]['id']}"
        hub.push.subscribe(DEAD, key, auth, "Phone", who=who)
        hub.push.set_kinds(DEAD, ["crash", "status"])
    if scenario in ("page-load", "invited", "never-lets-go", "answer-lost"):  # (a crash was sent to it while the page was closed)
        hub.push.send_now({"title": "Alpha", "body": "The server crashed", "kind": "crash", "sid": "alpha"},
                          only=hub.push.subscriptions()[0]["id"])
        assert sent.pop() == (DEAD, 410) and hub.push.subscriptions() == []
    if scenario == "removed":  # (with the Remove button, by the owner)
        assert client.post("/api/login", {"password": "PASSWORD"})[0] == 200
        assert client.post("/api/hub/phone/remove", {"id": hub.push.subscriptions()[0]["id"]})[0] == 200
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_push_gone.cjs")), client.base,
                             scenario, DEAD, FCM + "-new", key, auth], capture_output=True, text=True, encoding="utf-8",
                            timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    return sent


def addresses(hub):
    return [s["endpoint"] for s in hub.push._load()["subscriptions"]]


def test_one_press_on_send_a_test_replaces_a_dead_address(hub_env, monkeypatch):
    hub, client = hub_env
    sent = run(client, monkeypatch, hub, "press-test")
    assert sent == [(DEAD, 410), (FCM + "-new1", 201)]   # (tried again once, at the new address)
    assert addresses(hub) == [FCM + "-new1"]
    assert hub.push.kinds_for(FCM + "-new1") == ["crash", "status"]   # (what it had chosen to hear about)


def test_one_press_is_enough_when_the_new_address_isnt_known_yet(hub_env, monkeypatch):
    """Google's push service refuses some brand-new addresses for a few seconds: "Send a test" said that it didn't go
    through, and worked when it was pressed again (#867)."""
    hub, client = hub_env
    sent = [x for x in run(client, monkeypatch, hub, "press-test", unknown=2) if x[0] != DEAD]
    assert sent == [(FCM + "-new1", 410), (FCM + "-new1", 410), (FCM + "-new1", 201)]
    assert addresses(hub) == [FCM + "-new1"]


def test_one_press_on_turn_on_and_a_test_ends_with_a_working_address(hub_env, monkeypatch):
    """The report's own steps: an address Craft Conductor never sent anything to since it died."""
    hub, client = hub_env
    sent = run(client, monkeypatch, hub, "press-turn-on")
    assert sent == [(DEAD, 410), (FCM + "-new1", 201)]
    assert addresses(hub) == [FCM + "-new1"] and hub.push.kinds_for(FCM + "-new1") == push.DEFAULT_KINDS


def test_opening_the_page_replaces_an_address_known_to_be_dead(hub_env, monkeypatch):
    hub, client = hub_env
    assert run(client, monkeypatch, hub, "page-load") == [(FCM + "-new1", 201)]
    assert addresses(hub) == [FCM + "-new1"] and hub.push.kinds_for(FCM + "-new1") == ["crash", "status"]


def test_an_invited_persons_new_address_stays_theirs(hub_env, monkeypatch):
    hub, client = hub_env
    hub.ui.host = "0.0.0.0"   # (people can be invited)
    token, _ = hub.ui.users.invite("Sam", {"alpha": ["status.view"]}, time.time())
    hub.ui.users.accept(token, "sam", "Sam-Strong-Pass-4", time.time())
    run(client, monkeypatch, hub, "invited")
    assert addresses(hub) == [FCM + "-new1"]
    assert hub.push.who_of(FCM + "-new1") == f"user:{hub.ui.users.list(0)[0]['id']}"
    assert hub.push.kinds_for(FCM + "-new1") == ["crash", "status"]


def test_a_browser_that_never_lets_go_isnt_asked_again_and_again(hub_env, monkeypatch):
    hub, client = hub_env
    assert run(client, monkeypatch, hub, "never-lets-go") == []
    assert addresses(hub) == []


def test_a_removed_device_stays_off_until_someone_turns_it_on_there(hub_env, monkeypatch):
    hub, client = hub_env
    assert run(client, monkeypatch, hub, "removed") == [(DEAD, 201)]   # (nothing's wrong with its address)
    assert addresses(hub) == [DEAD]


def test_turned_off_and_on_again_it_keeps_its_choices(hub_env, monkeypatch):
    hub, client = hub_env
    assert run(client, monkeypatch, hub, "off-and-on") == [(FCM + "-new1", 201)]
    assert addresses(hub) == [FCM + "-new1"] and hub.push.kinds_for(FCM + "-new1") == ["crash", "status"]


def test_an_answer_that_was_lost_doesnt_leave_the_older_address_behind(hub_env, monkeypatch):
    """The new address was taken, and the page never heard so: opened again it's on, with nothing left to hand in."""
    hub, client = hub_env
    assert run(client, monkeypatch, hub, "answer-lost") == [(FCM + "-new1", 201)]
    assert addresses(hub) == [FCM + "-new1"] and hub.push.kinds_for(FCM + "-new1") == ["crash", "status"]


def test_send_a_test_after_a_background_notification_found_the_address_dead(hub_env, monkeypatch):
    hub, client = hub_env
    assert run(client, monkeypatch, hub, "background") == [(DEAD, 410), (FCM + "-new1", 201)]
    assert addresses(hub) == [FCM + "-new1"] and hub.push.kinds_for(FCM + "-new1") == ["crash", "status"]
