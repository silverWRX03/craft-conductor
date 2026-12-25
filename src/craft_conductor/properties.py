"""Reading and editing ``server.properties`` without disturbing lines craft-conductor doesn't touch.

It's a Java properties file. Minecraft reads it as UTF-8 (or, failing that, ISO-8859-1, which is
how older versions kept it) and understands escapes such as ``\\u00e9``. The file is read the same
way here, never in this computer's own text encoding (Windows': mostly not UTF-8), and the values
craft-conductor writes are escaped, so a server name in any language reads back as it was typed in
every Minecraft version.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from . import private


_cache: dict[str, tuple[tuple, dict[str, str]]] = {}  # path -> (its stat when read, what it said)
# Secrets server.properties can hold (RCON's password; those of Minecraft's management server, which
# 1.21.9 and newer write, a generated secret included): a file holding one is this account's only (private.py).
SECRET_KEYS = ("rcon.password", "management-server-secret", "management-server-tls-keystore-password")
# The settings for RCON and Minecraft's own management server: a server keeps its own.
_REMOTE_CONTROL = re.compile(r"enable-rcon|rcon\..*|management-server-.*")
_ESCAPES = {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}
_PAIR = re.compile(r"((?:\\.|[^\\=: \t\f])*)[ \t\f]*[=:]?[ \t\f]*(.*)", re.DOTALL)  # (a line of the file, as Java splits it)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_FORMATTING = re.compile(r"§.?", re.DOTALL)  # Minecraft's colour and style codes (§a, §l, ...)


def number(props: dict[str, str], key: str, default: int) -> int:
    """A whole number from server.properties, ``default`` when it's missing or isn't one. Minecraft
    does the same, so a typo there (``max-players=twenty``) doesn't stop the server, and mustn't stop
    the control panel either."""
    try:
        return int(props.get(key, "").strip())
    except ValueError:
        return default


def server_name(props: dict[str, str], default: str = "") -> str:
    """A server's name as Craft Conductor shows and sends it (the server list, invites, friends'
    launchers): its motd as one line of plain text. A two-line motd (``\\n`` in the file) shows as
    one, colour codes (``§a``) are left out, and no other control character gets through;
    ``default`` when there's nothing left."""
    return " ".join(_CONTROL.sub(" ", _FORMATTING.sub("", props.get("motd", ""))).split()) or default


#: one write at a time (two settings saved at once: one was lost), and no read while one is put
#: in place (Windows can't replace a file that's open)
_lock = threading.Lock()


def _read_lines(path: Path) -> tuple[list[str], str, str]:
    """The file's lines, and the encoding and line ending it has (to write it back with)."""
    raw = private.read_bytes(path)
    try:
        text, encoding = raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        text, encoding = raw.decode("latin-1"), "latin-1"
    newline = "\r\n" if "\r\n" in text else "\n" if "\n" in text else os.linesep
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines, encoding, newline


def _unescape(value: str) -> str:
    """A value as Java reads it: ``\\t``, ``\\n``, ``\\uXXXX``..., and ``\\`` before anything else is dropped."""
    if "\\" not in value:
        return value
    out, i = [], 0
    while i < len(value):
        c = value[i]
        i += 1
        if c != "\\" or i == len(value):
            out.append(c)
            continue
        c = value[i]
        i += 1
        if c == "u" and len(value) >= i + 4:
            try:
                out.append(chr(int(value[i:i + 4], 16)))
                i += 4
                continue
            except ValueError:
                pass
        out.append(_ESCAPES.get(c, c))
    # (characters past ￿ arrive as two escapes, a surrogate pair)
    return "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _escape(value: str) -> str:
    """A value as Java's properties format writes it: plain ASCII, so the file reads the same everywhere."""
    out = []
    for c in value:
        if c == "\\":
            out.append("\\\\")
        elif c in "\t\n\r\f":
            out.append("\\" + {"\t": "t", "\n": "n", "\r": "r", "\f": "f"}[c])
        elif " " <= c <= "~":
            out.append(c)
        else:
            units = c.encode("utf-16-be")  # (one or two UTF-16 units: an emoji is two)
            out += [f"\\u{int.from_bytes(units[i:i + 2], 'big'):04X}" for i in range(0, len(units), 2)]
    if out and out[0] == " ":
        out[0] = "\\ "  # (Java drops spaces at the start of a value)
    return "".join(out)


def read_properties(path: Path) -> dict[str, str]:
    """The file's keys and values (a copy: change it freely). Read again only when the file
    changes: pages ask for every server's settings every few seconds."""
    try:
        st = path.stat()
    except OSError:
        return {}
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    cached = _cache.get(str(path))
    if cached and cached[0] == stamp:
        return dict(cached[1])
    with _lock:
        lines, _, _ = _read_lines(path)
    props = {}
    for line in lines:
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            props[k.strip()] = _unescape(v.strip())
    if len(_cache) > 256:  # (one per server folder: this only happens with many copies and tests)
        _cache.clear()
    _cache[str(path)] = (stamp, props)
    return dict(props)


def as_minecraft_reads(path: Path) -> dict[str, str]:
    """The settings of a file Craft Conductor or Minecraft didn't write, by the rules of Java's properties format. (The
    ones they write only have ``key=value`` lines: :func:`read_properties` reads those.)"""
    with _lock:
        lines = iter(_read_lines(path)[0])
    props = {}
    for line in lines:
        line = line.lstrip(" \t\f")
        if line.startswith(("#", "!")):
            continue
        parts = [line]
        while (len(parts[-1]) - len(parts[-1].rstrip("\\"))) % 2:
            parts[-1:] = [parts[-1][:-1], next(lines, "").lstrip(" \t\f")]
        key, value = _PAIR.match("".join(parts)).groups()
        key = _unescape(key)
        props.pop(key, None)
        if re.fullmatch(r"[\w.-]+", key, re.ASCII):  # (Minecraft's and mods' settings all are)
            props[key] = _unescape(value).rstrip()
    return props


def servers_own(key: str) -> bool:
    """Whether that's a setting a server keeps as its own (_REMOTE_CONTROL)."""
    return _REMOTE_CONTROL.fullmatch(key) is not None


def remotely_controlled(props: dict[str, str]) -> bool:
    return any(props.get(k, "").lower() == "true" for k in ("enable-rcon", "management-server-enabled"))


def take_over(path: Path, theirs: dict[str, str]) -> None:
    """Put other settings in the place of the server's, written the plain way. The ones a server keeps as its own stay as
    they are (a new one has none)."""
    mine = {k: v for k, v in read_properties(path).items() if servers_own(k)}
    props = {**{k: v for k, v in theirs.items() if not servers_own(k)}, **mine}
    with _lock:
        _replace(path, [f"{k}={_escape(v)}" for k, v in props.items()], "utf-8", os.linesep)


def write_properties(path: Path, updates: dict[str, str | None]) -> None:
    """Set keys in ``server.properties``; None takes one out. Minecraft fills in every other default on first start."""
    with _lock:
        lines, encoding, newline = _read_lines(path) if path.exists() else ([], "utf-8", os.linesep)
        lines = [x for x in lines if x.startswith("#") or "=" not in x or updates.get(x.partition("=")[0].strip(), "") is not None]
        remaining = {k: _escape(str(v)) for k, v in updates.items() if v is not None}
        for i, line in enumerate(lines):
            if line and not line.startswith("#") and "=" in line:
                key = line.partition("=")[0].strip()
                if key in remaining:
                    lines[i] = f"{key}={remaining.pop(key)}"
        lines += [f"{k}={v}" for k, v in remaining.items()]
        _replace(path, lines, encoding, newline)


def _replace(path: Path, lines: list[str], encoding: str, newline: str) -> None:
    """Replace the file in one step, so nothing ever reads it half-written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if any(k.strip() in SECRET_KEYS and v.strip() for k, _, v in (x.partition("=") for x in lines if not x.startswith("#"))):
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
        private.protect(tmp)  # (this account's only, before the secret goes in)
    tmp.write_text(newline.join(lines) + newline, encoding=encoding, newline="")  # (the file's own line endings)
    private.replace(tmp, path)
