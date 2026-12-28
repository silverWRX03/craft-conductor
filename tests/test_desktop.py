"""Running without a command window: nothing to set up off Windows, and Quit in the web UI."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from craft_conductor import desktop, tunnel

from test_hub import login
from test_web import wait_for


def test_nothing_to_set_up_with_a_console(capsys):
    before = sys.stdout
    desktop.setup()
    assert sys.stdout is before and not desktop.windowless()
    assert desktop.NO_WINDOW == ({"creationflags": 0x08000000} if os.name == "nt" else {})
    desktop.show_error("boom")
    assert "boom" in capsys.readouterr().err


def test_quit_from_the_web_ui(hub_env):
    hub, c = hub_env
    login(c)
    assert c.post("/api/hub/quit")[0] == 200
    wait_for(lambda: hub.stop_requested.is_set(), timeout=5)


def test_icon_is_served(hub_env):
    hub, c = hub_env
    status, body, headers = c.get("/icon.png")
    assert status == 200 and headers["Content-Type"] == "image/png" and body[:8] == b"\x89PNG\r\n\x1a\n"


# ------------------------------------------------------------------ typed in a command window (#809)
@pytest.mark.parametrize("typed, one, asks", [
    ([], False, False), (["start"], False, False), (["--web-port", "8765", "start"], False, False), (["join", "x"], False, False), (["run"], False, False),
    (["--version"], True, False), (["backup"], True, False), (["web-password", "--reset"], True, False),
    (["firewall", "list"], True, False), (["firewall", "remove"], True, True), (["firewall", "remove", "-y"], True, False),
    (["web-password", "--set"], True, True), (["web-password", "--pin"], True, True), (["setup"], True, True)])
def test_which_commands_belong_to_a_command_window(typed, one, asks):
    assert (desktop._one_command(typed), desktop._one_command(typed) and desktop._asks(typed)) == (one, asks)


@pytest.mark.skipif(os.name != "nt", reason="Windows' command windows")
def test_the_standalone_download_finds_the_window_it_was_typed_in(monkeypatch):
    """Its starter has no window: the one of the program that started the starter is meant."""
    import ctypes
    from unittest.mock import MagicMock
    windll = MagicMock()
    windll.kernel32.AttachConsole.side_effect = lambda pid: pid == 100  # (cmd.exe)
    monkeypatch.setattr(ctypes, "windll", windll)
    monkeypatch.setattr(desktop, "bundled", lambda: True)
    monkeypatch.setattr(desktop, "_programs", lambda: [("cmd.exe", 100, 1), ("craft-conductor.exe", os.getppid(), 100)])
    monkeypatch.setattr(sys, "argv", ["craft-conductor.exe", "--version"])
    assert desktop._command_window()
    monkeypatch.setattr(sys, "argv", ["craft-conductor.exe", "start"])
    assert not desktop._command_window()  # (closing the window would close Craft Conductor)
    monkeypatch.setattr(desktop, "_programs", lambda: [("explorer.exe", 7, 1), ("craft-conductor.exe", os.getppid(), 7)])
    monkeypatch.setattr(sys, "argv", ["craft-conductor.exe", "--version"])
    assert not desktop._command_window()
    assert not windll.kernel32.AllocConsole.called


# ------------------------------------------------------------------ which programs run (#629)
@pytest.mark.skipif(os.name != "nt", reason="Windows' list of programs")
def test_the_running_programs_come_from_windows_itself(monkeypatch):
    def start(self, args, *a, **k):
        raise AssertionError(f"started {args}")
    monkeypatch.setattr(subprocess.Popen, "__init__", start)
    names = desktop.running_programs()
    assert os.path.basename(sys.executable).lower() in names
    assert all(x == x.lower() for x in names) and len(names) > 5
    assert tunnel.agent_running() in (True, False)


@pytest.mark.skipif(os.name != "nt", reason="Windows' list of programs")
@pytest.mark.parametrize("fails", ["the list", "half-way"])
def test_a_list_windows_doesnt_give_whole_cant_be_told(fails, monkeypatch):
    import ctypes
    from unittest.mock import MagicMock
    kernel32 = MagicMock()
    kernel32.CreateToolhelp32Snapshot.return_value = ctypes.c_void_p(-1).value if fails == "the list" else 5
    kernel32.Process32FirstW.return_value, kernel32.Process32NextW.return_value = 1, 0
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: kernel32)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5)  # (access denied: not the end of the list)
    assert desktop.running_programs() is None and tunnel.agent_running() is None
    assert kernel32.CloseHandle.call_count == (0 if fails == "the list" else 2)


@pytest.mark.skipif(os.name == "nt", reason="the other systems")
def test_other_systems_have_no_such_list():
    assert desktop.running_programs() is None


def test_tasklist_is_never_started():
    """It takes seconds to a minute on a busy computer (#629): desktop.running_programs() has the names at once."""
    source = Path(desktop.__file__).parent
    asks = [p.name for p in source.rglob("*.py") if re.search(r"""["']tasklist(\.exe)?["' ]""", p.read_text(encoding="utf-8"), re.I)]
    assert set(asks) == set()
