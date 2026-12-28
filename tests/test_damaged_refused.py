"""Minecraft doesn't start over a mod's file that's damaged (#672): What went wrong names the mod, says that its file is
damaged, and has the button that takes it off. Never by itself. The words are what Fabric Loader 0.20.1 (Minecraft 26.3)
and NeoForge 21.1.268 (1.21.1) really said, with their stack traces cut short. Forge's own were never seen."""
import textwrap
import time
from types import SimpleNamespace

import pytest

from craft_conductor import diagnose, explain

import conftest
from test_removed_mods import AUTO, REST, server  # noqa: F401  (a fixture)

FABRIC = """\
[22:13:42] [main/INFO]: Loading Minecraft 26.3 with Fabric Loader 0.20.1
[22:13:44] [main/ERROR]: Incompatible mods found!
net.fabricmc.loader.impl.FormattedException: net.fabricmc.loader.impl.discovery.ModResolutionException: Mod discovery failed!
\tat net.fabricmc.loader.impl.FormattedException.ofLocalized(FormattedException.java:63)
\tat net.fabricmc.installer.ServerLauncher.main(ServerLauncher.java:69)
Caused by: net.fabricmc.loader.impl.discovery.ModResolutionException: Mod discovery failed!
\tat net.fabricmc.loader.impl.discovery.ModDiscoverer.lambda$discoverMods$1(ModDiscoverer.java:155)
\t... 5 more
"""
ANALYZING = FABRIC + """\
Caused by: java.lang.RuntimeException: java.lang.RuntimeException: Error analyzing [{path}]: java.util.zip.ZipException: {why}
\tat java.base/java.util.concurrent.ForkJoinTask.reportException(Unknown Source)
Caused by: java.lang.RuntimeException: Error analyzing [{path}]: java.util.zip.ZipException: {why}
\tat net.fabricmc.loader.impl.discovery.ModDiscoverer$ModScanTask.compute(ModDiscoverer.java:300)
Caused by: java.util.zip.ZipException: {why}
\t... 9 more"""
NOT_VALID = """\
[22:32:12] [main/ERROR] [minecraft/Main]: Failed to start the minecraft server
net.neoforged.fml.ModLoadingException: Loading errors encountered:
\t- File {path} is not a valid mod file"""
NEOFORGE = """\
[22:32:11] [main/FATAL] [ne.ne.fm.ModLoader/CORE]: Error during pre-loading phase: File {path} is not a valid mod file
com.electronwill.nightconfig.core.io.WritingException: An I/O error occured
Caused by: java.util.zip.ZipException: invalid block type
[22:32:12] [main/ERROR] [minecraft/CrashReport]: Negative index in crash report handler (0/18)
[22:32:12] [main/FATAL] [ne.ne.ne.se.lo.ServerModLoader/]: Crash report saved to .\\crash-reports\\crash-2026-12-25_22.32.12-fml.txt
""" + NOT_VALID
SAID = {   # (what's damaged -> what the loader said, and the number Minecraft ended with)
    "Fabric, its fabric.mod.json": (FABRIC + """\
Caused by: net.fabricmc.loader.impl.metadata.ParseMetadataException: Error reading fabric.mod.json file for mod at {path}: java.util.zip.ZipException: invalid block type
\tat net.fabricmc.loader.impl.metadata.ModMetadataParser.parseMetadata(ModMetadataParser.java:56)
Caused by: java.util.zip.ZipException: invalid block type
\tat java.base/java.util.zip.InflaterInputStream.read(Unknown Source)
\t... 9 more""", 1),
    "Fabric, a library in it": (ANALYZING.replace("{why}", "invalid block type"), 1),
    "Fabric, cut short": (ANALYZING.replace("{why}", "zip END header not found"), 1),
    "NeoForge, its neoforge.mods.toml": (NEOFORGE, 0),
    "NeoForge, cut short": ("""\
Exception in thread "main" cpw.mods.niofs.union.UnionFileSystem$UncheckedIOException: Failed to open file system from path {path}
\tat cpw.mods.niofs.union.UnionFileSystem.openFileSystem(UnionFileSystem.java:1)
Caused by: java.util.zip.ZipException: zip END header not found
\tat jdk.zipfs/jdk.nio.zipfs.ZipFileSystem.findEND(ZipFileSystem.java:1)
\t... 9 more""", 1),
}
SAID["NeoForge 26.1.2.130, cut short"] = ("""\
[21:25:43] [main/INFO] [ne.ne.fm.ModLoader/]: Clearing ModLoader
[21:25:43] [main/ERROR] [ne.ne.fm.st.Entrypoint/]: Failed to start FML: net.neoforged.fml.ModLoadingException: Loading errors encountered:
\t- File {path} is not a jar file

\tat net.neoforged.fml.loading.FMLLoader.create(FMLLoader.java:356)
\tat net.neoforged.fml.startup.Server.main(Server.java:17)

net.neoforged.fml.startup.FatalStartupException: Failed to start FML: net.neoforged.fml.ModLoadingException: Loading errors encountered:
\t- File {path} is not a jar file

\tat net.neoforged.fml.startup.Entrypoint.startup(Entrypoint.java:71)
Caused by: net.neoforged.fml.ModLoadingException: Loading errors encountered:
\t- File {path} is not a jar file

\tat net.neoforged.fml.loading.FMLLoader.create(FMLLoader.java:356)
\t... 1 more""", 1)  # (#824; it names the file by "mods/x.jar", or by its whole path)
each_said = pytest.mark.parametrize("said", SAID)


def _asked(tmp_path, said: str, managed=("bad-1.0.jar",), names=("bad-1.0.jar", "good.jar"), path=None):
    """What the Dashboard says of it, and what a press of Remove goes by."""
    mods = tmp_path / "mods"
    mods.mkdir(exist_ok=True)
    for name in names:
        (mods / name).write_bytes(b"\0" * 100)
    lines = said.replace("{path}", str(path or mods / names[0])).split("\n")
    ours = [SimpleNamespace(filename=f, name="Bad Mod") for f in managed]
    return (explain.explain(lines, tmp_path, ours, since=0.0, kind="start"), explain.over_a_mod(lines, tmp_path, ours, 0.0),
            explain.over_which_mods(lines, tmp_path, ours))


@each_said
@pytest.mark.parametrize("own", [False, True], ids=["from the list", "a file of your own"])
def test_the_mod_whose_file_is_damaged_is_named(tmp_path, said, own):
    problem, surely, over = _asked(tmp_path, SAID[said][0], managed=() if own else ("bad-1.0.jar",))
    name, label = ("bad-1.0", "Switch bad-1.0 off") if own else ("Bad Mod", "Remove Bad Mod")
    assert problem["cause"] == "mod" and problem["title"] == f"{name} stopped the server"
    assert problem["words"].startswith(f"{name}: its file is damaged. Removing it (or switching it off) usually gets the server going")
    assert "bad-1.0.jar" in problem["evidence"] and "\n" not in problem["evidence"]
    assert [(a["kind"], a["filename"], a["label"]) for a in problem["actions"]] == [("disable-jar" if own else "remove-mod", "bad-1.0.jar", label)]
    assert surely and over == {"bad-1.0.jar"}   # (so Remove takes it off for good)


@each_said
@pytest.mark.parametrize("name", ["[26.3] My Mod (Fabric) v1.0+b.jar", "it's.jar.2.jar"])
@pytest.mark.parametrize("folder", ["E:\\my servers.jar\\[a]\\server\\mods\\", "/home/me/my servers.jar/[a]/server/mods/"], ids=["windows", "linux"])
def test_whatever_the_file_and_its_folder_are_called(tmp_path, said, folder, name):
    problem, _, over = _asked(tmp_path, SAID[said][0], managed=(), names=(name,), path=folder + name)
    assert "its file is damaged" in problem["words"] and [a["filename"] for a in problem["actions"]] == [name] and over == {name}


def test_newer_neoforge_names_it_by_mods_and_its_name(tmp_path):
    problem, surely, over = _asked(tmp_path, SAID["NeoForge 26.1.2.130, cut short"][0], path="mods/bad-1.0.jar")
    assert problem["title"] == "Bad Mod stopped the server" and "its file is damaged" in problem["words"] and surely and over == {"bad-1.0.jar"}


def test_two_damaged_files_are_both_named(tmp_path):
    more = "\n\t- File {path} is not a valid mod file".replace("{path}", str(tmp_path / "mods" / "good.jar"))
    problem, _, over = _asked(tmp_path, NEOFORGE + more)
    assert problem["title"] == "These mods look to blame: Bad Mod, good" and over == {"bad-1.0.jar", "good.jar"}


@pytest.mark.parametrize("said, words", [
    (NEOFORGE.replace("java.util.zip.ZipException: invalid block type", "java.lang.IllegalStateException: no version"), "Bad Mod: it failed to load."),
    (NOT_VALID + "\n[22:32:13] [main/INFO]: x\njava.util.zip.ZipException: zip END header not found", "Bad Mod: it failed to load."),
    (SAID["Fabric, cut short"][0].replace("java.util.zip.ZipException: zip END header not found", "java.nio.file.AccessDeniedException: x"), None),
], ids=["NeoForge, for another reason", "a message after it", "a file that may not be read"])
def test_a_file_is_only_called_damaged_when_the_loader_said_so(tmp_path, said, words):
    problem, _, _ = _asked(tmp_path, said)
    assert problem is None if words is None else problem["words"].startswith(words), problem


def test_a_file_thats_no_mod_of_this_server_isnt_blamed(tmp_path):
    problem, surely, over = _asked(tmp_path, SAID["NeoForge, cut short"][0], path=tmp_path / "libraries" / "fml.jar")
    assert problem is None and not surely and not over


def test_a_damaged_file_that_another_mod_got_over_isnt_what_stopped_it(tmp_path):
    """Good reads a file of its own, and says that it can't; the start fails over Bad Mod."""
    (tmp_path / "mods").mkdir()
    got_over = f"[12:00:01] [main/WARN]: (good) Error analyzing [{tmp_path / 'mods' / 'good.jar'}]: java.util.zip.ZipException: x\n[12:00:01] [main/INFO]: x\n"
    problem, _, over = _asked(tmp_path, got_over + SAID["Fabric, its fabric.mod.json"][0])
    assert problem["actions"][0]["filename"] == "bad-1.0.jar" and over == {"bad-1.0.jar"}


def test_an_odd_console_doesnt_take_long():
    """The patterns are tried on all that Minecraft said: a long line or a long console mustn't hold up the Dashboard."""
    odd = ["File " * 3000, "File " + "x.jar/" * 3000 + "y is not a valid mod file", "File " * 1500 + "a.jar is not a valid mod file z",
           *["Error analyzing [/mods/a.jar]: java.io.IOException: x"] * 1000, *["\tat x.y.Z(Z.java:1)"] * 2000, "java.util.zip.ZipException: x"]
    started = time.perf_counter()
    for pattern, _, reason in diagnose.RULES[:2]:
        assert reason in ("its file is damaged", "it failed to load")
        list(pattern.finditer("\n".join(odd)))
    assert time.perf_counter() - started < 30   # (about a second; the first try of these patterns took more than a minute)


# The fake server, but it reads its mods first, as a loader does: one that's damaged stops it, with the words in refuse.txt.
REFUSING = textwrap.dedent("""\
    import pathlib, sys, zipfile
    code, said = pathlib.Path("refuse.txt").read_text().split("|", 1) if pathlib.Path("refuse.txt").exists() else ("", "")
    for jar in sorted(pathlib.Path("mods").glob("*.jar")) if code else []:
        if not zipfile.is_zipfile(jar):
            print(said.replace("{path}", str(jar.resolve())), flush=True)
            sys.exit(int(code))
""") + conftest.FAKE_SERVER


@AUTO
@each_said
def test_it_stays_until_remove_is_pressed_and_is_gone_for_good_then(server, said, auto):  # noqa: F811
    """Also when Minecraft ends with 0, as if all were well (NeoForge)."""
    s = server
    words, code = SAID[said]
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    (s.d.m.server_dir / "fake_server.py").write_text(REFUSING)
    (s.d.m.server_dir / "refuse.txt").write_text(f"{code}|{words}")
    bad = s.d.m.server_dir / "mods" / "badmod-1.0.jar"
    bad.write_bytes(bad.read_bytes()[:-30])
    for _ in range(2):   # (pressing Start again doesn't take it off)
        now = s.start()
        assert now["state"] == "stopped" and bad.exists(), now
        assert now["problem"]["title"] == "Bad Mod stopped the server" and "Bad Mod: its file is damaged." in now["problem"]["words"]
    s.press_remove(now["problem"], "Bad Mod")
    now = s.start()
    assert now["state"] == "running" and now["problem"] is None and not bad.exists(), now
    assert not {x for x in s.jars() if x.startswith("badmod")} and s.d.m.lock.blamed == s.d.m.lock.needed == []
    assert auto or s.jars() == REST
