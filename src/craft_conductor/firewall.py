"""Windows Firewall: whether Craft Conductor's ports get through, and letting them through.

Reading the rules needs no administrator rights: one PowerShell call (about two seconds), only
when Check my setup asks. Letting ports through does: Windows asks the person at this computer
with its usual administrator prompt. Only Craft Conductor's own rules are added (TCP ports, and the
UDP port Bedrock players use when Geyser is on, in
the group "Craft Conductor", for private and public networks: Windows puts many home networks
under "public"), and only block rules for Craft Conductor's own Java are removed (Windows makes
those when its own "allow Java?" prompt is answered Cancel, and a block rule beats any allow).
"""

from __future__ import annotations

import json
import logging
import os
import re
import base64
import subprocess
import time

from .desktop import windows_powershell

log = logging.getLogger(__name__)

GROUP = "Craft Conductor"
ALLOW, BLOCK = 2, 4                                  # (NetSecurity's Action values)
PROFILE_FLAGS = {"Domain": 1, "DomainAuthenticated": 1, "Private": 2, "Public": 4}  # (a rule's Profile: 0 is any)

# PowerShell writes to a pipe in the console's code page (437, 850...), not in what Python reads it with: a rule
# whose name or folder had an accented letter (Windows' own, outside English) made the whole read fail (#150).
UTF8_OUTPUT = "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false\n"

# Everything the check needs, in one call, in words that don't depend on Windows' language.
QUERY = UTF8_OUTPUT + r"""
$ErrorActionPreference = 'SilentlyContinue'
$profiles = @(Get-NetFirewallProfile | ForEach-Object { [pscustomobject]@{ name = "$($_.Name)"; on = ("$($_.Enabled)" -eq 'True') } })
$networks = @(Get-NetConnectionProfile | ForEach-Object { [pscustomobject]@{ category = "$($_.NetworkCategory)";
    ips = @((Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4).IPAddress) } })
$apps = @{}; Get-NetFirewallApplicationFilter -All | ForEach-Object { $apps[$_.InstanceID] = $_ }
$ports = @{}; Get-NetFirewallPortFilter -All | ForEach-Object { $ports[$_.InstanceID] = $_ }
$services = @{}; Get-NetFirewallServiceFilter -All | ForEach-Object { $services[$_.InstanceID] = "$($_.Service)" }
$rules = @(Get-NetFirewallRule -Direction Inbound -Enabled True | ForEach-Object {
    $p = $ports[$_.Name]; $a = $apps[$_.Name]
    # (the list of all ports leaves some rules out without administrator rights, rules just added
    # among them; one at a time they can be read, so Craft Conductor's own are asked about)
    if (-not $p -and $_.Group -eq 'Craft Conductor') { $p = $_ | Get-NetFirewallPortFilter }
    [pscustomobject]@{ name = "$($_.DisplayName)"; group = "$($_.Group)"; action = [int]$_.Action; profile = [int]$_.Profile; program = "$($a.Program)"; package = "$($a.Package)";
                       service = "$($services[$_.Name])"; protocol = "$($p.Protocol)";
                       ports = @($p.LocalPort | ForEach-Object { "$_" }) } })
[pscustomobject]@{ profiles = $profiles; networks = $networks; rules = $rules } | ConvertTo-Json -Compress -Depth 5
"""


class FirewallError(RuntimeError):
    pass


def available() -> bool:
    """Windows Firewall is there to look at (Windows only)."""
    return os.name == "nt"


def _powershell(script: list[str], timeout: float) -> subprocess.CompletedProcess:
    from .desktop import NO_WINDOW, windows_powershell
    return subprocess.run([windows_powershell(), "-NoProfile", "-NonInteractive", *script], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, **NO_WINDOW)


CACHE_SECONDS = 15  # (Check my setup opened again soon, or on several pages: one read)
_cache: tuple[float, dict | None] | None = None


def read(timeout: float = 30, fresh: bool = False) -> dict | None:
    """The firewall's state and its enabled inbound rules; None when that can't be read (not
    Windows, or PowerShell failed). Read again after CACHE_SECONDS, or when ``fresh``."""
    global _cache
    if not available():
        return None
    if not fresh and _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    try:
        r = _powershell(["-Command", QUERY], timeout)
        data = json.loads(r.stdout or "null")
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        log.info("couldn't read Windows Firewall's rules: %s", e)
        data = None
    data = data if isinstance(data, dict) else None
    _cache = (time.monotonic(), data)
    return data


def _list(x) -> list:
    return x if isinstance(x, list) else [] if x is None else [x]


def _port_matches(spec: list[str], port: int) -> bool:
    for s in spec or ["Any"]:
        if s == "Any":
            return True
        if m := re.fullmatch(r"(\d+)-(\d+)", s):
            if int(m.group(1)) <= port <= int(m.group(2)):
                return True
        elif s.isdigit() and int(s) == port:
            return True
    return False


def _same_program(a: str, b: str | None) -> bool:
    """The same program, as Windows sees paths (case doesn't matter, / is \\), wherever this runs."""
    import ntpath
    return bool(b) and ntpath.normcase(os.path.expandvars(a)) == ntpath.normcase(str(b))


def assess(state: dict, lan_ip: str | None, wanted: list[dict]) -> dict:
    """Whether each wanted port gets through on the network this computer is on.

    ``wanted``: [{"port", "label", "program", "protocol"}] (``protocol``: TCP unless it says UDP;
    ``program``: what listens on it, for rules made
    for a program rather than a port). Returns {"on", "network", "ports": [{"port", "label",
    "program", "allowed", "blocked", "by"}]}; ``by`` is "program" when the rule that lets the port through
    is one for the program that listens (Windows makes those itself) rather than for the port."""
    networks = _list(state.get("networks"))
    mine = next((n for n in networks if lan_ip and lan_ip in _list(n.get("ips"))), None)
    category = str((mine or {}).get("category") or "Public")
    on = {str(p.get("name")): bool(p.get("on")) for p in _list(state.get("profiles"))}
    profile = "Domain" if category.startswith("Domain") else category
    flag = PROFILE_FLAGS.get(category, 4)
    out = {"on": on.get(profile, True), "network": category.replace("DomainAuthenticated", "Domain"), "ports": []}
    rules = [r for r in _list(state.get("rules")) if not r.get("profile") or int(r["profile"]) & flag]
    for w in wanted:
        proto = "UDP" if w.get("protocol") == "UDP" else "TCP"

        def applies(r) -> bool:
            # (a rule whose details couldn't be read, or one for a Store app or a Windows service,
            # isn't taken to let anything else through)
            program, protocol = str(r.get("program") or ""), str(r.get("protocol") or "")
            if not program or str(r.get("service") or "Any") != "Any" or str(r.get("package") or "") not in ("", "Any"):
                return False
            if program != "Any":
                # A rule for the very program that listens (what Windows' own "allow?" prompt
                # makes: any port); its ports can't always be read without administrator rights.
                return _same_program(program, w.get("program")) and (
                    not protocol or (protocol in (proto, "Any") and _port_matches(_list(r.get("ports")), w["port"])))
            return protocol in (proto, "Any") and _port_matches(_list(r.get("ports")), w["port"])
        blocked = any(int(r.get("action", 0)) == BLOCK and applies(r) for r in rules)
        allowing = [r for r in rules if int(r.get("action", 0)) == ALLOW and applies(r)]
        # (a rule for the port itself is the better reason to give when there are both kinds)
        by = "port" if any(str(r.get("program") or "") == "Any" for r in allowing) else "program"
        out["ports"].append({**w, "allowed": bool(allowing) and not blocked, "blocked": blocked, "by": by})
    return out


def _ps_string(s: str) -> str:
    """A PowerShell string that's only ever text: every character PowerShell takes as a single
    quote (the curly ones too) is doubled."""
    return "'" + re.sub("(['‘’‚‛])", r"\1\1", str(s)) + "'"


def script(ports: list[dict]) -> str:
    """The PowerShell run with administrator rights: rules for these ports (TCP, or UDP when
    ``protocol`` says so; replacing Craft Conductor's own rules of the same name), and Craft
    Conductor's Java unblocked."""
    lines = ["$ErrorActionPreference = 'Stop'", "try {"]
    for p in ports:
        port = int(p["port"])
        if not 1 <= port <= 65535:
            raise FirewallError("that isn't a port")
        label = re.sub(r"[^A-Za-z0-9 ._()-]+", "", str(p["label"]))[:60].strip() or "server"
        proto = "UDP" if p.get("protocol") == "UDP" else "TCP"
        name = _ps_string(f"{GROUP}: {label} ({proto} {port})")
        lines += [f"  Get-NetFirewallRule -DisplayName {name} -ErrorAction SilentlyContinue | Remove-NetFirewallRule",
                  f"  New-NetFirewallRule -DisplayName {name} -Group {_ps_string(GROUP)} -Direction Inbound -Action Allow "
                  f"-Protocol {proto} -LocalPort {port} -Profile Private,Public | Out-Null"]
        if p.get("unblock"):
            lines.append(f"  Get-NetFirewallApplicationFilter -Program {_ps_string(p['unblock'])} -ErrorAction SilentlyContinue | "
                         "Get-NetFirewallRule | Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' } | "
                         "Remove-NetFirewallRule")
    lines += ["  exit 0", "} catch { Write-Output $_.Exception.Message; exit 1 }"]
    return "\n".join(lines) + "\n"


def own_rules(state: dict | None, port: int | None = None) -> list[dict]:
    """Craft Conductor's own allow rules (the group "Craft Conductor", made by :func:`script`) in what
    :func:`read` returned: [{"name", "port", "protocol"}], those for ``port`` only when it's given. Nobody
    else's rule is ever in this list: it's what a removal is checked against."""
    out = []
    for r in _list((state or {}).get("rules")):
        if str(r.get("group")) != GROUP or int(r.get("action", 0)) != ALLOW or str(r.get("protocol")) not in ("TCP", "UDP", ""):
            continue
        name, spec = str(r.get("name") or ""), [str(x) for x in _list(r.get("ports"))]
        if not name or len(spec) != 1 or not spec[0].isdigit():
            continue  # (one port, as Craft Conductor makes them)
        if port is None or int(spec[0]) == port:
            out.append({"name": name, "port": int(spec[0]), "protocol": str(r.get("protocol") or "TCP")})
    return out


def program_rules(state: dict | None, programs: list[str]) -> list[str]:
    """The names of the rules outside Craft Conductor's group for exactly these programs (Windows makes
    them itself when its "allow?" prompt is answered for a program that listens: #407), in what
    :func:`read` returned."""
    return list(dict.fromkeys(
        str(r.get("name") or "") for r in _list((state or {}).get("rules"))
        if str(r.get("group")) != GROUP and str(r.get("name") or "")
        and any(_same_program(str(r.get("program") or ""), p) for p in programs)))


def _program_lines(programs: list[str]) -> list[str]:
    """Delete every rule for exactly these program files (Craft Conductor's own program and Java, which
    the uninstall deletes): the rules are found by the program they're for, never by name."""
    return [f"  Get-NetFirewallApplicationFilter -Program {_ps_string(p)} -ErrorAction SilentlyContinue | "
            "Get-NetFirewallRule -ErrorAction SilentlyContinue | Remove-NetFirewallRule" for p in programs]


def remove_script(names: list[str], programs: list[str] = ()) -> str:
    """The PowerShell run with administrator rights to delete Craft Conductor's rules with exactly these names
    (in its group only: never another program's rule that happens to share a name), and the rules for
    exactly the program files ``programs``."""
    lines = ["$ErrorActionPreference = 'Stop'", "try {"]
    for name in names:
        lines.append(f"  Get-NetFirewallRule -DisplayName {_ps_string(name)} -ErrorAction SilentlyContinue | "
                     f"Where-Object {{ $_.Group -eq {_ps_string(GROUP)} }} | Remove-NetFirewallRule")
    lines += _program_lines(list(programs))
    lines += ["  exit 0", "} catch { Write-Output $_.Exception.Message; exit 1 }"]
    return "\n".join(lines) + "\n"


def remove_group_script(programs: list[str] = ()) -> str:
    """The PowerShell run with administrator rights to delete every rule in Craft Conductor's own group (the
    uninstall's, when the rules couldn't be read first; only that group: no other program's rule is in it),
    and the rules for exactly the program files ``programs``."""
    lines = ["$ErrorActionPreference = 'Stop'", "try {",
             f"  Get-NetFirewallRule -Group {_ps_string(GROUP)} -ErrorAction SilentlyContinue | Remove-NetFirewallRule",
             *_program_lines(list(programs)),
             "  exit 0", "} catch { Write-Output $_.Exception.Message; exit 1 }"]
    return "\n".join(lines) + "\n"


def remove(names: list[str], timeout: float = 300) -> None:
    """Delete these rules of Craft Conductor's, asking Windows for administrator rights (the person at this
    computer answers its prompt). Raises FirewallError when that's declined or fails."""
    if not available():
        raise FirewallError("this is only for Windows")
    encoded = base64.b64encode(remove_script(names).encode("utf-16-le")).decode("ascii")
    code = elevate(windows_powershell(), f"-NoProfile -NonInteractive -EncodedCommand {encoded}", timeout)
    if code is None:
        raise FirewallError("Windows didn't get the go-ahead (its administrator prompt was answered No)")
    if code != 0:
        raise FirewallError(f"Windows couldn't remove the rules (error {code})")
    global _cache
    _cache = None
    log.info("Windows Firewall: removed %s", "; ".join(names))


def let_through(ports: list[dict], timeout: float = 300) -> None:
    """Add the rules, asking Windows for administrator rights (the person at this computer
    answers its prompt). Raises FirewallError when that's declined or fails."""
    if not available():
        raise FirewallError("this is only for Windows")
    # (passed inline, not as a file: nothing another program could change between here and
    # Windows running it with administrator rights)
    encoded = base64.b64encode(script(ports).encode("utf-16-le")).decode("ascii")
    code = elevate(windows_powershell(), f"-NoProfile -NonInteractive -EncodedCommand {encoded}", timeout)
    if code is None:
        raise FirewallError("Windows didn't get the go-ahead (its administrator prompt was answered No)")
    if code != 0:
        raise FirewallError(f"Windows couldn't add the rules (error {code})")
    log.info("Windows Firewall: let through %s", ", ".join(f"{p.get('protocol') or 'TCP'} {p['port']}" for p in ports))


def elevate(program: str, arguments: str, timeout: float) -> int | None:
    """Run a program with administrator rights and wait for it: its exit code, or None when the
    prompt was answered No (or given up on).

    Asked for straight from this process (ShellExecuteEx, "runas"), so Windows shows its prompt in
    front: asked for through a hidden PowerShell, it stayed out of sight until it gave up."""
    import ctypes
    from ctypes import wintypes

    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    info = ShellExecuteInfo(cbSize=ctypes.sizeof(ShellExecuteInfo), fMask=0x40,  # SEE_MASK_NOCLOSEPROCESS
                            lpVerb="runas", lpFile=program, lpParameters=arguments, nShow=1)  # (shown: hidden, the prompt was too)
    shell32, kernel32 = ctypes.windll.shell32, ctypes.windll.kernel32
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return None  # (ERROR_CANCELLED: answered No, or the prompt timed out)
    try:
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        if kernel32.WaitForSingleObject(info.hProcess, int(timeout * 1000)) != 0:
            raise FirewallError("Windows took too long to add the rules")
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return int(code.value)
    finally:
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle(info.hProcess)
