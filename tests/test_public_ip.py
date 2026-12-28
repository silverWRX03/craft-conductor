"""Friends at home and friends elsewhere: a local link and an internet link."""

import io
from types import SimpleNamespace

import pytest

from craft_conductor import share
from craft_conductor.http import HttpClient, HttpError

from test_hub import login


def test_public_ip_lookup(hub_env):
    hub, c = hub_env
    login(c)
    url = hub.PUBLIC_IP_SERVICES[0]
    hub.http.json[url] = HttpError(url, 503, "down")
    hub.http.json[hub.PUBLIC_IP_SERVICES[1]] = {"ip": "10.0.0.5"}   # not a public address: ignored
    hub.http.json[hub.PUBLIC_IP_SERVICES[2]] = {"ip": "93.184.216.34"}
    with pytest.raises(RuntimeError):
        hub.PUBLIC_IP_SERVICES = hub.PUBLIC_IP_SERVICES[:2]
        hub.public_ip()
    del hub.PUBLIC_IP_SERVICES
    status, body, _ = c.post("/api/hub/share/public-ip")
    assert status == 200 and body["ip"] == "93.184.216.34" and body["share"]["address"] == "93.184.216.34"

    # A server with friend downloads on gets both links.
    assert c.post("/api/servers/alpha/client", {"enabled": True})[0] == 200
    links = c.get("/api/servers/alpha/client")[1]["links"]
    from craft_conductor import join
    internet = join.parse_invite(links["internet"])  # an invite code, pinned to this computer's certificate
    assert internet.host == "93.184.216.34" and internet.fp == hub.share_fingerprint()
    assert links["local"] is None or join.parse_invite(links["local"]).fp == internet.fp


def test_each_press_asks_again(hub_env, monkeypatch):
    """The answers of the last few minutes are kept, and this one was too: the router's new address wasn't seen (#829)."""
    hub, c = hub_env
    login(c)
    http = HttpClient()
    answers = [b'{"ip": "93.184.216.34"}', b'{"ip": "93.184.216.35"}']
    monkeypatch.setattr(http, "_open", lambda req: io.BytesIO(answers.pop(0)))
    monkeypatch.setattr(hub, "http", http)
    assert [c.post("/api/hub/share/public-ip")[1]["ip"] for _ in range(2)] == ["93.184.216.34", "93.184.216.35"]
    assert hub.share_settings()["address"] == "93.184.216.35"


def test_only_an_ipv4_address_is_used(hub_env):
    """Friends' download only listens on IPv4, and an IPv6 address was saved for it (#720)."""
    hub, c = hub_env
    login(c)
    first, second, third = hub.PUBLIC_IP_SERVICES
    before = hub.share_settings()["address"]
    hub.http.json[first] = HttpError(first, None, "no route")
    hub.http.json[second] = hub.http.json[third] = {"ip": "2606:4700:4700::1111"}
    status, body, _ = c.post("/api/hub/share/public-ip")
    assert status != 200 and "couldn't find your IPv4 address, only an IPv6 one" in body["error"]
    assert hub.share_settings()["address"] == before
    hub.http.json[third] = {"ip": "93.184.216.34"}
    assert c.post("/api/hub/share/public-ip")[1]["ip"] == "93.184.216.34"


def test_friends_on_the_same_network_join_through_it():
    hub = SimpleNamespace(share_settings=lambda: {"address": "93.184.216.34"})
    server = SimpleNamespace(hub=hub)
    d = SimpleNamespace(m=SimpleNamespace(server_dir=__import__("pathlib").Path("/nonexistent")))
    address = share.ShareServer.address
    assert address(server, d, "192.168.1.20") == "192.168.1.20"
    assert address(server, d, "93.184.216.34") == "93.184.216.34"
    assert address(server, d, "mc.example.com") == "93.184.216.34"
    assert share._is_local("localhost") and not share._is_local("8.8.8.8")
