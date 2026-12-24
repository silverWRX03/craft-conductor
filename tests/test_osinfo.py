"""On Windows, Craft Conductor asks Windows itself for the system and the processor, never Python's ``platform``:
in Python 3.12.0 to 3.12.7 that could end the whole program, and it can open a command window (#628)."""

import ast
import json
import os
import platform
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

import craft_conductor
from craft_conductor import cloud, cloudflare, doctor, java, osinfo, selfupdate, tunnel, uninstall

SOURCE = Path(craft_conductor.__file__).parent
ASKS_WINDOWS = {"system", "machine", "uname", "platform", "release", "version", "win32_ver", "win32_edition", "node",
                "processor", "architecture"}


def asked(tree):
    """The names from Python's ``platform`` that a source file uses."""
    names = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name == "platform"}
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in names:
            yield n.attr
        elif isinstance(n, ast.ImportFrom) and n.module == "platform" and not n.level:
            yield from (a.name for a in n.names)


def test_only_osinfo_asks_python_for_the_system():
    found = {f.relative_to(SOURCE).as_posix(): sorted(set(asked(ast.parse(f.read_text(encoding="utf-8")))) & ASKS_WINDOWS)
             for f in SOURCE.rglob("*.py")}
    assert {f: names for f, names in found.items() if names} == {"osinfo.py": ["machine", "platform", "system"]}


@pytest.fixture
def no_platform(monkeypatch):
    def never(*a, **kw):
        raise AssertionError("Python's platform was asked")
    for name in ASKS_WINDOWS:
        monkeypatch.setattr(platform, name, never)


@pytest.mark.skipif(os.name != "nt", reason="asks Windows")
def test_on_windows_python_is_never_asked(no_platform, tmp_path):
    assert java.host_platform()[0] == "windows"
    assert selfupdate.asset_name(friend=False).startswith("craft-conductor-windows-")
    assert uninstall._system() == "windows"
    assert cloud.asset_name() and cloudflare.asset_name()
    name = f"playit-windows-{'x86' if osinfo.machine() == 'x86' else 'x86_64'}-signed.msi"
    with pytest.raises(tunnel.AgentError, match=name):
        tunnel.installer_asset({"tag_name": "v1.0.0", "assets": []})
    m = SimpleNamespace(config=SimpleNamespace(root=tmp_path), server_dir=tmp_path,
                        lock=SimpleNamespace(minecraft="1.21.1", loader="fabric", loader_version="0.16", java_major=21, mods=[]))
    with zipfile.ZipFile(BytesIO(doctor.report_zip(m, [], None))) as z:
        said = json.loads(z.read("system.json"))
    assert said["os"].startswith("Windows-") and said["machine"] == osinfo.machine()


@pytest.mark.skipif(os.name != "nt", reason="asks Windows")
def test_windows_says_what_its_variables_say():
    assert osinfo.system() == "Windows"
    assert osinfo.machine().upper() == (os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ["PROCESSOR_ARCHITECTURE"]).upper()
    assert f"-10.0.{sys.getwindowsversion().build}-SP" in osinfo.description()


def on_windows(monkeypatch, native="", **env):
    monkeypatch.setattr(osinfo, "os", SimpleNamespace(name="nt", environ=env))
    monkeypatch.setattr(osinfo, "_native", lambda: native)


@pytest.mark.parametrize("native, env, machine, java_arch", [
    ("ARM64", {"PROCESSOR_ARCHITECTURE": "AMD64"}, "ARM64", "aarch64"),  # (an x64 Python on an ARM computer)
    ("AMD64", {"PROCESSOR_ARCHITECTURE": "x86"}, "AMD64", "x64"),
    ("", {"PROCESSOR_ARCHITEW6432": "AMD64", "PROCESSOR_ARCHITECTURE": "x86"}, "AMD64", "x64"),  # (before Windows 10)
    ("", {"PROCESSOR_ARCHITECTURE": "ARM64"}, "ARM64", "aarch64"),
])
def test_the_processor_on_each_windows(monkeypatch, no_platform, native, env, machine, java_arch):
    on_windows(monkeypatch, native, **env)
    assert osinfo.machine() == machine
    assert java.host_platform() == ("windows", java_arch)
    # The one download there is for Windows, which runs on ARM too (#637).
    assert selfupdate.asset_name(friend=False) == "craft-conductor-windows-x64.exe"
    assert selfupdate.asset_name(friend=True) == "craft-conductor-join-windows-x64.exe"


@pytest.mark.parametrize("version, kind, said", [
    ((10, 0, 22631), 1, "Windows-11-10.0.22631-SP0"),
    ((10, 0, 19045), 1, "Windows-10-10.0.19045-SP0"),
    ((10, 0, 20348), 3, "Windows-2022Server-10.0.20348-SP0"),
    ((6, 3, 9600), 1, "Windows-6.3-6.3.9600-SP0"),
])
def test_the_line_in_a_report(monkeypatch, no_platform, version, kind, said):
    class Version(tuple):
        platform_version, product_type, service_pack_major = (version[0], version[1], version[2] - 10), kind, 0
    on_windows(monkeypatch)
    monkeypatch.setattr(osinfo, "sys", SimpleNamespace(getwindowsversion=lambda: Version(version)))
    assert osinfo.description() == said


def test_elsewhere_python_is_asked(monkeypatch):
    monkeypatch.setattr(osinfo, "os", SimpleNamespace(name="posix", environ={}))
    for name, value in (("system", "Darwin"), ("machine", "arm64"), ("platform", "macOS-15.1-arm64-arm-64bit")):
        monkeypatch.setattr(platform, name, lambda value=value: value)
    assert (osinfo.system(), osinfo.machine(), osinfo.description()) == ("Darwin", "arm64", "macOS-15.1-arm64-arm-64bit")
    assert selfupdate.asset_name(friend=False) == "craft-conductor-macos-arm64"
