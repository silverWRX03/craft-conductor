"""Programs the standalone download starts don't get the temporary folder it unpacked itself into (#580): a launcher
that had loaded a DLL from there kept it from being deleted, and closing the app ended in a "Warning" window."""
import ast
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import pytest

from craft_conductor import cli, desktop, join, joinui, launchers, opener, remoteinstall, rollback, selfupdate, tunnel, uninstall


@pytest.fixture
def standalone(tmp_path, monkeypatch):
    """This process as if it were the standalone download, with a stand-in for Windows' DLL folder."""
    bundle = tmp_path / "_MEI123452"
    bundle.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(desktop, "WINDOWS", True, raising=False)
    now = {"folder": str(bundle), "changes": []}

    def set_folder(folder):
        now["folder"] = folder or ""
        now["changes"].append(now["folder"])
    monkeypatch.setattr(desktop, "_dll_folder", lambda: now["folder"], raising=False)
    monkeypatch.setattr(desktop, "_set_dll_folder", set_folder, raising=False)
    now["bundle"] = str(bundle)
    return now


def test_whatever_can_stay_open_is_started_without_the_dll_folder(standalone, tmp_path, monkeypatch):
    started = []

    def popen(cmd, **kw):
        started.append((cmd[0], standalone["folder"]))
    monkeypatch.setattr(subprocess, "Popen", popen)
    # Prism Launcher, the Minecraft Launcher, and playit.gg's installer
    monkeypatch.setattr(launchers, "prism_command", lambda *a: [["prism"]])
    assert launchers.open_prism("alpha", "")
    if os.name == "nt":
        assert join.Joiner.open_launcher(None)
    tunnel.open_installer(tmp_path / "playit.msi", check=lambda p: None, popen=popen)
    # Files and folders (Explorer, Finder, the file manager)
    assert opener._spawn(["files"])
    if os.name == "nt":
        monkeypatch.setattr(os, "startfile", lambda p: started.append(("startfile", standalone["folder"])))
        assert opener.open_path(tmp_path)
    # The SSH window of "install on another computer", and what deletes the program once Craft Conductor has closed
    monkeypatch.setattr(remoteinstall, "_ssh_exe", lambda: "ssh")
    monkeypatch.setattr(remoteinstall.shutil, "which", lambda name: name)
    if sys.platform != "darwin":
        remoteinstall.launch("192.168.1.50", "minecraft", 22, popen=popen)
    assert uninstall.SystemRunner().run(["helper"], detached=True) == 0
    assert len(started) == {"nt": 7}.get(os.name, 4 if sys.platform == "darwin" else 5)
    assert all(folder == "" for _, folder in started), started
    assert standalone["folder"] == standalone["bundle"]   # (back, for Craft Conductor's own libraries)


def test_every_program_left_running_is_started_outside_the_bundle():
    """In every file: a start that's made to go on without Craft Conductor. The one exception is Craft Conductor
    itself (rollback.py: the update's guard, and the version it puts back), which sets a folder of its own."""
    found, wrong = set(), []
    for path in sorted(Path(desktop.__file__).parent.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        inside = {id(n) for w in ast.walk(tree) if isinstance(w, ast.With)
                  and any("outside_bundle" in ast.unparse(i.context_expr) for i in w.items) for n in ast.walk(w)}
        for f in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            if not re.search(r"start_new_session|CREATE_NEW_|DETACHED_PROCESS", ast.get_source_segment(source, f)):
                continue
            for call in (n for n in ast.walk(f) if isinstance(n, ast.Call)):
                if ast.unparse(call.func).lower().split(".")[-1] == "popen":
                    found.add((path.name, f.name))
                    # (macOS: osascript only hands the command to Terminal, and ends)
                    if path.name != "rollback.py" and id(call) not in inside and "osascript" not in ast.unparse(call):
                        wrong.append(f"{path.name}:{call.lineno}")
    assert {("remoteinstall.py", "launch"), ("uninstall.py", "run"), ("rollback.py", "spawn_guard"), ("rollback.py", "_revert")} <= found
    assert wrong == []


def test_the_dll_folder_comes_back_when_the_program_isnt_there(standalone, monkeypatch):
    def missing(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(subprocess, "Popen", missing)
    assert opener._spawn(["nothing-here"]) is False
    assert standalone["changes"] == ["", standalone["bundle"]]


def test_two_programs_started_at_the_same_time(standalone):
    """The second to start mustn't take "none" for the folder to put back, nor the first to finish put it back
    while the second is still starting."""
    first_in, second_in, first_out = threading.Event(), threading.Event(), threading.Event()
    seen = []

    def first():
        with desktop.outside_bundle():
            first_in.set()
            assert second_in.wait(10)
        first_out.set()

    def second():
        assert first_in.wait(10)
        with desktop.outside_bundle():
            second_in.set()
            assert first_out.wait(10)
            seen.append(standalone["folder"])
    threads = [threading.Thread(target=f) for f in (first, second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert seen == [""] and standalone["changes"] == ["", standalone["bundle"]]


def test_run_from_source_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "_dll_folder", lambda: pytest.fail("asked"))
    monkeypatch.setattr(desktop, "_set_dll_folder", lambda folder: pytest.fail("changed"))
    monkeypatch.setenv("LD_LIBRARY_PATH", str(tmp_path / "_MEIx"))
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/lib")
    before = dict(os.environ)
    with desktop.outside_bundle():
        desktop.leave_bundle()
    assert dict(os.environ) == before


def start(monkeypatch):
    """Craft Conductor's main(), as far as its first steps."""
    monkeypatch.setattr(rollback, "run_guard_from_env", lambda: 0)
    assert cli.main([]) == 0


@pytest.mark.parametrize("now, before, given", [
    ("{b}", None, None),                                             # (nothing was set)
    (os.pathsep.join(["{b}", "/opt/lib"]), "/opt/lib", "/opt/lib"),   # (the person's own comes back)
    (os.pathsep.join(["{b}", "{old}", "/opt/lib"]), os.pathsep.join(["{old}", "/opt/lib"]), "/opt/lib"),  # (updated)
    (os.pathsep.join(["{b}", "{old}"]), "{old}", None),
])
def test_on_linux_the_library_folder_is_the_persons_own_again(standalone, monkeypatch, now, before, given):
    """PyInstaller's starter puts its folder first in LD_LIBRARY_PATH: Java, the browser or the file manager then
    loaded Craft Conductor's copies of the libraries. From the start on, whatever is run gets the person's own
    (also what's started with no environment of its own: webbrowser, tailscale, xdg-mime), and so does the new
    copy after an update."""
    names = {"b": standalone["bundle"], "old": str(Path(standalone["bundle"]).with_name("_MEIold9Zz"))}
    monkeypatch.setenv("LD_LIBRARY_PATH", now.format(**names))
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", (before or "").format(**names))
    if before is None:
        monkeypatch.delenv("LD_LIBRARY_PATH_ORIG")
    start(monkeypatch)
    for env in (os.environ, desktop.child_env(), selfupdate.restart_env()):
        assert env.get("LD_LIBRARY_PATH") == given and "LD_LIBRARY_PATH_ORIG" not in env


def test_only_the_download_s_own_folder_leaves_path(standalone, monkeypatch, tmp_path):
    keep = [str(tmp_path / "tools"), "", str(tmp_path / "my_MEI_tools"), str(tmp_path / "MEI1")]
    monkeypatch.setenv("PATH", os.pathsep.join([standalone["bundle"], *keep, str(Path(standalone["bundle"]) / "bin")]))
    start(monkeypatch)
    assert os.environ["PATH"] == os.pathsep.join(keep)


# ------------------------------------------------------------------ the browser
@pytest.fixture
def browsers(monkeypatch):
    """webbrowser with only the browsers a test names: never this computer's own."""
    def only(name, instance):
        monkeypatch.setattr(webbrowser, "_browsers", {name: [None, instance]})
        monkeypatch.setattr(webbrowser, "_tryorder", [name])
    monkeypatch.setattr(os, "startfile", lambda *a: pytest.fail("a real browser"), raising=False)
    return only


class Browser:
    def __init__(self, standalone, there=True):
        self.standalone, self.there, self.opened = standalone, there, []

    def open(self, url, new=0, autoraise=True):
        self.opened.append((url, self.standalone["folder"]))
        return self.there


@pytest.mark.parametrize("there", [True, False])
def test_the_browser_is_started_without_the_dll_folder(standalone, browsers, tmp_path, monkeypatch, there):
    """A browser that wasn't open yet starts from Craft Conductor and stays open after it, like a launcher."""
    browser = Browser(standalone, there)
    browsers("stand-in", browser)
    ui = joinui.JoinUI(None, mc_dir=tmp_path)
    monkeypatch.setattr(joinui, "hand_over", lambda mc, invite: False)
    monkeypatch.setattr(joinui.JoinUI, "start", lambda self: "http://127.0.0.1:1/x")
    monkeypatch.setattr(joinui.JoinUI, "wait", lambda self: None)
    monkeypatch.setattr(joinui.JoinUI, "stop", lambda self: None)
    assert ui.open_browser("http://127.0.0.1:1/a") is there
    assert joinui.run(None, mc_dir=tmp_path) == (1 if there else None)   # (None: no browser)
    assert browser.opened == [("http://127.0.0.1:1/a", ""), ("http://127.0.0.1:1/x", "")]
    assert standalone["folder"] == standalone["bundle"]


@pytest.mark.skipif(os.name != "nt", reason="Windows' default browser")
def test_windows_default_browser_is_started_without_the_dll_folder(standalone, browsers, monkeypatch):
    browsers("windows-default", webbrowser.WindowsDefault())
    seen = []
    monkeypatch.setattr(os, "startfile", lambda url: seen.append((url, standalone["folder"])))
    assert opener.open_url("http://localhost:1/") is True and seen == [("http://localhost:1/", "")]


def test_every_page_is_opened_in_the_one_place():
    """Not webbrowser.open: the browser it starts would get the download's folder."""
    src = Path(opener.__file__).parent
    left = [f.name for f in src.rglob("*.py") if "webbrowser." in f.read_text(encoding="utf-8")]
    assert left == ["opener.py"]


# ------------------------------------------------------------------ real programs
CHILD = """import json, os, sys
folder = ""
if os.name == "nt":
    import ctypes
    text = ctypes.create_unicode_buffer(32768)
    ctypes.WinDLL("kernel32").GetDllDirectoryW(len(text), text)
    folder = text.value
with open(sys.argv[1] + ".part", "w", encoding="utf-8") as f:
    json.dump({"dll": folder, "ld": os.environ.get("LD_LIBRARY_PATH"), "more": sys.argv[2:]}, f)
os.replace(sys.argv[1] + ".part", sys.argv[1])"""


@pytest.fixture
def real(tmp_path, monkeypatch):
    """This process gets the folder as the download's starter gives it one: Windows' DLL folder, for real, and
    LD_LIBRARY_PATH. ``child()`` is what a program without a window started by ``start(command)`` saw."""
    bundle = tmp_path / "_MEI123452"
    bundle.mkdir()
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    python = Path(sys.executable).with_name("pythonw.exe") if os.name == "nt" else Path(sys.executable)

    def child(name, start):
        out = tmp_path / name
        start([python.as_posix(), script.as_posix(), out.as_posix()])
        deadline = time.monotonic() + 60
        while not out.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        return json.loads(out.read_text(encoding="utf-8"))
    monkeypatch.setenv("LD_LIBRARY_PATH", os.pathsep.join([str(bundle), "/opt/lib"]))
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/lib")
    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32")
        text = ctypes.create_unicode_buffer(32768)
        before = text.value if kernel32.GetDllDirectoryW(len(text), text) else None
        kernel32.SetDllDirectoryW(ctypes.c_wchar_p(str(bundle)))
    yield str(bundle), child
    if os.name == "nt":
        text = ctypes.create_unicode_buffer(32768)
        now = text.value if kernel32.GetDllDirectoryW(len(text), text) else ""
        kernel32.SetDllDirectoryW(ctypes.c_wchar_p(before))
        assert now == str(bundle)   # (put back after each start)


def test_a_real_program_doesnt_get_the_folder(real, browsers, monkeypatch):
    bundle, child = real

    def browse(cmd):   # (a stand-in named by BROWSER: it's the first choice, and it gets the page's address)
        monkeypatch.setenv("BROWSER", " ".join([*cmd, "%s"]))
        monkeypatch.setattr(webbrowser, "_browsers", {})
        monkeypatch.setattr(webbrowser, "_tryorder", None)
        webbrowser.register_standard_browsers()
        monkeypatch.setattr(webbrowser, "_tryorder", webbrowser._tryorder[:1])   # (never a real one after it)
        assert joinui.JoinUI(None, mc_dir=Path(cmd[-1]).parent).open_browser("http://localhost:1/a") is True
    inherited = {"dll": bundle if os.name == "nt" else "", "ld": os.environ["LD_LIBRARY_PATH"], "more": []}
    assert child("source", opener._spawn) == inherited   # (from source nothing is changed)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", bundle, raising=False)
    start(monkeypatch)
    assert child("folder", opener._spawn) == {"dll": "", "ld": "/opt/lib", "more": []}
    assert child("browser", browse) == {"dll": "", "ld": "/opt/lib", "more": ["http://localhost:1/a"]}
