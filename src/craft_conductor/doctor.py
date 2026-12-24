"""Check my setup: the things that most often stop a server from running or friends from
joining, each with what to do about it, in plain words.

Every check is local and quick, except reaching the server from the internet, which asks an
outside service (ifconfig.co) to try the port, and only when the person asks for it. The
report for a bug report (``report_zip``) leaves out secrets: invite tokens, keys, passwords
and webhooks are replaced before anything is written.
"""

from __future__ import annotations

import errno
import io
import ipaddress
import json
import os
import platform
import re
import shutil
import socket
import time
import zipfile
from dataclasses import asdict, dataclass

from . import __version__, osinfo
from .properties import number, read_properties

OK, WARN, BAD, INFO = "ok", "warn", "bad", "info"
KEEP_WHEN_FULL = 3  # backups kept by "Delete old backups"
FIXES = ("eula", "java", "memory", "prune-backups", "port", "server-ip", "online-mode", "public-ip", "upnp", "firewall", "firewall-clean")
PORT_CHECK = "https://ifconfig.co/port/{port}"
NETWORKS = {  # (Windows' own word for the network, each a text of its own: the page translates it, #602)
    "public": "this network (Windows calls it public)",
    "private": "this network (Windows calls it private)",
    "domain": "this network (Windows calls it domain)",
}


@dataclass
class Check:
    id: str
    title: str
    status: str          # ok | warn | bad | info
    detail: str          # (several texts: a line each, which the page translates one by one)
    fix: str = ""        # what to do, when there's something to do
    action: str = ""     # a fix craft-conductor can do itself (POST /api/doctor/fix), and its button
    action_label: str = ""


def _gb(n: float) -> str:
    """An amount in GB, as people read it: under 1 GB in MB ("30 MB", not "0.0 GB", #215)."""
    if n < 1:
        return f"{max(0, round(n * 1024))} MB"
    return f"{n:.0f} GB" if n >= 10 else f"{n:.1f} GB"


def server_memory_gb(memory: str) -> float:
    from .setup import suggested_memory_gb
    if memory == "auto":
        return float(suggested_memory_gb())
    return int(memory[:-1]) / (1024 if memory.upper().endswith("M") else 1)


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """Something is listening on this TCP port on this computer."""
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def foreign_address(ip: str) -> bool:
    """``ip`` (server.properties' server-ip) is an address this computer doesn't have: Minecraft can't start on it,
    and says it as if another program had its port (#625)."""
    try:
        address = ipaddress.ip_address(ip.strip())
    except ValueError:  # (empty: every address; or a name, which Minecraft looks up)
        return False
    try:
        with socket.socket(socket.AF_INET6 if address.version == 6 else socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((str(address), 0))  # (any free port, and nothing listens on it)
    except OSError as e:
        return e.errno == errno.EADDRNOTAVAIL
    return False


def firewall_check(fw: dict) -> Check:
    """Check my setup's line for Windows Firewall, from :func:`firewall.assess`."""
    title = "Windows Firewall"
    ports = fw.get("ports") or []

    def named(items) -> str:  # (the downloads' name in words: a text of its own, which the page translates)
        return ", ".join(f"{p['port']} (friends' downloads)" if p["label"] == "friends' downloads" else f"{p['port']} ({p['label']})" for p in items)
    network = NETWORKS.get(fw.get("network", "").lower(), NETWORKS["public"])
    if not fw.get("on"):
        return Check("firewall", title, OK, f"Windows Firewall is off for {network}: it doesn't block anything.")
    shut = [p for p in ports if not p["allowed"]]
    if not shut:
        by_program = [p for p in ports if p.get("by") == "program"]
        how = ""
        if by_program:  # (Windows makes these itself the first time Java listens: they aren't about the port)
            how = (f" Port {named(by_program)} gets through because of a Windows rule for the Java program (any port), "
                   "not a rule for that port." if len(by_program) == 1 else
                   f" Ports {named(by_program)} get through because of a Windows rule for the Java program (any port), "
                   "not rules for those ports.")
        return Check("firewall", title, OK, f"Windows Firewall lets port {named(ports)} through on {network}.{how}")
    blocked = [p for p in shut if p["blocked"]]
    detail = (f"Windows Firewall blocks port {named(blocked)} (Windows' own prompt was answered Cancel): "
              "friends can't connect, even on your own Wi-Fi." if blocked else
              f"Windows Firewall doesn't let port {named(shut)} through on {network}: friends can't connect, even on your own Wi-Fi.")
    return Check("firewall", title, BAD if blocked else WARN, detail,
                 "Press the button: Windows asks for permission once (its administrator prompt), then Craft Conductor adds "
                 "rules for its own ports only (private and public networks).",
                 "firewall", "Let them through Windows Firewall")


def run(m, state: str, *, total_gb: float | None = None, share: dict | None = None,
        self_update: dict | None = None, upnp: dict | None = None, firewall: dict | None = None) -> list[Check]:
    """The checks for one server. ``state`` is the daemon's (running, stopped, ...)."""
    from .setup import total_ram_gb
    checks: list[Check] = []
    cfg, lk = m.config, m.lock
    props = read_properties(m.server_dir / "server.properties")

    # Installed, and the EULA
    if not lk.installed:
        checks.append(Check("installed", "Server installed", BAD, "The server isn't installed yet.",
                            "Finish its setup (Servers → Finish setup)."))
    else:
        checks.append(Check("installed", "Server installed", OK, f"Minecraft {lk.minecraft} with {lk.loader or cfg.server.loader}."))
    eula = m.server_dir / "eula.txt"
    if lk.installed and not (eula.exists() and "eula=true" in eula.read_text(errors="replace").lower()):
        checks.append(Check("eula", "Minecraft EULA", BAD, "The Minecraft EULA hasn't been accepted, so the server won't start.",
                            "Accept it in the server's setup, or set eula=true in eula.txt in the server folder.",
                            "eula", "Read and accept the EULA"))

    # Java
    if lk.installed:
        from .java import JavaError, NeedsRosetta
        try:
            c = m.java.choose(lk.java_major or 8)
            if c.binary is None:
                raise JavaError(c.note)
            m.java.check_rosetta(c.binary, c.wanted, m.java.inspect)
            checks.append(Check("java", "Java", OK, f"Java {c.wanted} is ready: {c.note}."))
        except NeedsRosetta as e:  # (it's there, and the start says the same: nothing to download, #648)
            checks.append(Check("java", "Java", BAD, str(e)))
        except (JavaError, OSError) as e:
            checks.append(Check("java", "Java", WARN, str(e) if isinstance(e, JavaError) else  # (it says which Java, and why)
                                f"Java {lk.java_major or 8} isn't on this computer yet ({e}).",
                                "Craft Conductor downloads it when the server starts; if that fails, see the Java page.",
                                "java", f"Download Java {lk.java_major or 8} now"))

    # The mods: what the mod loader checks before it starts (modcheck.py)
    from . import modcheck
    from .planner import LOADER_NAMES
    if lk.installed and lk.loader in modcheck.LOADERS:
        problems = modcheck.check_folder(m.mods_dir, loader=lk.loader, minecraft=lk.minecraft,
                                         loader_version=lk.loader_version, java_major=lk.java_major, side="server")
        if problems:
            lines = [p.text for p in problems[:5]]
            if len(problems) > 5:
                lines.append(f"(and {len(problems) - 5} more)")
            lines.append(f"{LOADER_NAMES[lk.loader]} won't start the server like this.")
            checks.append(Check("mods", "Mods work together", BAD, "\n".join(lines),
                                "Add the mod that's missing, or remove (or change the version of) the mod that needs it, on the Mods page."))
        else:
            checks.append(Check("mods", "Mods work together", OK, "Every mod has the mods and versions it says it needs."))

    # Memory
    total = total_gb if total_gb is not None else total_ram_gb()
    want = server_memory_gb(cfg.server.memory)
    if total:
        spare = total - want
        fit = max(1, int(total - 3))
        if spare < 1.5:
            checks.append(Check("memory", "Memory", BAD, f"The server is set to use {_gb(want)}, and this computer has {_gb(total)}.",
                                "Give the server less memory (Settings → Memory), leaving at least 2 GB for the rest of the computer.",
                                "memory" if fit < want else "", f"Use {fit} GB (from the next start)"))
        elif spare < 3:
            checks.append(Check("memory", "Memory", WARN, f"The server uses {_gb(want)} of this computer's {_gb(total)}: little is left for anything else.",
                                "Fine on a computer that only runs the server; playing on it too will be slow."))
        else:
            checks.append(Check("memory", "Memory", OK, f"The server uses {_gb(want)} of this computer's {_gb(total)}."))

    # Disk space
    try:
        free = shutil.disk_usage(m.server_dir if m.server_dir.exists() else cfg.root).free / 1024 ** 3
        from . import backup
        many = len(backup.list_backups(cfg.backups.dir)) > KEEP_WHEN_FULL
        if free < 2:
            checks.append(Check("disk", "Disk space", BAD, f"Only {_gb(free)} free where the server is.",
                                "Free some space: worlds, backups and updates need room (Backups keeps the newest; lower how many it keeps in Settings).",
                                "prune-backups" if many else "", "Delete old backups (keep the newest 3)"))  # (KEEP_WHEN_FULL)
        elif free < 10:
            checks.append(Check("disk", "Disk space", WARN, f"{_gb(free)} free where the server is.", "Backups and updates need room; keep an eye on it."))
        else:
            checks.append(Check("disk", "Disk space", OK, f"{_gb(free)} free where the server is."))
    except OSError:
        pass

    # The port
    port = number(props, "server-port", 25565)
    listening = port_in_use(port)
    if state == "still running":  # (left running by an earlier Craft Conductor: leftover.py)
        checks.append(Check("port", f"Port {port}", WARN, f"This server's own Minecraft uses port {port}: it's still running from before, "
                            "when Craft Conductor was closed before it could stop it.",
                            "Press Stop (or the button on the Dashboard): it saves the world and stops. Then start the server again."))
    elif state == "starting":  # (Minecraft opens its port well before it's done: it isn't another program's, #612)
        checks.append(Check("port", f"Port {port}", INFO, f"The server is starting: it takes connections on port {port} once it's up."))
    elif state == "running":
        checks.append(Check("port", f"Port {port}", OK if listening else BAD,
                            "The server is taking connections on this computer." if listening else "The server is running but not taking connections yet.",
                            "" if listening else "Wait for it to finish starting; if it stays like this, look at the Console."))
    elif foreign_address(props.get("server-ip", "")):
        checks.append(Check("port", f"Port {port}", BAD, "server-ip, in the server's settings, holds an address that isn't this computer's, "
                            "so this server can't start.",
                            "A new router may have given this computer another address. Without an address there, the server uses every one this computer has.",
                            "server-ip", "Clear the address"))
    elif listening:
        checks.append(Check("port", f"Port {port}", BAD, f"Another program is using port {port}, so this server can't start.",
                            "Stop the other program (or the other server), or pick another port on the Settings page.",
                            "port", "Use a free port"))
    else:
        checks.append(Check("port", f"Port {port}", OK, f"Port {port} is free for the server."))

    # The router
    if upnp is not None:
        mine = next((p for p in upnp.get("ports", []) if p.get("port") == port), None)
        title = "Router port forwarding"
        if not upnp.get("enabled"):
            checks.append(Check("router", title, INFO, "Friends outside your home need the port forwarded on your router.",
                                "Turn on Automatic port forwarding (Craft Conductor settings → Connections → Sharing with friends → Router), "
                                "or forward it by hand (Help → Router setup).",
                                "upnp", "Ask my router (UPnP)"))
        elif upnp.get("error"):
            checks.append(Check("router", title, WARN, f"Automatic port forwarding didn't work: {upnp['error']}.",
                                "Switch UPnP on in your router's settings, or forward the port by hand (Help → Router setup).",
                                "upnp", "Try again"))
        elif mine and mine.get("ok"):
            warning = upnp.get("warning") or ""  # (a sentence of its own, like on the Servers page)
            router = upnp.get("router")
            checks.append(Check("router", title, WARN if warning else OK, "\n".join([
                f"{router} forwards port {port} to this computer." if router else f"The router forwards port {port} to this computer.",
                *([warning[0].upper() + warning[1:] + "."] if warning else [])])))
        elif mine:
            checks.append(Check("router", title, WARN, f"The router didn't forward port {port}: {mine.get('error', '')}.",
                                "Forward it by hand (Help → Router setup), or pick another port."))

    # Online mode and the whitelist
    if props.get("online-mode", "true").lower() == "false":
        checks.append(Check("online-mode", "Accounts", WARN, "online-mode is off: anyone can join with any name.",
                            "Turn it on (Settings → Advanced server settings) unless you know you need it off.",
                            "online-mode", "Turn it on (from the next start)"))

    # Friends' downloads
    if cfg.client.enabled and share is not None:
        if cfg.client.token and not cfg.client.link_works(time.time()):
            checks.append(Check("share", "Friends' downloads", WARN, "The invite links have expired (or were stopped), so "
                                "friends can't set up or update their game with them. Friends who already set up can still play.",
                                "Make new links on the Friends page and send them again."))
        elif not share.get("running"):
            checks.append(Check("share", "Friends' downloads", BAD, "The friends' download port isn't running" +
                                (f": {share['error']}" if share.get("error") else "."),
                                "Craft Conductor settings → Sharing with friends: pick another port if it's busy, then reopen Craft Conductor."))
        elif not share.get("address"):
            checks.append(Check("share", "Friends' downloads", INFO, f"Running on port {share.get('port')}. No public address is set.",
                                "Friends outside your home need one: press Use my public IP on the Friends page.",
                                "public-ip", "Use my public IP"))
        else:
            checks.append(Check("share", "Friends' downloads", OK, f"Running on port {share.get('port')}, for {share['address']}."))

    # Windows Firewall (firewall.py: read here, the rules added by a fix button)
    if firewall is not None:
        checks.append(firewall_check(firewall))
        old = firewall.get("old_rules") or []
        if old:  # (rules Craft Conductor made once for ports no server or download uses now)
            names = ", ".join(f"{r['name']}" for r in old)
            checks.append(Check("firewall-old", "Old Windows Firewall rules", INFO,
                                f"Craft Conductor made {len(old)} Windows Firewall rule{'' if len(old) == 1 else 's'} for ports nothing here uses "
                                f"any more ({names}). They do nothing useful, and leave those ports open.",
                                "Press the button: Windows asks for permission once, then only those rules are removed.",
                                "firewall-clean", "Remove old rules"))
    elif os.name == "nt":
        checks.append(Check("firewall", "Windows Firewall", INFO, "Windows asks the first time the server starts whether Java may accept connections.",
                            "Choose Allow, with both private and public networks ticked. If you pressed Cancel: Windows Security → "
                            "Firewall → Allow an app through firewall → tick Java."))

    # craft-conductor itself
    if self_update and self_update.get("available"):
        checks.append(Check("craft-conductor", "craft-conductor", INFO, f"Craft Conductor {self_update.get('version')} is available (you have {__version__}).",
                            "Update from the message at the top, or Craft Conductor settings → Check for Craft Conductor updates."))
    return checks


def internet_check(http, port: int, running: bool) -> Check:
    """Ask ifconfig.co to connect to this network's public address on the port."""
    title = f"Reachable from the internet (port {port})"
    if not running:
        return Check("internet", title, INFO, "Start the server first: the test connects to it.")
    try:
        # Never from the cache: the answer changes as soon as a port is forwarded or closed (#284).
        r = http.get_json(PORT_CHECK.format(port=port), headers={"Accept": "application/json"}, cache=False)
    except Exception as e:  # the outside service is down or unreachable
        return Check("internet", title, INFO, f"Couldn't run the test ({e}).", "Try again later, or ask a friend outside your home to connect.")
    ip = str(r.get("ip", "your public address"))
    if r.get("reachable"):
        return Check("internet", title, OK, f"Friends outside your home can reach {ip}:{port}.")
    return Check("internet", title, BAD, f"{ip}:{port} can't be reached from the internet.",
                 f"Forward TCP port {port} on your router to this computer (Help → Router setup), and allow Java through the firewall. "
                 "Some internet providers don't allow it at all (CGNAT); Tailscale or a VPN works then.")


def playit_internet_check(address: str, port: int) -> Check:
    """For a server friends join through playit.gg: the test of this home's address doesn't apply (#308)."""
    where = f" ({address})" if address else ""
    return Check("internet", f"Reachable from the internet (port {port})", INFO,
                 f"Friends outside your home join through playit.gg{where}, not through this home's address, so it isn't "
                 "tested here: the playit.gg tunnel line says whether the tunnel works.",
                 "To be sure, ask a friend outside your home to join with the playit.gg address.")


# --------------------------------------------------------------- the report
_SECRET_KEY = re.compile(r"(token|secret|password|passwd|webhook|api[_-]?key|key)\b", re.I)
_SECRET_TEXT = [
    (re.compile(r"https://(discord(app)?\.com)/api/webhooks/\S+"), r"https://\1/api/webhooks/<removed>"),
    (re.compile(r"/join/[A-Za-z0-9_-]{8,}"), "/join/<removed>"),
    (re.compile(r"\bcraft-conductor-[A-Za-z0-9_-]{40,}"), "craft-conductor-<invite removed>"),
    (re.compile(r"\$2[aby]\$[^\s\"']+|\$argon2[^\s\"']+|pbkdf2[^\s\"']+", re.I), "<removed>"),
    # players' and friends' addresses (logs show who connected from where); this computer's stay, and so do
    # four-part version numbers in names (Java's jdk-25.0.4.1+1, a mod's some-mod-1.2.3.4.jar)
    (re.compile(r"(?<![\w.+-])(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}(?![\w+-]|\.\w)"), "<ip>"),
    (re.compile(r"\[(?!\d{1,2}:\d{2}:\d{2}\])[0-9a-fA-F:]{6,}(?:%\w+)?\]"), "[<ip>]"),  # (not a log line's [12:34:56])
]


def redact(text: str) -> str:
    """Take secrets out of a config file or log: values of keys that name one, and things that
    look like one (webhooks, invite secrets, password hashes)."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^(\s*[\"']?([\w.-]+)[\"']?\s*[=:]\s*)(.+)$", line)
        if m and _SECRET_KEY.search(m.group(2)) and m.group(3).strip() not in ('""', "''", "[]", "{}"):
            line = m.group(1) + '"<removed>"'
        out.append(line)
    text = "\n".join(out)
    for pattern, repl in _SECRET_TEXT:
        text = pattern.sub(repl, text)
    return text


def _tail(path, limit: int = 400_000) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - limit))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def report_zip(m, checks: list[Check], log_file) -> bytes:
    """A zip to attach to a bug report: the checks, versions, the server's config (secrets
    removed) and the ends of craft-conductor's and the server's logs (secrets removed)."""
    from .config import CONFIG_NAME
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", "Craft Conductor diagnostic report. Secrets (invite tokens, keys, passwords, webhooks) were removed.\n"
                   "Look through it before sharing it.\n")
        z.writestr("checks.json", json.dumps([asdict(c) for c in checks], indent=2))
        z.writestr("system.json", json.dumps({
            "craft-conductor": __version__, "os": osinfo.description(), "python": platform.python_version(),
            "machine": osinfo.machine(), "cpus": os.cpu_count(), "time": time.strftime("%Y-%m-%d %H:%M:%S %z"),
            "minecraft": m.lock.minecraft, "loader": m.lock.loader, "loader_version": m.lock.loader_version,
            "java_major": m.lock.java_major, "mods": [f"{x.name} {x.version_number}" for x in m.lock.mods]}, indent=2))
        for name, path in ((CONFIG_NAME, m.config.root / CONFIG_NAME), ("server.properties", m.server_dir / "server.properties")):
            if path.exists():
                z.writestr(name, redact(path.read_text(encoding="utf-8", errors="replace")))
        if log_file:
            z.writestr("craft-conductor.log", redact(_tail(log_file)))
        z.writestr("latest.log", redact(_tail(m.server_dir / "logs" / "latest.log")))
    return buf.getvalue()
