"""A modpack's update to a server whose server.properties was deleted, and a port in it that's used here already (#677): as in
setup, it isn't taken over. The server keeps the one it had, as its newest backup knows it, or gets a free one."""
import pytest

from craft_conductor import packupdate
from craft_conductor.hub import port_free
from craft_conductor.properties import read_properties, write_properties

from test_own_files import Off
from test_pack_update import build, publish
from test_setup_again import setup  # noqa: F401 (the fixture)

HEAD = "the modpack has its own server settings; you can change them on the server's Settings page"


def port_of(setup, sid):  # noqa: F811
    return read_properties(setup.hub.get(sid).m.server_dir / "server.properties")["server-port"]


@pytest.fixture
def server(setup, http, modrinth):  # noqa: F811
    """A server on port 25599 made from a modpack; ``server(port, ...)`` deletes its settings and publishes an update with that port."""
    mod = lambda n: build(http, modrinth, "PMODAAAA", f"PV00000{n}", "A Mod")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [mod(1)], {"overrides/config/a.txt": "one"})
    status, r, _ = setup.c.post("/api/hub/create", {"loader": "fabric", "minecraft": "1.21.1", "motd": "Second", "accept_eula": True,
                                                    "port": 25599, "modpack_version": "PACKV001"})
    assert status == 200, r
    setup.sid = r["id"]
    assert setup.wait()["ok"] and port_of(setup, setup.sid) == "25599"

    def ready(port, backup=True, mods=1):
        if backup:
            job(setup, "backups/create")
        (setup.server / "server.properties").unlink()
        publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [mod(mods)],
                {"overrides/config/a.txt": "two", "overrides/server.properties": (f"server-port={port}\n" if port else "") + "difficulty=hard\n"})
    return ready


def job(setup, what, **body):  # noqa: F811
    setup.hub.get(setup.sid).last_job = None
    status, r, _ = setup.c.post(f"/api/servers/{setup.sid}/{what}", body)
    assert status == 200, r
    done = setup.wait()
    assert done["ok"], done["message"]
    return done["message"].split("\n")


def told(setup, said):  # noqa: F811
    """What the result says of the port; Activity says the same."""
    events = [e["message"] for e in setup.c.get(f"/api/servers/{setup.sid}/events?since=0")[1]["events"]]
    lines = [x for x in said if x.startswith("Port: ")]
    assert said[1] == HEAD and "Difficulty: the modpack sets Hard." in said and [x for x in events if x.startswith("Port: ")] == lines, (said, events)
    return lines


@pytest.mark.parametrize("mods", [1, 2], ids=["only its own files", "its mods too"])
@pytest.mark.parametrize("whose", ["another server's", "Craft Conductor's"])
def test_the_server_keeps_its_own_port(setup, server, whose, mods):  # noqa: F811
    port = port_of(setup, "alpha") if "another" in whose else setup.hub.ui.httpd.server_address[1]
    server(port, mods=mods)
    said = job(setup, "modpack/update", version="PACKV002")
    assert port_of(setup, setup.sid) == "25599"
    assert told(setup, said) == [f"Port: the modpack wants {port}, which is already used here, so yours stays: 25599."]


def test_a_port_that_nobody_uses_here_is_the_packs(setup, server):  # noqa: F811
    server(25777)
    said = job(setup, "modpack/update", version="PACKV002")
    assert port_of(setup, setup.sid) == "25777" and told(setup, said) == ["Port: the modpack sets 25777."]


def test_a_pack_without_a_port(setup, server):  # noqa: F811
    assert 0 in setup.hub.reserved_ports()  # (the panel's, when it's any free one)
    server(None)
    said = job(setup, "modpack/update", version="PACKV002")
    assert "server-port=0" not in (setup.server / "server.properties").read_text() and told(setup, said) == []


@pytest.mark.parametrize("why", ["no backup knows it", "another server has it by now"])
def test_a_free_port_when_its_own_cant_be_kept(setup, server, why):  # noqa: F811
    taken = port_of(setup, "alpha")
    server(taken, backup="another" in why)
    if "another" in why:
        write_properties(setup.hub.get("main").m.server_dir / "server.properties", {"server-port": "25599"})
    said = job(setup, "modpack/update", version="PACKV002")
    now = port_of(setup, setup.sid)
    assert int(now) not in {*setup.hub.ports(exclude=setup.sid), *setup.hub.reserved_ports()} and port_free(int(now))
    assert told(setup, said) == [f"Port: the modpack wants {taken}, which is already used here, so the server gets a free one: {now}."]


@pytest.mark.parametrize("cut", ["before it's all in", "when only noting it is left"])
def test_its_said_after_an_update_that_was_cut_off_too(setup, server, monkeypatch, cut):  # noqa: F811
    server(port := port_of(setup, "alpha"))
    d = setup.hub.get(setup.sid)

    def off(*a, **k):
        raise Off
    with monkeypatch.context() as mp:
        mp.setattr(*((packupdate, "_finish") if "noting" in cut else (packupdate.Change, "_record")), off)
        with pytest.raises(Off):
            packupdate.run(d, "PACKV002")
    d.m.settings_before = None  # (as after a new start)
    d.m.recover()
    said = d.m.recovered["message"].split("\n")
    assert port_of(setup, setup.sid) == "25599"
    assert f"Port: the modpack wants {port}, which is already used here, so yours stays: 25599." in said, said
