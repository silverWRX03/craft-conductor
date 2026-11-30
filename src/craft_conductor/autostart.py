"""Start Craft Conductor when this account signs in to Windows (the Schedule page's "Start Craft
Conductor with Windows", roadmap 45): a server's hours only start and stop it while Craft Conductor
runs. It's this account's own list of programs to run at sign-in (the registry's
``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``), so it needs no administrator, and it
starts without opening a browser tab. Only the Windows download (not ``python -m``); on Linux
Craft Conductor runs as a service already, and elsewhere it isn't offered.
"""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Craft Conductor"


def _winreg():
    import winreg
    return winreg


def supported() -> bool:
    from . import selfupdate
    return os.name == "nt" and selfupdate.frozen()


def command() -> str:
    """What Windows runs at sign-in: this program, its control panel without a browser tab."""
    return f'"{sys.executable}" start --no-browser'


def enabled() -> bool:
    if not supported():
        return False
    reg = _winreg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = reg.QueryValueEx(key, NAME)
    except OSError:
        return False
    return str(value).strip() == command()


def set_enabled(on: bool) -> bool:
    """Add or remove it; True when it's on afterwards."""
    if not supported():
        raise RuntimeError("starting with Windows is only for the Windows download of Craft Conductor")
    reg = _winreg()
    with reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            reg.SetValueEx(key, NAME, 0, reg.REG_SZ, command())
            log.info("Craft Conductor starts when you sign in to Windows")
        else:
            try:
                reg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
            log.info("Craft Conductor no longer starts when you sign in to Windows")
    return enabled()
