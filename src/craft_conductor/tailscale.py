"""Tailscale, for reaching the control panel from a phone over trusted HTTPS.

Phones only install web apps and deliver their notifications for pages with a real certificate.
``tailscale serve`` gives this computer one, at ``https://<computer>.<tailnet>.ts.net``, reachable
only from your own devices signed in to the same Tailscale account (it isn't on the internet). It
passes requests on to the control panel on this computer, through a door of the control panel's
that only Tailscale uses (tunnels.py), so they're treated as coming from another device (they need
the strong password or a paired phone, as always). Funnel puts that address on the internet for
anyone: only when the owner accepted that risk ([web] accept_risks "tailscale-funnel").
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

URL = re.compile(r"https://login\.tailscale\.com/\S+")


def exe() -> str | None:
    return shutil.which("tailscale") or next((p for p in (r"C:\Program Files\Tailscale\tailscale.exe",
                                                          "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
                                               if os.path.exists(p)), None)


def _argv(args: list[str]) -> list[str] | None:
    path = exe()
    return [path, *args] if path else None


def _run(args: list[str], timeout: float = 8) -> subprocess.CompletedProcess | None:
    from .desktop import NO_WINDOW
    argv = _argv(args)
    if not argv:
        return None
    try:
        # (its answers are UTF-8, whatever this computer uses: they name people and devices)
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, **NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None


def status(port: int) -> dict:
    """{"installed", "running", "name" (this computer's ts.net name), "serving" (the control panel,
    on ``port``, under that name: what's served stays under the old one when the computer is renamed, and nothing opens
    there then, #732), "funnel" (on the internet too)}."""
    out = {"installed": exe() is not None, "running": False, "name": "", "serving": False, "funnel": False}
    r = _run(["status", "--json"])
    if r is None or r.returncode != 0:
        return out
    try:
        data = json.loads(r.stdout)
    except ValueError:
        return out
    out["running"] = data.get("BackendState") == "Running"
    name = str((data.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    out["name"] = name if re.fullmatch(r"[a-z0-9.-]+\.ts\.net", name) else ""
    s = _run(["serve", "status", "--json"])
    if s is not None and s.returncode == 0 and s.stdout.strip():
        try:
            config = json.loads(s.stdout)
        except ValueError:
            config = {}
        def ours(host: str) -> bool:
            return bool(out["name"]) and host.rpartition(":")[0].lower() == out["name"]
        proxies = [h.get("Proxy", "") for host, web in (config.get("Web") or {}).items() if ours(host)
                   for h in ((web or {}).get("Handlers") or {}).values()]
        out["serving"] = any(p.rstrip("/").endswith(f"127.0.0.1:{port}") or p.rstrip("/").endswith(f"localhost:{port}")
                             for p in proxies)
        out["funnel"] = out["serving"] and any(on for host, on in (config.get("AllowFunnel") or {}).items() if ours(host))
    return out


def serve(port: int, funnel: bool = False, timeout: float = 25) -> dict:
    """Serve the control panel over HTTPS on the tailnet: {"ok", "message", "enable_url"}.

    When Serve or HTTPS isn't switched on for the account yet, ``tailscale serve`` prints a link to
    do it and then waits (for as long as it takes): the link is passed on as soon as it's printed,
    rather than the wait ending in a timeout that looked like Tailscale wasn't installed."""
    import threading
    from .desktop import NO_WINDOW
    argv = _argv(["funnel" if funnel else "serve", "--bg", "--https=443", f"http://127.0.0.1:{port}"])
    if not argv:
        return {"ok": False, "message": "Tailscale isn't installed on this computer", "enable_url": None}
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **NO_WINDOW)
    except OSError as e:
        return {"ok": False, "message": f"Tailscale couldn't be run: {e}", "enable_url": None}
    lines: list[str] = []
    found = threading.Event()

    def read() -> None:
        for line in proc.stdout:
            lines.append(line.rstrip())
            if URL.search(line):
                found.set()
        found.set()  # (the output ended)
    threading.Thread(target=read, daemon=True, name="tailscale-serve").start()
    found.wait(timeout)
    text = "\n".join(lines).strip()
    link = URL.search(text)
    if not link:
        try:
            proc.wait(5)  # (the output ends a moment before the program does)
        except subprocess.TimeoutExpired:
            pass
    if link or proc.poll() is None:  # waiting for Serve/HTTPS to be switched on (or taking too long)
        proc.kill()
        message = next((x.strip() for x in lines if x.strip() and not URL.search(x)), "") or "Tailscale is still busy"
        return {"ok": False, "message": message[:300], "enable_url": link.group(0) if link else None}
    if proc.wait() != 0:
        return {"ok": False, "message": text.splitlines()[-1][:300] if text else "tailscale serve failed", "enable_url": None}
    return {"ok": True, "message": "", "enable_url": None}


def unserve_commands(funnel: bool = False) -> list[list[str]]:
    """What switches off what :func:`serve` set up (Funnel first): tailscale's arguments. The last one
    is the one whose result counts. (The uninstall runs these through its own runner.)"""
    return ([["funnel", "--https=443", "off"]] if funnel else []) + [["serve", "--https=443", "off"]]


def serves_https(stdout: str) -> bool | None:
    """Whether ``tailscale serve status --json``'s answer has anything served on HTTPS port 443 (what
    :func:`serve` sets up and :func:`unserve_commands` switches off); None when it can't be read.
    Tailscale answers nothing, or an empty object, when Serve is off."""
    text = (stdout or "").strip()
    if not text:
        return False
    try:
        config = json.loads(text)
    except ValueError:
        return None
    if not isinstance(config, dict):
        return None
    web = config.get("Web") if isinstance(config.get("Web"), dict) else {}
    tcp = config.get("TCP") if isinstance(config.get("TCP"), dict) else {}
    return any(str(k).endswith(":443") for k in web) or "443" in {str(k) for k in tcp}


def unserve(funnel: bool = False) -> bool:
    *first, last = unserve_commands(funnel)
    for args in first:
        _run(args, timeout=15)
    r = _run(last, timeout=15)
    return r is not None and r.returncode == 0
