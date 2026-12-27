"""Mods' config files: found per mod, read and saved safely."""

import io
import json
import random
import time
import zipfile

import pytest

from craft_conductor import configs

from test_hub import login


def jar(path, fabric_id=None, forge_ids=()):
    with zipfile.ZipFile(path, "w") as z:
        if fabric_id:
            z.writestr("fabric.mod.json", json.dumps({"id": fabric_id, "name": fabric_id.title()}))
        if forge_ids:
            z.writestr("META-INF/mods.toml", "modLoader=\"javafml\"\n" + "".join(
                f'[[mods]]\nmodId="{i}"\ndisplayName="{i.title()} Mod"\n' for i in forge_ids))


def server(tmp_path):
    sd = tmp_path / "server"
    (sd / "mods").mkdir(parents=True)
    jar(sd / "mods" / "lithium.jar", fabric_id="lithium")
    jar(sd / "mods" / "create.jar", forge_ids=["create", "create_sa"])
    (sd / "config" / "jei").mkdir(parents=True)
    (sd / "config" / "lithium.properties").write_text("mixin.ai=true\n")
    (sd / "config" / "create-server.toml").write_text("[kinetics]\nspeed = 1\n")
    (sd / "config" / "create_sa-common.toml").write_text("x = 1\n")
    (sd / "config" / "jei" / "jei-server.ini").write_text("[a]\nb=1\n")
    (sd / "config" / "notes.bin").write_bytes(b"\x00")
    (sd / "world" / "serverconfig").mkdir(parents=True)
    (sd / "world" / "serverconfig" / "create-server.toml").write_text("y = 2\n")
    return sd


def test_files_are_grouped_by_mod(tmp_path):
    sd = server(tmp_path)
    assert configs.jar_mods(sd / "mods" / "create.jar") == [("create", "Create Mod"), ("create_sa", "Create_Sa Mod")]
    g = configs.grouped(sd, [])
    by = {m["mod_id"]: m["files"] for m in g["mods"]}
    assert by["lithium"] == ["config/lithium.properties"]
    assert by["create"] == ["config/create-server.toml", "world/serverconfig/create-server.toml"]
    assert by["create_sa"] == ["config/create_sa-common.toml"]
    assert g["other"] == ["config/jei/jei-server.ini"]  # no JEI jar here; .bin isn't a config


def damaged_jars(path, name="fabric.mod.json", text=json.dumps({"id": "good", "name": "Good Mod", "authors": [f"author {i}" for i in range(60)]}).encode()):
    """Mod files that open, but with this file damaged inside: written over at random places (the same ones every time),
    or marked as locked, or as packed in a way that Python doesn't know."""
    at_random = random.Random(655)
    for way, times in ((zipfile.ZIP_DEFLATED, 40), (zipfile.ZIP_BZIP2, 10), (zipfile.ZIP_LZMA, 20)):
        whole = io.BytesIO()
        with zipfile.ZipFile(whole, "w", way) as z:
            z.writestr(name, text)
        data, info = whole.getvalue(), zipfile.ZipFile(whole).getinfo(name)
        first, listed = 30 + len(name), data.index(b"PK\1\2")   # (where its packed text begins, and what the list says of it)
        for i in range(times):
            at = first + (at_random.randrange(info.compress_size) if i else 4)
            yield path / f"packed{way}-{i}.jar", data[:at] + at_random.randbytes(4) + data[at + 4:] if at + 4 < listed else data[:at] + b"\xff" + data[at + 1:]
        yield path / f"locked{way}.jar", data[:listed + 8] + b"\1" + data[listed + 9:]
        yield path / f"unknown{way}.jar", data[:listed + 10] + b"\x63" + data[listed + 11:]
        yield path / f"newer{way}.jar", data[:listed + 6] + b"\xc8" + data[listed + 7:]


def test_a_mod_file_thats_damaged_inside_is_passed_over(tmp_path):
    """The server didn't start: "Error -3 while decompressing data", without saying which file."""
    failed = []
    for path, data in damaged_jars(tmp_path):
        path.write_bytes(data)
        try:
            assert configs.jar_mods(path) in ([], [("good", "Good Mod")])
        except Exception as e:
            failed.append((path.name, repr(e)))
    assert not failed


def test_the_ping_helper_is_not_a_mod_with_config_files(tmp_path):
    sd = server(tmp_path)
    jar(sd / "mods" / "craft_conductor_ping-fabric-1.0.0.jar", fabric_id="craft_conductor_ping")
    assert [p.name for p in configs.jars(sd)] == ["create.jar", "lithium.jar"]
    assert "craft_conductor_ping" not in [m["mod_id"] for m in configs.grouped(sd, [])["mods"]]


def test_read_and_save_safely(tmp_path):
    sd = server(tmp_path)
    backups = tmp_path / "backups"
    f = configs.read(sd, "config/create-server.toml")
    assert f["format"] == "toml" and "speed" in f["text"]
    r = configs.write(sd, backups, "config/create-server.toml", "[kinetics]\nspeed = 2\n", f["modified"])
    assert (sd / "config" / "create-server.toml").read_text() == "[kinetics]\nspeed = 2\n"
    assert (backups / r["backup"]).read_text() == "[kinetics]\nspeed = 1\n"
    with pytest.raises(configs.ConfigFileError, match="changed on disk"):
        configs.write(sd, backups, "config/create-server.toml", "x", f["modified"] - 100)
    # Windows line endings stay Windows line endings.
    (sd / "config" / "lithium.properties").write_bytes(b"a=1\r\nb=2\r\n")
    configs.write(sd, backups, "config/lithium.properties", "a=1\nb=3\n")
    assert (sd / "config" / "lithium.properties").read_bytes() == b"a=1\r\nb=3\r\n"
    (sd / "config" / "x.json").write_text("{}")
    with pytest.raises(configs.ConfigFileError, match="valid JSON"):
        configs.write(sd, backups, "config/x.json", "{oops")
    for bad in ("../server.properties", "/etc/passwd", "config/../server.properties", "server.properties",
                "config/notes.bin", "mods/lithium.jar", "C:/x.toml"):
        with pytest.raises(configs.ConfigFileError):
            configs.read(sd, bad)


COMMENTED = """// Written by the mod
{
  "url": "https://example.com/a,]", /* where,
  it is */
  "say": "a \\"quote\\" // not a comment, }",
  "list": [1, 2, ],  // the last comma
}
"""


@pytest.mark.parametrize("text", [COMMENTED, '{"a": 1,}', '[1, // one\n]', '{"a": 1} // done', '/**/{}'])
def test_a_json_file_with_comments_can_be_saved(tmp_path, text):
    """Mods write such files themselves, and the editor refused them (#775). What was typed is what's in the file."""
    sd = server(tmp_path)
    (sd / "config" / "x.json").write_bytes(b"// a mod's own\n{}\n")
    configs.write(sd, tmp_path / "backups", "config/x.json", text)
    assert (sd / "config" / "x.json").read_bytes() == text.encode()


@pytest.mark.parametrize("text", ["{oops", "{", "", "// only this", '{"a": 1,,}', "[,]", '{"a":,}', '{"a" 1} // no', '{"a": 1} /* no end', '{"a": "no end // }',
                                  '{"a": 1} /*/', "{} {}", '{"a": 1 /'], ids=str)
def test_a_broken_json_file_is_still_refused(tmp_path, text):
    sd = server(tmp_path)
    (sd / "config" / "x.json").write_bytes(b"{}")
    with pytest.raises(configs.ConfigFileError, match="valid JSON"):
        configs.write(sd, tmp_path / "backups", "config/x.json", text)
    assert (sd / "config" / "x.json").read_bytes() == b"{}"


def test_a_big_broken_file_takes_no_time():
    started = time.monotonic()
    for text in ('"' + '\\"' * 400_000, "/* " * 300_000, "[" + " " * 500_000 + "," + " " * 500_000, "[,{:" * 250_000, '{"a": 1, // no\n' * 60_000):
        with pytest.raises(ValueError):
            configs.check_json(text)
    assert time.monotonic() - started < 10


def test_a_mistake_is_named_where_it_is():
    with pytest.raises(ValueError, match="line 3 column 9"):
        configs.check_json('{ // one\n"a": 1, /* two\n */ "b" 2}')


def test_config_editor_api(hub_env):
    hub, c = hub_env
    login(c)
    sd = hub.get("alpha").m.server_dir
    (sd / "config").mkdir(exist_ok=True)
    (sd / "config" / "goodmod.json").write_text('{"a": 1}')
    g = c.get("/api/servers/alpha/configs")[1]
    assert "config/goodmod.json" in g["other"]  # the fake jars declare no mod ids
    f = c.get("/api/servers/alpha/configs/file?path=config/goodmod.json")[1]
    assert f["text"] == '{"a": 1}' and f["format"] == "json"
    status, body, _ = c.post("/api/servers/alpha/configs/file", {"path": "config/goodmod.json", "text": '{"a": 2}',
                                                                  "modified": f["modified"]})
    assert status == 200 and not body["running"]
    assert c.post("/api/servers/alpha/configs/file", {"path": "config/goodmod.json", "text": "{"})[0] == 400
    assert c.get("/api/servers/alpha/configs/file?path=../craft-conductor.toml")[0] == 400
