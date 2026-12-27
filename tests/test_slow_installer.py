"""A loader's installer that takes long: one that's getting on goes on, one that stands still is stopped (#383, #789)."""

import subprocess
import sys

import pytest

from craft_conductor.loaders import base

# What the stand-ins do for 7 seconds (each works a little every tenth of one), or for a minute.
GROWS = """f = open("libraries.part", "wb", buffering=0)
for _ in range(70):
    f.write(b"x" * 100); time.sleep(0.1)"""  # (one file, open all the time, as a download is)
MORE_FILES = """for i in range(70):
    pathlib.Path(f"lib{i}.jar").touch(); time.sleep(0.1)"""
SAYS = """for i in range(70):
    print("Patching", i, file=sys.stderr if i % 2 else sys.stdout, flush=True); time.sleep(0.1)"""
STANDS_STILL = """pathlib.Path("half.jar").write_bytes(b"x" * 100); print("Downloading", flush=True); time.sleep(60)"""


@pytest.fixture
def install(tmp_path, monkeypatch):
    (tmp_path / "server").mkdir()
    jar = tmp_path / "server" / "neoforge-installer.jar"
    jar.write_bytes(b"jar")
    popen, started = subprocess.Popen, []
    for name, seconds in (("SECONDS", 3), ("STILL", 3), ("MOST", 60), ("LOOK", 0.2)):
        monkeypatch.setattr(base, f"INSTALLER_{name}", seconds, raising=False)

    def run(does):
        def start(cmd, **kw):
            assert cmd == ["java", "-jar", str(jar), "--installServer"]
            started.append(popen([sys.executable, "-c", "import pathlib, sys, time\n" + does], **kw))
            return started[-1]
        monkeypatch.setattr(base.subprocess, "Popen", start)
        try:
            base.run_installer("java", jar, ["--installServer"], cwd=jar.parent)
        finally:
            assert started[0].poll() is not None  # (nothing is left running)
        assert not jar.exists()
    return run


@pytest.mark.parametrize("does", [GROWS, MORE_FILES, SAYS], ids=["a file grows", "more files", "it says something"])
def test_one_that_gets_on_goes_on(install, does):
    install(does)


def test_one_that_stands_still_is_stopped(install):
    """#383: Quilt's installer sat on a stalled download for 27 minutes and setup waited with it."""
    with pytest.raises(base.LoaderError, match="the neoforge-installer.jar installer got no further for .* so it was stopped: try again$"):
        install(STANDS_STILL)


def test_a_quiet_step_may_take_as_long_as_before(install, monkeypatch):
    monkeypatch.setattr(base, "INSTALLER_STILL", 1, raising=False)
    monkeypatch.setattr(base, "INSTALLER_SECONDS", 30)
    install("time.sleep(4)")


def test_not_for_ever(install, monkeypatch):
    monkeypatch.setattr(base, "INSTALLER_MOST", 5, raising=False)
    with pytest.raises(base.LoaderError, match="was still going after .* hours, so it was stopped: try again with a faster"):
        install(GROWS)


def test_the_limits():
    assert base.INSTALLER_SECONDS == 20 * 60 and base.INSTALLER_STILL == 10 * 60 and base.INSTALLER_MOST == 6 * 3600


def test_what_it_said_when_it_fails(install):
    with pytest.raises(base.LoaderError, match=r"installer neoforge-installer.jar failed \(exit 3\):\nCaf. out\nand err$"):
        install('sys.stdout.buffer.write(b"Caf\\xe9 out\\n"); sys.stdout.flush(); print("and err", file=sys.stderr); sys.exit(3)')
