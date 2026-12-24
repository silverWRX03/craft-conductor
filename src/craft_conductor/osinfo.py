"""Which system and processor this computer has: what ``platform.system()``, ``machine()`` and ``platform()`` say.

On Windows those ask WMI, on a thread of Python's own that they stop waiting for when it's slow. In Python 3.12.0 to
3.12.7 that thread then writes to memory that's gone, and the whole program ends (0xC0000005; python/cpython#125315),
and when WMI doesn't answer, they run ``ver`` in a command window. So on Windows, Windows is asked directly (#628).
"""

from __future__ import annotations

import os
import platform
import sys

# Windows' own numbers for a processor (IMAGE_FILE_MACHINE_...), by the names Python gives them
MACHINES = {0x8664: "AMD64", 0xAA64: "ARM64", 0x014C: "x86", 0x01C4: "ARM"}
# Its releases: (the first build, the name on a computer, the name on a server), newest first
RELEASES = ((26100, "11", "2025Server"), (22000, "11", "2022Server"), (20348, "10", "2022Server"), (17763, "10", "2019Server"),
            (0, "10", "2016Server"))


def system() -> str:
    """"Windows", "Darwin", "Linux"..."""
    return "Windows" if os.name == "nt" else platform.system()


def machine() -> str:
    """The computer's processor ("AMD64", "ARM64", "x86_64", "aarch64"...): on Windows its own, also when this Python is
    one for another kind (an x64 one on ARM)."""
    if os.name != "nt":
        return platform.machine()
    return _native() or os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or ""


def _native() -> str:
    import ctypes
    from ctypes import wintypes
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ask = kernel32.IsWow64Process2  # (Windows 10 and newer)
        ask.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.USHORT), ctypes.POINTER(wintypes.USHORT)]
        ask.restype = wintypes.BOOL
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        process, native = wintypes.USHORT(), wintypes.USHORT()
        if ask(kernel32.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(native)):
            return MACHINES.get(native.value, "")
    except (OSError, AttributeError):
        pass
    return ""


def description() -> str:
    """The system in one line, for a report ("Windows-11-10.0.22631-SP0")."""
    if os.name != "nt":
        return platform.platform()
    v = sys.getwindowsversion()
    major, minor, build = max(v[:3], v.platform_version)  # (each can be the older one: see Python's documentation)
    server = v.product_type == 3  # (VER_NT_SERVER)
    if (major, minor) == (10, 0):
        release = next(on_server if server else name for first, name, on_server in RELEASES if build >= first)
    else:
        release = f"{major}.{minor}"
    return f"Windows-{release}-{major}.{minor}.{build}-SP{v.service_pack_major}"
