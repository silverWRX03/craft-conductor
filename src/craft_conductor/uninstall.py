"""Removing Craft Conductor from this computer (roadmap 38): what it added, what will happen to each
part, and doing it.

Two steps, so nothing is removed before the person has seen what will happen:

* ``plan(home, choices)`` lists every part (``Part``): whether it's here, what will happen to it in
  plain words, the exact paths, and what the person must do themselves. Servers, backups, exports,
  games and the backup lock key are kept unless ticked (``Choices``); kept parts are listed with
  ``kept=True`` and never handed to the runner.
* ``run(parts)`` does it in the fixed order (``ORDER``; stopping the servers first, through the
  ``stop_servers`` callback), carrying on past a part that fails, and returns a ``Report``.

Every text for the person is written with ``phrase("... {path} ...", path=...)``: English (what the
command prints), and sayable in the control panel's language (``Phrase.said``, #602).

Each part comes from a builder in ``BUILDERS`` (key -> builder), called in ``ORDER``: later parts of
this work (router, firewall, service, tunnels, the invite handler, launcher games) add builders. A
builder gets the ``Inventory`` (everything read about this home, without starting Craft Conductor)
and returns a Part, a list of Parts, or None. A part either deletes its ``paths`` (the default) or
does its own work through ``Part.remove(runner) -> Outcome``.

Safety: a path is deleted only if it comes from the inventory, isn't a link or junction, isn't (and
doesn't hold) the person's home folder, a drive root or a system folder, and is inside one of the
part's known places (``safe_to_delete``), and nothing is deleted through a link or junction between
that place and the path, the place included (the part lists such a link for the person instead; for a
server's own backups the servers place and the server's folder count too). A link inside a folder that
goes is only unlinked, and the plan and the report say where it led; so is one in the settings folder,
when that's deleted one entry at a time (#674). (The settings folder itself, when it's one, stays, as any place does.)
``run`` checks every path again right before deleting it; a path refused then is a failure in the
report, never a crash.

What stays is worked out once (``Inventory.keep`` and ``Inventory.whole``): what isn't ticked, what's
reached through a link or junction, a server's older backups and copies, and later what belongs to a
server that's still running. It goes by where it really is, whatever its path is written like
(``_Real``), and nothing that holds or is one of those is deleted: the folder is deleted one entry at a
time around it (``_carve``: in the plan, and again right before deleting). So a server's own backups
folder survives deleting the server, and what the plan, the question and the report say comes from
the same list. What a link in something that's kept leads to stays with it, and the plan says so
(``Inventory.stay``, #656). The same goes for a link in the folder of a game that stays in a launcher, the person's own
too (``_played_through``, #684, #688). And backups that no settings name are looked for in all that goes, by the folders'
listings alone (``Inventory.find_older``). A chosen place (servers, backups, exports) is deleted whole only when it holds
nothing but Craft Conductor's own entries: it may be the person's Documents folder. Likewise a server's folder
is deleted whole only when it's in the servers place (Hub.delete_server's rule): from any other only
the server's own pieces go, a ``[server] dir`` outside it is listed, never deleted, and a backups
folder the person pointed a server at loses only its backups. A server that didn't stop
(``stop_servers``), or any server when that can't be told, is kept, with its own backups.

Everything that changes the computer goes through a ``Runner``: tests pass one that only records
calls; ``SystemRunner`` is the real one. So does everything only the computer itself can tell (Windows
Firewall's rules, the registry) and the router: a runner without those methods gets the cautious
answer (see ``Runner``), never the real thing.

The system parts are read without Craft Conductor running: router port mappings from hub.json
(``upnp.mapped``, the ports it forwarded), Tailscale Serve from hub.json (``tunnels.tailscale``), a
running Cloudflare quick tunnel from ``.craft-conductor/tools/cloudflared.pid``, the Linux services
from their unit files (``service.plan``: only units for this home's panel and servers), the invite
link handler from the registry (through the runner) or its desktop entry, and the firewall rules from
Windows Firewall (through the runner). The games it set up in launchers are read from the launchers'
own folders, where they were recorded when made (see the notes above ``GAME_PREFIX``); only those are
removed, and only when ticked.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
import tomllib
import dataclasses
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path, PureWindowsPath
from typing import Callable, Iterable, Iterator, Mapping, Protocol

from . import config as configmod, folders, locations, lockbox, osinfo, private

README = locations.README
PLAYERS_TOLD = "Craft Conductor is being removed from this computer"  # (told in game to players on a server)
REPORT_FILE = "Craft Conductor uninstall report.txt"  # (saved in Downloads when something is left to do)
DECLINED = 1223  # (Windows' ERROR_CANCELLED: the administrator prompt was answered No)
# The fixed order (servers are stopped before all of these, by run()'s stop_servers).
ORDER = ("tunnels", "router", "firewall", "service", "invite", "games", "exports", "backups", "servers",
         "lockbox", "state", "java", "program", "listed")
PLACES = ("exports", "backups", "servers")  # (the parts made of folders the person chose or named)
LINGER = Path("/var/lib/systemd/linger")  # (systemd's record of each account with lingering on)


# ------------------------------------------------------------------ what's said
class Phrase(str):
    """A text for the person: English, and sayable in another language (#602). ``words``: the text with
    its blanks, a key of the page's translations (webui/i18n/*.json); ``values``: what goes in them."""
    words: str
    values: dict[str, object]

    def said(self, translations: Mapping[str, str]) -> str:
        """In the language of ``translations`` (none: English), the phrases in its blanks too."""
        if not self.values and translations and self.words not in translations:
            return _by_pattern(self.words, translations)
        return _filled(translations.get(self.words, self.words),
                       {k: said(v, translations) for k, v in self.values.items()})


def said(text, translations: Mapping[str, str]):
    """``text`` in the language of ``translations`` (none: English) when it's a phrase, else as it is."""
    return text.said(translations) if isinstance(text, Phrase) else text


def _by_pattern(text: str, translations: Mapping[str, str]) -> str:
    """An error's text with its values in it already ("the router answered HTTP 500"), by the entry it fits best."""
    best, found = 0, None
    for words, other in translations.items():
        size = len(re.sub(r"\{\w+\}", "", words))  # (its own letters: at least half the text's, not a few words around a blank)
        names = re.findall(r"\{(\w+)\}", words)
        if names and size > max(best, len(text) // 2) and len(set(names)) == len(names) and all(n.isidentifier() for n in names):
            pattern = re.sub(r"\\\{(\w+)\\\}", lambda m: f"(?P<{m[1]}>.+?)", re.escape(words))
            if m := re.fullmatch(pattern, text):
                best, found = size, _filled(other, m.groupdict())
    return found or text


def _filled(words: str, values: Mapping[str, object]) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), words)


def phrase(words: str, **values) -> Phrase:
    """``words`` with ``values`` in its blanks. Tests read each ``phrase("...")``: it's in every language."""
    out = Phrase(_filled(words, values))
    out.words, out.values = words, values
    return out


def about(label: str, what: str) -> Phrase:
    """A line of the report: the part's name, and what happened to it."""
    return phrase("{label}: {what}", label=label, what=what)


def together(between: str, texts: Iterable[str]) -> Phrase:
    """Several texts in one, with ``between`` between them."""
    values = {f"v{i}": x for i, x in enumerate(texts)}
    return phrase(between.join("{%s}" % k for k in values), **values)


def why(e: BaseException) -> str:
    """What went wrong: the system's own words, or Craft Conductor's (a phrase, or an error's text that the
    page's translations have as it is)."""
    if e.args and isinstance(e.args[0], Phrase):
        return e.args[0]
    return getattr(e, "strerror", None) or phrase(str(e))


# ------------------------------------------------------------------ what's chosen, what's planned
@dataclass
class Choices:
    """The tick boxes: what is deleted besides the program, its settings and its system changes.
    All off: servers, backups, exports and games are kept; the backup lock key is deleted unless
    ``keep_lockbox_key``."""
    servers: bool = False
    backups: bool = False
    exports: bool = False
    games: bool = False
    keep_lockbox_key: bool = False


@dataclass
class Outcome:
    """What doing one part came to, as plain-language lines. ``tried``: the real places of what was deleted, or
    couldn't be; ``leads``: a line of ``manual`` that says nothing was deleted at a place, that place, and the line for
    when something in it was."""
    removed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    manual: list[str] = field(default_factory=list)
    tried: list[Path] = field(default_factory=list)
    leads: dict[str, tuple[Path, str]] = field(default_factory=dict)

    def add(self, other: Outcome) -> None:
        for mine, theirs in ((self.removed, other.removed), (self.failed, other.failed), (self.manual, other.manual), (self.tried, other.tried)):
            mine += theirs
        self.leads.update(other.leads)


class Runner(Protocol):
    """Everything that changes the computer. ``run`` returns the exit code (``elevated``: with
    administrator rights, DECLINED when the prompt is answered No; ``detached``: started and left
    running, 0 once it has started).

    A runner may also have these (``SystemRunner`` does; a runner without one gets the cautious
    answer noted, never the real computer):

    * ``firewall_rules() -> list[str] | None``: the names of Craft Conductor's own Windows Firewall
      rules (None: they couldn't be read; without it, as None);
    * ``program_rules(programs) -> list[str] | None``: the names of the other Windows Firewall rules for
      exactly these program files, which Windows made itself (None: they couldn't be read; without it,
      as none);
    * ``registry_has(key) -> bool``: an ``HKCU\\...`` key is there (without it: taken as there);
    * ``router_remove(ports) -> [(port, protocol, why)]``: take these port mappings back on the router
      (UPnP), returning the ones it refused; raises when no router answers (without it: the ports are
      listed for the person);
    * ``stop_process(pid, exe) -> bool``: stop that process if it's still that program (without it:
      listed for the person);
    * ``launcher_running(key) -> bool | None``: that launcher ("minecraft", "prism") is open (None:
      can't be told; without it, or None, it's taken as open, and its games are listed instead);
    * ``write_text(path, text)``: replace a launcher's file whole (a temporary file, then a swap), to
      take Craft Conductor's installations out of it (without it: listed for the person);
    * ``tailscale_serving(exe) -> bool | None``: Tailscale Serve has something on HTTPS port 443 (None:
      can't be told; without it, taken as on);
    * ``own_unit() -> str | None``: the systemd unit this process runs in ("craft_conductor.service"
      when the control panel runs as its background service; without it, None): that unit is
      disabled without being stopped, so the uninstall isn't stopped half-way (R15);
    * ``remove_empty_folder(path)``: remove a folder only if it's empty (without it: the empty folder
      stays).
    """

    def run(self, argv: list[str], *, elevated: bool = False, detached: bool = False) -> int: ...

    def delete_tree(self, path: Path) -> None: ...

    def delete_file(self, path: Path) -> None: ...

    def registry_delete(self, key: str) -> None: ...


@dataclass
class Part:
    """One thing Craft Conductor added. ``action``: what will happen, in plain words; ``paths``: the
    exact files and folders deleted (or kept); ``manual``: what the person must do themselves;
    ``known``: the places ``paths`` must stay inside (checked again when deleting); ``user_home``:
    the person's home folder, never deleted (None: this account's); ``remove``: the part's own work,
    instead of deleting ``paths``; ``per_server``: each server's folder -> what of that server this
    part would delete (its folders, its own backups), kept when that server didn't stop (``run``);
    ``emptied``: folders removed after ``paths`` only if that left them empty (a server folder added
    from elsewhere: never deleted whole); ``system_ok``: paths exempt from the system-folder rule (only
    this account's Java folder in ProgramData: see ``refusal``); ``above``: a folder, and the one above
    it (or itself) from where no link may be on the way to what's in it; ``keep`` and ``whole``: what
    stays, see ``_carve``; ``leads``: the links whose places ``manual`` names already; ``links``: the ones among ``paths``
    that go, and only they; ``look``: what the games that stay lead to, looked at right before deleting (``_played_through``)."""
    key: str
    label: str
    present: bool
    action: str
    paths: list[Path] = field(default_factory=list)
    manual: str | None = None
    kept: bool = False
    known: list[Path] = field(default_factory=list)
    user_home: Path | None = None
    remove: Callable[[Runner], Outcome] | None = field(default=None, repr=False, compare=False)
    look: Callable[[list[Path]], tuple[list[tuple[Path, Path]], Phrase | None]] | None = field(default=None, repr=False, compare=False)
    per_server: dict[Path, list[Path]] = field(default_factory=dict)
    emptied: list[Path] = field(default_factory=list)
    system_ok: list[Path] = field(default_factory=list)
    above: list[tuple[Path, Path]] = field(default_factory=list)
    keep: list[Path] = field(default_factory=list, repr=False)
    whole: list[Path] = field(default_factory=list, repr=False)
    leads: list[Path] = field(default_factory=list)
    links: list[Path] = field(default_factory=list)


@dataclass
class Report:
    """What was done, as plain-language lines."""
    removed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    manual: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)

    def said(self, translations: Mapping[str, str]) -> Report:
        """The report in the language of ``translations`` (none: English)."""
        return Report(*([said(x, translations) for x in getattr(self, f.name)] for f in dataclasses.fields(self)))

    def as_text(self, translations: Mapping[str, str] | None = None) -> str:
        t, r = translations or {}, self.said(translations or {})
        lines = [phrase("Craft Conductor uninstall report").said(t), ""]
        for title, items in ((phrase("Removed"), r.removed), (phrase("Kept"), r.kept), (phrase("Couldn't be removed"), r.failed),
                             (phrase("Left for you to do"), r.manual)):
            if items:
                lines += [f"{title.said(t)}:", *(f"  - {x}" for x in items), ""]
        if not r.removed:
            lines += [phrase("Nothing was removed.").said(t), ""]
        return "\n".join(lines)


# ------------------------------------------------------------------ where things really are
def _plain(path: str) -> str:
    """``path`` without the ``\\\\?\\`` Windows lets a path begin with."""
    if os.name == "nt" and path.startswith("\\\\?\\"):
        rest = path[4:]
        return "\\\\" + rest[4:] if rest[:4].upper() == "UNC\\" else rest if rest[1:2] == ":" else path
    return path


class _Real:
    """Files and folders by where they really are. One folder has many names: through a link, in short, with ``\\\\?\\``
    before it, or as this computer's own share (``\\\\localhost\\C$``), so it goes by its real path and by its number on its
    disk. Each is looked at once: this is for one plan, or for one part being deleted."""

    def __init__(self) -> None:
        self._seen: dict[str, tuple[Path, frozenset]] = {}
        self._around: dict[tuple[str, bool], frozenset] = {}
        self._listed: dict[str, tuple[list[str], list[str], bool]] = {}
        self.failed: dict[str, OSError] = {}   # the folders that ``tree`` couldn't look in

    def _look(self, path: Path | str) -> tuple[Path, frozenset]:
        if (got := self._seen.get(str(path))) is None:
            try:
                real = Path(_plain(os.path.realpath(path)))
            except OSError:  # (a link that can't be followed now)
                real = _leads_to(str(path)) or Path(os.path.abspath(path))
            names: set = {os.path.normcase(real).rstrip("\\/") or os.sep}
            try:
                st = os.stat(path)
            except (OSError, ValueError):
                st = None
            if st is not None and stat.S_ISDIR(st.st_mode):
                names |= {(st.st_dev, st.st_ino)} if st.st_ino else set()
            elif real.parent != real:  # (a file by its folder and its name: one file may be in two folders)
                names |= {(x, os.path.normcase(real.name)) for x in self.names(real.parent)}
            got = self._seen[str(path)] = (real, frozenset(names))
        return got

    def real(self, path: Path | str) -> Path:
        return self._look(path)[0]

    def names(self, path: Path | str) -> frozenset:
        """What it goes by."""
        return self._look(path)[1]

    def around(self, path: Path | str, written: bool = False) -> frozenset:
        """What it and every folder it's in go by; ``written``: also the folders on the way to it as written."""
        if (got := self._around.get((str(path), written))) is None:
            real, full = self.real(path), Path(os.path.abspath(path))
            got = frozenset().union(*map(self.names, (path, *real.parents, *(full.parents if written else ()))))
            self._around[str(path), written] = got
        return got

    def same(self, a: Path | str, b: Path | str) -> bool:
        return bool(self.names(a) & self.names(b))

    def inside(self, child: Path | str, parent: Path | str) -> bool:
        return bool(self.around(child) & self.names(parent))

    def entry(self, path: Path | str) -> set:
        """What ``path`` itself goes by, also when it's a link: its folder and its name there."""
        path = Path(os.path.abspath(path))
        return {(x, os.path.normcase(path.name)) for x in self.names(path.parent)}

    def tree(self, top: Path | str, skip: Iterable[str] = (), deep: bool = True) -> Iterator[tuple[str, list[str], bool]]:
        """``top`` and (``deep``) every folder in it, but not through links nor in the folders ``skip``: each with the links
        in it, and whether a backup is."""
        todo = [str(top)]
        while todo:
            folder = todo.pop()
            if folder not in self._listed:
                self._listed[folder] = _look_in(folder, self.failed)
            inside, links, backups = self._listed[folder]
            yield folder, links, backups
            todo += [f for f in inside if os.path.normcase(f) not in skip] if deep else []


def _look_in(folder: Path | str, failed: dict[str, OSError] | None = None) -> tuple[list[str], list[str], bool]:
    """The folders in ``folder``, its links and junctions, and whether a backup is in it: by its listing alone. (One that's
    there and can't be looked at goes in ``failed``.)"""
    from . import backup
    inside, links, backups = [], [], False
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                # (on Windows the listing has this already; elsewhere only a symlink is a link)
                if e.is_symlink() or (os.name == "nt" and folders.link_stat(e.stat(follow_symlinks=False))):
                    links.append(e.path)
                elif e.is_dir(follow_symlinks=False):
                    inside.append(e.path)
                else:
                    backups = backups or e.name.endswith(backup.SUFFIX)
    except (FileNotFoundError, NotADirectoryError):
        pass
    except OSError as e:
        if failed is not None:
            failed[str(folder)] = e
    return inside, links, backups


class Looked:
    """What was found in the folders of the games (``_played_through``): they may hold ten thousands of folders, and the list,
    the question's count and the next tick all need it. Only the links are kept, and they're used again for ``KEEP`` seconds;
    not when a folder couldn't be looked in, as it may be all right the next time. Whoever shows the list has one of these. It's
    never used for the deleting: right before each part everything is looked at anew (``delete_paths``)."""
    KEEP = 30.0

    def __init__(self) -> None:
        self._found: dict[tuple[str, bool], tuple[float, list[str]]] = {}
        self._one = threading.Lock()   # (two lists asked for at once: the second one waits for what the first one finds)

    def links(self, top: str, deep: bool, skip: Iterable[str], failed: dict[str, OSError]) -> list[str]:
        """The links right in ``top`` and (``deep``) in every folder in it, but not in the folders ``skip`` in there. What
        couldn't be looked at goes in ``failed``."""
        with self._one:
            self._found = {k: v for k, v in self._found.items() if time.monotonic() - v[0] < self.KEEP}
            wrong: dict[str, OSError] = {}
            if (top, deep) in self._found:
                links = self._found[top, deep][1]
            else:
                links, todo = [], [top]
                while todo:
                    inside, found, _ = _look_in(todo.pop(), wrong)
                    links += found
                    todo += inside if deep else []
                if not wrong:
                    self._found[top, deep] = time.monotonic(), links
        within = os.path.join(os.path.normcase(top), "")
        out = tuple(os.path.join(x, "") for x in skip if x.startswith(within))
        # (what's gone since then is no reason to keep anything)
        failed.update((x, e) for x, e in wrong.items() if not os.path.join(os.path.normcase(x), "").startswith(out) and not _gone(x))
        return [x for x in links if not os.path.normcase(x).startswith(out)] if out else list(links)


def _gone(path: str) -> bool:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    except OSError:
        pass
    return False


# ------------------------------------------------------------------ the safety rules
def _same(a: Path | str, b: Path | str) -> bool:
    return locations._norm(a) == locations._norm(b)


def _drive_top(real: Path) -> bool:
    return real.parent == real or not os.path.splitdrive(str(real))[1].strip("\\/")


def _holds_system(real: Path) -> bool:
    """``real`` holds a system folder (it's above the Windows folder, Program Files, /usr...)."""
    if os.name == "nt":
        found = [os.environ[v] for v in locations._WINDOWS_SYSTEM if os.environ.get(v)]
    else:
        found = [p for p in (*locations._POSIX_SYSTEM, *locations._POSIX_SYSTEM_ITSELF) if p != "/"]
    return any(locations.inside(p, real) for p in found)


def _lex(path: Path | str) -> str:
    """``path`` as written (made full, ``..`` worked out), not followed through links."""
    return os.path.normcase(os.path.abspath(path)).rstrip("\\/") or os.sep


def _lex_inside(child: Path | str, parent: Path | str) -> bool:
    c, p = _lex(child), _lex(parent)
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def link_on_the_way(path: Path, known: Iterable[Path]) -> Path | None:
    """The first link or junction from a known place that holds ``path`` (as written) down to
    ``path`` itself, the place included: nothing is deleted through one (ruling R10). Folders above
    the place may be links (a home folder on another drive)."""
    p = Path(os.path.abspath(path))
    for k in known:
        if not _lex_inside(p, k):
            continue
        n = len(p.parts) - len(Path(os.path.abspath(k)).parts)
        for step in (*reversed(list(p.parents)[:n]), p):
            try:
                if folders.link_stat(os.lstat(step)):
                    return step
            except OSError:
                continue
    return None


def _leads_to(link: str) -> Path | None:
    """Where a link or junction leads, by its own word when Windows can't follow it now (None: not even that)."""
    for ask in (os.path.realpath, os.readlink):
        try:
            return Path(_plain(ask(link)))
        except OSError:
            continue
    return None


def _leads_elsewhere(top: Path, real: _Real | None = None, files: bool = False) -> list[tuple[Path, Path]]:
    """The links and junctions to folders (``files``: and to files) in the folder ``top``, each with where it
    leads when that's outside ``top``: deleting ``top`` takes only the link (a world kept on another drive,
    say, also one that isn't plugged in now)."""
    here = _plain(os.path.realpath(top))
    return sorted((Path(link), target) for _, links, _ in (real or _Real()).tree(top) for link in links
                  if (target := _leads_to(link)) and (files or not os.path.isfile(target)) and not _lex_inside(target, here))


def _broad(path: Path, real: _Real, homes: list[Path]) -> bool:
    """It may hold anything: a whole drive, or a folder with a system folder or one of ``homes`` in it."""
    return _drive_top(path) or _holds_system(path) or any(real.inside(h, path) for h in homes)


def _led_to(tops: Iterable[Path], real: _Real, homes: list[Path], skip: Iterable[str] = (),
            looked: Looked | None = None) -> list[tuple[Path, Path]]:
    """The links among ``tops`` and in them (not in the folders ``skip``) with where each leads, and those in there in turn:
    a server's own mods in another server's folder, say. One that leads to a folder with one of ``homes`` in it says nothing
    about what else is there. Of a ``_broad`` one only what's right in it is looked at. ``looked``: what was found there
    before."""
    out: dict[str, tuple[Path, Path]] = {}
    links = [str(p) for p in tops if _is_link(p)]
    todo = [(os.path.realpath(p), skip) for p in tops if str(p) not in links]
    while links or todo:
        for link in links:
            target = _leads_to(link)
            if target and _lex(target) not in out and os.path.exists(target) and not any(real.inside(h, target) for h in homes):
                out[_lex(target)] = (Path(link), target)
                todo.append((str(target), ()))
        links = []
        if todo and os.path.isdir((step := todo.pop(0))[0]):
            deep = not _broad(real.real(step[0]), real, homes)
            links = (looked.links(step[0], deep, step[1], real.failed) if looked is not None else
                     [x for _, found, _ in real.tree(*step, deep=deep) for x in found])
    return list(out.values())


def _lead(link: Path, target: Path, some: bool = False) -> Phrase:
    """``some``: something in ``target`` goes by way of its own. (Of the person's home folder and the Craft Conductor folder,
    or what holds them, that isn't said: it says nothing about what's left there.)"""
    if some:
        return phrase("{link} leads to {target} (a link or junction), and nothing else was deleted there", link=link, target=target)
    return phrase("{link} leads to {target} (a link or junction), and nothing was deleted there; "
                  "delete it yourself if you don't want it any more", link=link, target=target)


def _nowhere(path: Path) -> Path | None:
    """The link or junction on the way to ``path`` that leads nowhere now (to a drive that isn't plugged in, say)."""
    path = Path(os.path.abspath(path))
    if os.path.exists(path):
        return None
    return next((p for p in (*reversed(path.parents), path) if _is_link(p) and not os.path.exists(p)), None)


PROGRAM_DATA = r"C:\ProgramData"  # (Windows' ProgramData when the environment doesn't say: tests set their own)


def _program_data() -> Path:
    """Windows' ProgramData folder (every account's), as this process sees it."""
    return Path(os.environ.get("ProgramData") or PROGRAM_DATA)


def _system_exempt(path: Path, system_ok: Iterable[Path]) -> bool:
    """``path`` is exactly one of ``system_ok`` and sits right in the real ProgramData (as written and
    as it really is): this account's own Java folder there (``_java_part``), the only folder in a
    system folder that's ever deleted."""
    if not any(_lex(path) == _lex(ok) for ok in system_ok):
        return False
    data, parent = _program_data(), Path(os.path.abspath(path)).parent
    return _lex(parent) == _lex(data) and locations._norm(parent) == locations._norm(data)


def _dangerous(path: Path, home: Path, system_ok: Iterable[Path] = ()) -> str | None:
    """Why ``path`` is never deleted wherever it came from: a drive root, the person's home folder or
    one holding it, a system folder (None: none of those). ``system_ok``: the one folder in ProgramData
    that may be (``_system_exempt``); it still mustn't hold a system folder."""
    try:
        is_dir = stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        is_dir = True
    real = Path(_plain(os.path.realpath(path)))
    if _drive_top(real):
        return phrase("it's the top of a drive")
    if locations.inside(home, real):
        return phrase("it's your home folder, or holds it")
    if is_dir and ((locations.is_system(real) and not _system_exempt(path, system_ok)) or _holds_system(real)):
        return phrase("it's a system folder")
    return None


def refusal(path: Path, home: Path, known: Iterable[Path], system_ok: Iterable[Path] = (), above: Iterable[Path] = ()) -> str | None:
    """Why ``path`` mustn't be deleted (None: it may be). ``home``: the person's home folder;
    ``system_ok``: see ``_dangerous`` (only the system-folder rule is relaxed, only for that exact path);
    ``above``: see ``Part``."""
    path, known, system_ok = Path(path), list(known), list(system_ok)
    if not path.is_absolute():
        return phrase("it isn't a full path")
    try:
        st: os.stat_result | None = os.lstat(path)
    except FileNotFoundError:
        st = None
    except OSError as e:
        return phrase("it can't be looked at ({why})", why=why(e))
    if st is not None and folders.link_stat(st):
        return phrase("it's a link or junction, so what it leads to isn't Craft Conductor's")
    if danger := _dangerous(path, home, system_ok):
        return danger
    holding = [k for k in known if _lex_inside(path, k)]
    real = os.path.realpath(path)
    if not any(locations.inside(real, k) for k in holding):
        return phrase("it isn't one of Craft Conductor's places")
    if link := link_on_the_way(path, [*holding, *above]):
        return phrase("it's reached through a link or junction ({link})", link=link)
    return None


def safe_to_delete(path: Path, home: Path, known: list[Path]) -> bool:
    """``path`` may be deleted: not a link or junction, not ``home`` (the person's home folder) or a
    folder holding it, not a drive root or a system folder, and inside one of ``known``."""
    return refusal(path, home, known) is None


# ------------------------------------------------------------------ what's here (read without a Hub)
def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _executable() -> str:
    return sys.executable


def _prefix() -> str:
    return sys.prefix


def _system() -> str:
    return {"Windows": "windows", "Darwin": "darwin"}.get(osinfo.system(), "linux")


def _env(env: Mapping[str, str], name: str) -> str:
    """``env[name]``, ignoring case (Windows' own variables are)."""
    for key, value in env.items():
        if key.upper() == name.upper():
            return value
    return ""


def _user_home(env: Mapping[str, str]) -> Path:
    names = ("USERPROFILE", "HOME") if _system() == "windows" else ("HOME", "USERPROFILE")
    for name in names:
        if _env(env, name):
            return Path(_env(env, name))
    return Path.home()


def _server_toml(root: Path) -> dict:
    try:
        data = tomllib.loads(configmod.read_text(root / configmod.CONFIG_NAME))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _table_dir(root: Path, data: dict, table: str, default: str, key: str = "dir") -> Path:
    """A folder a server's craft-conductor.toml names (``[server] dir``, ``[backups] dir``,
    ``[downloads] manual_dir``), as written (not followed through links: a link isn't deleted)."""
    t = data.get(table)
    value = t.get(key, default) if isinstance(t, dict) else default
    return Path(os.path.abspath(root / (value if isinstance(value, str) and value else default)))


def _strictly_inside(child: Path, parent: Path) -> bool:
    """``child`` is inside ``parent`` (as written), and isn't ``parent`` itself."""
    return _lex_inside(child, parent) and _lex(child) != _lex(parent)


def _backup_files(folder: Path) -> list[Path]:
    """What Craft Conductor writes in a backups folder (backup.py, snapshots.py, areas.py): its backups,
    their notes, unfinished ones and its record of their checks. Nothing else there is its own."""
    from . import areas, backup
    try:
        entries = sorted(folder.iterdir()) if _plain_dir(folder) else []
    except OSError:
        return []
    out = []
    for e in entries:
        n = e.name
        try:
            is_dir = stat.S_ISDIR(os.lstat(e).st_mode)
        except OSError:
            continue
        if not is_dir and (n.endswith((backup.SUFFIX, backup.SUFFIX + ".json", ".part"))
                           or n in (areas.CHECKS, areas.CHECKS + ".tmp", backup.DOWNLOADED, backup.DOWNLOADED + ".tmp")):
            out.append(e)
    return out


def _is_link(path: Path) -> bool:
    try:
        return folders.link_stat(os.lstat(path))
    except OSError:
        return False


def _plain_dir(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and not folders.link_stat(st)


def _empty(folder: Path) -> bool:
    try:
        return _plain_dir(folder) and not any(folder.iterdir())
    except OSError:
        return False


@dataclass
class Inventory:
    """Everything read about a Craft Conductor home, for the part builders."""
    home: Path
    state_dir: Path
    user_home: Path
    choices: Choices
    env: Mapping[str, str]
    runner: Runner | None
    hub: dict                          # hub.json (hub.read_hub_file)
    places: dict                       # where servers, backups and exports are kept (locations.read)
    servers: dict[str, Path]           # the servers Craft Conductor manages, by id
    configs: dict[str, dict]           # each server's craft-conductor.toml ({} when it can't be read)
    # What stays, whatever part it's in the way of (``_carve``):
    keep: list[Path] = field(default_factory=list)   # what nothing deleted may take with it
    whole: list[Path] = field(default_factory=list)  # where nothing is deleted at all: behind a link, by where that really is
    led: list[tuple[Path, Path]] = field(default_factory=list)  # each link in something that's kept, and where it leads (``stay``)
    older: list[Path] = field(default_factory=list)  # the folders with backups that no settings name (``find_older``)
    asked: frozenset[str] = frozenset()              # what the tick boxes ask to delete, before what stays is taken out
    behind: list[tuple[Path, Path]] = field(default_factory=list)  # each of those links, and the folder (as written) it hides
    real: _Real = field(default_factory=_Real)
    launchers: _Launchers | None = None              # what's in the launchers on this computer
    unseen: Phrase | None = None                     # what's said when a game that stays may lead to anything ticked (``_played_through``)

    def own_folder(self, sid: str) -> bool:
        """The server's folder is Craft Conductor's own: it's in the servers place (Hub.delete_server's
        rule), so it's deleted whole. Any other (the home folder, a folder added from elsewhere) may hold
        the person's own files too."""
        root = self.servers[sid]
        return _lex(root.parent) == _lex(self.places["servers"]) and not _same(root, self.home)

    def game_of(self, sid: str) -> Path:
        """The server's server folder (``[server] dir``), as written."""
        return _table_dir(self.servers[sid], self.configs[sid], "server", "server")

    def pieces_of(self, sid: str) -> list[Path]:
        """What the servers part deletes of one server (Hub.delete_server's rule): its folder when it's
        Craft Conductor's own (``own_folder``); otherwise only the server's own pieces inside its folder
        (its server folder, manual downloads folder, craft-conductor.toml, lock file and state folder,
        not the home's), and the folder itself afterwards only if that left it empty. Its backups are
        the backups part's. A server folder outside the server's folder is never deleted (``outside_of``)."""
        root = self.servers[sid]
        if self.own_folder(sid):
            return _existing([root])
        inside = [self.game_of(sid), _table_dir(root, self.configs[sid], "downloads", "manual-downloads", "manual_dir"),
                  root / configmod.CONFIG_NAME, root / "craft-conductor.lock.json"]
        if not _same(root, self.home):
            inside.append(root / configmod.STATE_DIR)
        return _existing(p for p in inside if _strictly_inside(p, root))

    def outside_of(self, sid: str) -> list[Path]:
        """The server's server folder when it isn't inside the server's own folder: listed for the
        person, never deleted (it may be their Documents folder)."""
        root, game = self.servers[sid], self.game_of(sid)
        inside = _lex_inside(game, root) if self.own_folder(sid) else _strictly_inside(game, root)
        return [] if inside else _existing([game])

    def added_roots(self) -> list[Path]:
        """The server folders that aren't Craft Conductor's own, nor the home: never deleted whole (only
        removed once empty), and kept from every other part."""
        return [r for sid, r in self.servers.items() if not self.own_folder(sid) and not _same(r, self.home)]

    def above(self) -> list[tuple[Path, Path]]:
        """Each server's folder, and where a link on the way to it is looked for from: the servers place, and for one added
        from elsewhere the outermost folder above it. (The Craft Conductor folder and the person's home folder, and
        what's above them, may be links, and so may what's above a place the person chose: each is one folder to its owner.)"""
        place = self.places["servers"]
        out = [(place, place), *((r, r) for r in self.servers.values())]
        for root in map(Path, map(os.path.abspath, self.added_roots())):
            base = next((h for h in (self.home, self.user_home) if _strictly_inside(root, h)), Path(root.anchor))
            out.append((root, Path(*root.parts[:len(Path(os.path.abspath(base)).parts) + 1])))
        return out

    def find_links(self) -> None:
        """What's reached through a link or junction stays (R10), and all that's really in there with it, whatever name it goes
        by (#643). Then two entries that are one folder are one server (the one through a link, when there is one)."""
        roots, places = list(self.servers.values()), [p for p in (self.places[k] for k in locations.KINDS) if p is not None]
        starts = [*places, *roots, *(self.raw_backup_dir(sid) for sid in self.servers),
                  *(f for sid in self.servers if (f := self.copy_folder_of(sid)) is not None)]
        from_here = set().union(*(self.real.entry(p) for p in starts))

        def links(path: Path) -> list[Path]:
            """The links on the way to ``path``, from a place or a server's folder that holds it."""
            steps = [*reversed(path.parents), path]
            first = next((i for i, step in enumerate(steps) if self.real.entry(step) & from_here), len(steps))
            return [step for step in steps[first:] if _is_link(step)]
        found = {root: [(link, root)] for root, start in self.above() if (link := link_on_the_way(root, [start]))}
        self.behind = [x for xs in found.values() for x in xs]
        for path in (*starts, *self.server_pieces(), *self.backup_dirs(), *self.copy_dirs(), *_export_members(self.places["exports"])):
            for link in links(Path(os.path.abspath(path))):
                if not any(_lex(link) == _lex(folder) for _, folder in self.behind):
                    self.behind.append((link, link))
        self.whole = [self.real.real(folder) for _, folder in self.behind]
        one: dict[str, Path] = {}
        for sid in sorted(self.servers, key=lambda sid: self.servers[sid] not in found):
            if not any(self.real.same(self.servers[sid], r) for r in one.values()):
                one[sid] = self.servers[sid]
        self.servers = {sid: root for sid, root in self.servers.items() if sid in one}

    def through(self, path: Path) -> tuple[Path, Path] | None:
        """The link ``path`` really lies behind, and its name by way of that link (None: behind none)."""
        for link, folder in self.behind:
            if self.real.inside(path, folder):
                real = self.real.real(path)
                rest = next((real.relative_to(p) for p in (real, *real.parents) if self.real.same(p, folder)), None)
                return link, path if rest is None or _lex_inside(path, folder) else folder / rest
        return None

    def going(self) -> dict[str, Path]:
        """The servers deleted when they're ticked: not one behind a link or junction (R10)."""
        return {sid: root for sid, root in self.servers.items() if not self.through(root)}

    def world_of(self, sid: str) -> Path | None:
        from . import world
        try:
            level = world.level_dir(self.game_of(sid))
            return level if level.is_dir() else None
        except (world.WorldError, OSError):
            return None

    def servers_in(self, paths: list[Path]) -> list[str]:
        """The servers (ids) that go when ``paths`` do."""
        return [sid for sid, root in self.servers.items() if any(self.real.inside(root / configmod.CONFIG_NAME, p) for p in paths)]

    def worlds_in(self, paths: list[Path]) -> int:
        """How many worlds go when ``paths`` do (one that two servers share counts once)."""
        found: list[Path] = []
        for level in filter(None, map(self.world_of, self.servers)):
            if any(self.real.inside(level / "level.dat", p) for p in paths) and not any(self.real.same(level, x) for x in found):
                found.append(level)
        return len(found)

    def missing(self) -> list[Path]:
        """The server folders added from elsewhere that aren't found now."""
        from . import hub as hubmod
        return [r for r in hubmod.extra_roots(self.hub) if str(r) not in self.hub.get("hidden", []) and not os.path.exists(r)]

    def nowhere(self, folders_: Iterable[Path | None], *others: Path) -> list[str]:
        """What to say of the links that lead nowhere now, to a drive that isn't plugged in, say: on the way to one of
        ``folders_`` or ``others``, or in one of ``folders_``."""
        held = [f for f in folders_ if f is not None]
        links = _existing(link for p in (*held, *others, *(e for f in held for e in _entries(f))) if (link := _nowhere(p)))
        return [_lead(link, self.real.real(link)) for link in links]

    def server_pieces(self) -> list[Path]:
        return _existing(p for sid in self.servers for p in self.pieces_of(sid))

    def raw_backup_dir(self, sid: str) -> Path:
        """The server's backups folder (``[backups] dir``), as written."""
        return _table_dir(self.servers[sid], self.configs[sid], "backups", "backups")

    def find_older(self, going: Iterable[Path]) -> list[Path]:
        """The backups that no server's settings name, when backups are kept: in a server's own backups folder, when it has
        another by now (#652), and anywhere in the folders ``going``, under any name (#656: it was changed by hand, or the
        settings can't be read)."""
        named = [*self.raw_backup_dirs(), *(p for sid in self.servers for b in (False, True) for p in self.copies_of(sid, b))]
        java = os.path.join(configmod.STATE_DIR, "java") + os.sep  # (a download of Java that was cut off is a .tar.gz too)
        found = [f for root in self.servers.values() if _look_in(f := root / "backups")[2]]
        found += [Path(f) for top in filter(_plain_dir, going) for f, _, backups in self.real.tree(top) if backups and java not in f
                  and not any(self.real.inside(f, n) and self.real.inside(n, top) for n in named)]
        for f in found:
            if not any(self.real.same(f, x) for x in (*named, *self.older)):
                self.older.append(f)
        return [p for f in self.older for p in ([f] if _is_link(f) else _whole_or_each(f, [*_backup_files(f), *map(Path, _look_in(f)[1])]))]

    def stay(self, paths: list[Path]) -> None:
        """``paths`` are kept, and with them what the links in them lead to, wherever that is (#656)."""
        self.keep += paths
        self.led += _led_to(paths, self.real, [self.user_home, self.home], self.asked)

    def staying(self, key: str) -> tuple[list[Path], list[Path], list[tuple[Path, Path]]]:
        """What stays in the way of the part ``key``: ``keep``, ``whole`` and ``led``. (What a link hides stays from the places'
        parts; the settings, say, never go by way of one. And the program goes, whatever leads to the folder it's in.)"""
        led = [] if key == "program" else self.led
        return ([*self.keep], [*self.whole], led) if key in PLACES else ([*self.keep, *self.whole], [], led)

    def without_kept(self, key: str, paths: list[Path]) -> tuple[list[Path], list[Phrase]]:
        """``paths`` of the part ``key`` without what stays (``_carve``), and what to say of what stays only because a link in
        something that's kept leads to it."""
        keep, whole, led = self.staying(key)
        links = {str(link) for link, _ in led}
        paths = _carve(paths, [k for k in keep if str(k) not in links], whole, self.user_home, self.real)
        held, said = _held_by_links(paths, led, self.real)
        return _carve(paths, keep, [*whole, *held], self.user_home, self.real), said

    def backup_dir_of(self, sid: str) -> list[Path]:
        """What the backups part deletes of one server's backups folder: the folder whole when it's
        inside the server's folder (and doesn't hold its server folder) or is ``<backups place>/<id>``;
        otherwise only the backups in it (``_backup_files``), as the folder may be one the person
        pointed it at with their own files in it."""
        root, folder, place = self.servers[sid], self.raw_backup_dir(sid), self.places["backups"]
        if ((_strictly_inside(folder, root) and not _lex_inside(self.game_of(sid), folder))
                or (place is not None and _lex(folder) == _lex(Path(place) / sid))):
            return _existing([folder])
        return _existing([folder] if _is_link(folder) else _whole_or_each(folder, _backup_files(folder)))  # (a link: listed for the person)

    def raw_backup_dirs(self) -> list[Path]:
        return _existing(self.raw_backup_dir(sid) for sid in self.servers)

    def copy_folder_of(self, sid: str) -> Path | None:
        """The server's backup copy folder (``[backups] copy_to``), if it has one."""
        b = self.configs[sid].get("backups")
        text = str(b.get("copy_to") or "").strip() if isinstance(b, dict) else ""
        folder = Path(text).expanduser() if text else None
        return folder if folder is not None and folder.is_absolute() else None

    def copies_of(self, sid: str, before: bool = False) -> list[Path]:
        """The server's own folders in its backup copy folder: only those whose mark says they're that
        server's (backup.copy_out), never the copy folder itself. (Found through a link too: what's
        behind one is then listed for the person, not deleted.) ``before``: the ones from before its folder
        was reached through a link instead, whose mark (backup.copy_owner) is by where it was then."""
        from . import backup
        folder = self.copy_folder_of(sid)
        try:
            entries = sorted(folder.iterdir()) if folder is not None and folder.is_dir() else []
        except OSError:
            entries = []
        root, out = self.servers[sid], []
        moved = self.hub.get("copy_owners") or {}
        mine = {backup.copy_owner(root, moved)}
        if before:
            was = {os.path.normcase(p.resolve() / root.relative_to(p)) for p in root.parents}
            # (path_mark: a deleted server's that was here before this one, #761)
            mine = ({hashlib.sha256(x.encode("utf-8")).hexdigest()[:32] for x in was} - mine - set(moved.values())
                    - {backup.path_mark(root)})
        for entry in entries:
            try:
                if entry.is_dir() and (entry / backup.COPY_OWNER).read_text(encoding="utf-8").strip() in mine:
                    out.append(entry)
            except (OSError, UnicodeDecodeError):
                continue
        return _existing(out)

    def not_its_copies(self, sid: str) -> dict[Path, list[Path]]:
        """The server's own folders in its backup copy folder that also have copies it didn't make itself (another
        computer's, backup.note_copy): what stays in each, which is everything but its own copies (#781)."""
        from . import backup
        made, out = backup.copies_made(self.servers[sid], "folder"), {}
        for folder in self.copies_of(sid) if made is not None else []:
            inside = _entries(folder)
            if any(p.name.endswith(backup.SUFFIX) and p.name not in made for p in inside):
                out[folder] = [p for p in inside if p.name.removesuffix(".json") not in made]
        return out

    def backups_of(self, sid: str) -> list[Path]:
        return _existing([*self.backup_dir_of(sid), *self.copies_of(sid)])

    def backup_dirs(self) -> list[Path]:
        return _existing(p for sid in self.servers for p in self.backup_dir_of(sid))

    def copy_dirs(self) -> list[Path]:
        return _existing(p for sid in self.servers for p in self.copies_of(sid))

    def key_file(self) -> Path:
        return self.state_dir / lockbox.KEY_FILE


def _existing(paths: Iterable[Path]) -> list[Path]:
    """The ones that are there, each once."""
    out: list[Path] = []
    for p in paths:
        if os.path.lexists(p) and not any(_lex(p) == _lex(q) for q in out):
            out.append(p)
    return out


def _entries(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def _whole_or_each(folder: Path | None, members: list[Path], empty_too: bool = False) -> list[Path]:
    """``[folder]`` when it holds only ``members`` and its README (an empty one only when
    ``empty_too``: Craft Conductor's own default place), else ``members`` themselves: a folder the
    person chose may hold things of theirs too (their Documents folder, say)."""
    if folder is None or not _plain_dir(folder):
        return members
    try:
        entries = list(folder.iterdir())
    except OSError:
        return members
    if not entries and not empty_too:
        return members
    if all(e.name == README or any(_lex(e) == _lex(m) for m in members) for e in entries):
        return [folder, *(m for m in members if not _lex_inside(m, folder))]
    return members


def _held_by_links(paths: list[Path], led: list[tuple[Path, Path]], real: _Real) -> tuple[list[Path], list[Phrase]]:
    """What stays of ``paths`` only because a link in something that's kept leads to it (``led``), and what to say of it."""
    held: list[tuple[Path, Path]] = []
    going = [p for p in paths if not _is_link(p)]
    for link, target in sorted(led, key=lambda x: len(x[1].parts)):
        if any(real.inside(target, p) or real.inside(p, target) for p in going) and not any(real.inside(target, t) for _, t in held):
            held.append((link, target))
    return [t for _, t in held], [
        phrase("{path} wasn't deleted, because {link} is kept and leads to it (a link or junction)", path=t, link=x) for x, t in held]


def _carve(paths: Iterable[Path], keep: list[Path], whole: list[Path], home: Path, real: _Real) -> list[Path]:
    """``paths`` without what stays, the one rule of what isn't deleted: by where it really is, a path that is
    a kept one (``keep``, ``whole``) or in a ``whole`` one is left out, and one that holds any of them is replaced by its
    entries (again around it). (What a ``keep`` one holds may go: the backups of a kept server, say.) A path that's never
    deleted (a drive root, the home folder, a system folder) is never opened up either, nor is a link: it stays as it is,
    and is refused when its turn comes."""
    kept = frozenset().union(*map(real.names, keep))
    behind = frozenset().union(*map(real.names, whole))
    on_the_way = frozenset().union(*(real.around(k, written=True) for k in (*keep, *whole)))

    def carved(paths: Iterable[Path]) -> list[Path]:
        out: list[Path] = []
        for p in paths:
            if real.names(p) & kept or real.around(p) & behind:
                continue
            if _dangerous(p, home) or _is_link(p) or not real.names(p) & on_the_way:
                out.append(p)
            elif _plain_dir(p):  # (one that can't be opened up is kept whole)
                out += carved(_entries(p))
        return out
    return carved(paths)


def _found(home: Path) -> tuple[dict, dict, dict[str, Path]]:
    """hub.json, the places, and the servers Craft Conductor manages in this home (by id)."""
    from . import hub as hubmod  # (heavy: only when planning)
    data = hubmod.read_hub_file(home / configmod.STATE_DIR)
    places = locations.read(data, home)
    return data, places, hubmod.discover_servers(home, data, places["servers"])


def servers_of(home: Path) -> dict[str, Path]:
    """The servers ``plan(home, ...)`` sees, by id: their folders are what ``stop_servers`` returns
    for the ones still running."""
    return _found(Path(home))[2]


def game_dir(root: Path) -> Path:
    """A server's own server folder (``[server] dir`` in its craft-conductor.toml, read only)."""
    return _table_dir(root, _server_toml(root), "server", "server")


def _inventory(home: Path, choices: Choices, env: Mapping[str, str], runner: Runner | None, looked: Looked | None = None,
               through: bool = True) -> Inventory:
    """``through``: the games are looked through for links, if anything with worlds goes."""
    state_dir = home / configmod.STATE_DIR
    data, places, servers = _found(home)
    inv = Inventory(home=home, state_dir=state_dir, user_home=_user_home(env), choices=choices, env=env, runner=runner,
                    hub=data, places=places, servers=servers, configs={sid: _server_toml(r) for sid, r in servers.items()})
    inv.find_links()
    # (never taken with a folder around them: a server folder added from elsewhere, which may hold the
    # person's own files, and a server's server folder outside its folder, which may be their Documents)
    inv.keep += [*inv.added_roots(), *(p for sid in inv.servers for p in inv.outside_of(sid))]
    going = inv.going() if choices.servers else {}
    exports, goes = _export_members(places["exports"]), [state_dir, *(p for sid in going for p in inv.pieces_of(sid))]
    asked = [*goes, *([*inv.backup_dirs(), *inv.copy_dirs()] if choices.backups else []), *(exports if choices.exports else [])]
    inv.asked = frozenset(os.path.normcase(os.path.realpath(p)) for p in asked)
    # (a server that stays though they're ticked is behind a link)
    inv.stay([p for sid, root in inv.servers.items() if sid not in going
              for p in (root, *inv.pieces_of(sid), inv.game_of(sid), inv.world_of(sid)) if p is not None])
    if not choices.servers:
        inv.stay([places["servers"]])
    if not choices.backups:
        inv.stay([*([places["backups"]] if places["backups"] else []), *inv.raw_backup_dirs(), *inv.backup_dirs(),
                  *inv.copy_dirs(), *inv.find_older(goes)])
    else:
        inv.stay([p for sid in inv.servers for stays in inv.not_its_copies(sid).values() for p in stays])
    if not choices.exports:
        inv.stay([places["exports"], *exports])
    if choices.keep_lockbox_key:
        inv.keep.append(inv.key_file())
    inv.whole += [p for sid in inv.servers for p in inv.copies_of(sid, before=True)]  # (listed for the person)
    inv.launchers = _launchers(inv)
    minecraft, prism = inv.launchers.minecraft, inv.launchers.in_prism
    if not choices.games:
        inv.stay([*minecraft.keep, *prism.keep])
    if through and (choices.servers or choices.backups or choices.exports or choices.games and (minecraft.paths or prism.paths)):
        led, inv.unseen = _played_through(inv, [*minecraft.paths, *minecraft.keep, *prism.paths], looked)
        inv.led += led
    return inv


# ------------------------------------------------------------------ the parts
def _place_part(inv: Inventory, key: str, label: str, ticked: bool, paths: list[Path], known: list[Path],
                deleted: Callable[[list[Path]], str], kept: str, per_server: dict[Path, list[Path]] | None = None,
                notes: list[str] | None = None, emptied: list[Path] | None = None) -> Part:
    """A part made of folders in places (servers, backups, exports). Ticked: what stays is carved out
    (``_carve``), and what of it is behind a link or junction (R10) is listed for the person, with ``notes`` (what else
    is left for them); ``deleted``: what's said of the paths that go; ``emptied``: folders removed afterwards if that
    left them empty."""
    present = bool(paths or notes)
    known = [k for k in known if k is not None]
    manual, action = None, kept
    if ticked:
        links, left = [], []

        def stays(p: Path) -> bool:
            """``p`` is behind a link: that's said, once."""
            if link := link_on_the_way(p, known):
                if not any(_lex(link) == _lex(x) for x in links):
                    links.append(link)
                return True
            # (a server is named by its folder, and a backup by the one it's in)
            named = next((r for r in per_server or {} if key == "servers" and _lex_inside(p, r)), p if os.path.isdir(p) else p.parent)
            if not (got := inv.through(named) or inv.through(p)):
                return False
            line = phrase("{path} is reached through a link or junction ({link}), so it wasn't deleted; "
                          "delete it yourself if you don't want it", path=got[1], link=got[0])
            left.extend([line] if line not in left else [])
            return True
        paths, held = inv.without_kept(key, [p for p in paths if not stays(p)])
        paths = [p for p in paths if not (_is_link(p) and stays(p))]
        left += held
        if links:
            these = ", ".join(str(x) for x in links)
            manual = about(label, phrase("{links} is a link or junction, so nothing was deleted through it; delete what's in it "
                                         "yourself if you don't want it any more", links=these) if len(links) == 1 else
                           phrase("{links} are links or junctions, so nothing was deleted through them; delete what's in them "
                                  "yourself if you don't want it any more", links=these))
        action = deleted(paths)
        if links or left or notes and not paths:
            action = _not_all(action)
        if paths and inv.unseen:   # (what leads to them can't be told, so they all stay)
            left, paths, action = [*left, inv.unseen], [], phrase("listed for you: {what}", what=kept)
        manual = _with(label, manual, [*left, *(notes or [])]) if present else None
    home = inv.user_home
    guards = {root: [p for p in pieces if not _dangerous(p, home)] for root, pieces in (per_server or {}).items()}
    return Part(key=key, label=label, present=present, action=action if present else phrase("nothing here"),
                paths=paths, manual=manual, kept=present and not ticked,
                known=[k for k in known if not _dangerous(k, home)], user_home=home, per_server=guards,
                emptied=[e for e in (emptied or []) if ticked and present and not _dangerous(e, home)], above=inv.above(),
                look=partial(_played_through, inv))


def _not_all(action: str) -> Phrase:
    return phrase("{deleted} (not what's behind a link or junction: see what's left for you to do)", deleted=action)


def _with(label: str, manual: str | None, lines: list[str]) -> str | None:
    """What's left for the person, with ``lines`` after it."""
    if not lines:
        return manual
    return together("; ", [manual, *lines] if manual else [about(label, lines[0]), *lines[1:]])


def _export_members(folder: Path) -> list[Path]:
    """What in the exports folder is Craft Conductor's (as hub._exports_plan moves them): each
    server's folder of exports, and exports kept at the top."""
    try:
        entries = sorted(folder.iterdir()) if folder.is_dir() else []
    except OSError:
        return []
    out = []
    for x in entries:
        try:
            if x.name.endswith(".craft-conductor.zip") and not x.is_dir():
                out.append(x)
            elif x.is_dir():
                # A server's folder of exports goes whole; a folder of the person's own that an export was
                # put in keeps their files: only the exports in it go.
                out += _whole_or_each(x, sorted(e for e in x.glob("*.craft-conductor.zip") if not e.is_dir()))
        except OSError:
            continue
    return out


def _exports_part(inv: Inventory) -> Part:
    folder = inv.places["exports"]
    members = _export_members(folder)
    paths = _existing(_whole_or_each(folder, members, empty_too=_lex(folder) == _lex(locations.defaults(inv.home)["exports"])))
    return _place_part(inv, "exports", phrase("Exports"), inv.choices.exports, paths, [folder],
                       lambda going: phrase("deleted: the exports folder and every export in it")
                       if len(going) == 1 and _lex(going[0]) == _lex(folder)
                       else phrase("deleted: every export in {folder} (your other files there stay)", folder=folder),
                       phrase("kept in {folder}", folder=folder), notes=inv.nowhere([folder]) if inv.choices.exports else None)


def _backups_part(inv: Inventory) -> Part:
    dirs, copies, folder = inv.backup_dirs(), inv.copy_dirs(), inv.places["backups"]
    paths = _existing(_whole_or_each(folder, dirs) + copies)
    older = {p: root for sid, root in inv.servers.items() for p in inv.copies_of(sid, before=True)}
    if not inv.choices.backups:
        paths = [p for p in _existing([*paths, *inv.older]) if not _empty(p)]  # (no backup in it: nothing is kept there, #816)
    where = ", ".join(str(p) for p in _existing([*paths, *older])) or "-"
    copy_folders = [f for sid in inv.servers if (f := inv.copy_folder_of(sid)) is not None]
    dead = inv.nowhere(copy_folders, *([folder] if folder else []), *(d for sid in inv.servers if not _is_link(d := inv.raw_backup_dir(sid))))
    others = [phrase("{folder} also has copies of backups that aren't known to be this server's own (another "
                     "computer's, say), so they weren't deleted; delete them yourself if you don't want them", folder=f)
              for f in dict.fromkeys(f for sid in inv.servers for f in inv.not_its_copies(sid))]
    return _place_part(inv, "backups", phrase("Backups"), inv.choices.backups, paths,
                       [*inv.raw_backup_dirs(), *dirs, *copies, *copy_folders, folder],
                       lambda going: phrase("deleted: every server's backups (and their copies in the backup copy folder) (your other "
                                            "files in a backups folder stay)") if copies else
                       phrase("deleted: every server's backups (your other files in a backups folder stay)"),
                       phrase("kept in {folder}", folder=where), {root: inv.backups_of(sid) for sid, root in inv.servers.items()},
                       notes=[phrase("{path} has copies of the backups of the server in {root}, made before that folder was reached "
                                     "through a link or junction, so it wasn't deleted; delete it yourself if you don't want it",
                                     path=p, root=root) for p, root in older.items()] + (dead + others if inv.choices.backups else []))


def _servers_part(inv: Inventory) -> Part:
    folder, going = inv.places["servers"], inv.going()
    ours = _lex(folder) == _lex(locations.defaults(inv.home)["servers"])
    # (a server that's a link stays, and the servers folder with it: it's listed for the person)
    stay = _existing(p for sid in inv.servers if sid not in going for p in inv.pieces_of(sid)) if inv.choices.servers else []
    dead = inv.nowhere([folder], *inv.missing()) if inv.choices.servers else []
    pieces = [p for p in inv.server_pieces() if p not in stay]
    paths = [*_whole_or_each(folder, pieces, empty_too=ours), *stay]
    added, hollow = inv.added_roots(), []
    if not inv.choices.backups:   # (a backups folder that's kept with none in it: it goes afterwards, and what it's in, if they're empty then)
        for sid, root in going.items():
            if _strictly_inside(b := inv.raw_backup_dir(sid), root) and _empty(b):
                hollow += [p for p in (b, *b.parents) if _lex_inside(p, root) and not _same(p, inv.home)]
        hollow += [folder] if hollow and ours else []
    notes = [phrase("{folder} is the server folder of the server in {root} but isn't inside that server's own folder, so it "
                    "wasn't deleted (it may hold your own files); delete it yourself if you don't want it", folder=game, root=root)
             for sid, root in inv.servers.items() for game in inv.outside_of(sid)]

    def deleted(paths: list[Path]) -> Phrase:
        n = len(inv.servers_in(paths))
        text = phrase("deleted: {n} server and their worlds" if n == 1 else "deleted: {n} servers and their worlds", n=n)
        if added or any(_same(r, inv.home) for r in inv.servers.values()):
            text = phrase("{deleted} (in a server folder Craft Conductor didn't make, only its own files: your other files there "
                          "stay)", deleted=text)
        return text
    return _place_part(inv, "servers", phrase("Servers and worlds"), inv.choices.servers, paths,
                       [folder, *inv.servers.values(), *pieces], deleted,
                       phrase("kept in {folder}", folder=", ".join(str(p) for p in paths) or "-"),
                       {root: inv.pieces_of(sid) for sid, root in inv.servers.items()}, notes=notes + dead,
                       emptied=[*hollow, *(r for r in added if r not in hollow)])


def _lockbox_part(inv: Inventory) -> Part:
    key = inv.key_file()
    present = os.path.lexists(key)
    keep = inv.choices.keep_lockbox_key
    return Part(key="lockbox", label=phrase("Backup lock key"), present=present,
                action=(phrase("nothing here") if not present else
                        phrase("kept in {file}, so Craft Conductor installed here again can open your kept backups' locked parts",
                               file=key) if keep else
                        phrase("deleted: the locked parts of backups you keep (passwords, keys, IP bans, logs) won't open "
                               "anywhere afterwards; the rest of each backup still restores")),
                paths=[key] if present else [], kept=present and keep, known=[key], user_home=inv.user_home)


def _state_part(inv: Inventory) -> Part:
    state = inv.state_dir
    present = os.path.lexists(state)
    extras = []
    if _plain_dir(state / "java"):  # (behind a link they stay, and where that leads is said: ``plan``)
        extras.append(phrase("the shared Java"))
    if not _is_link(state / "tools") and any((state / "tools" / n).exists() for n in ("cloudflared", "cloudflared.exe")):
        extras.append(phrase("the downloaded cloudflared"))
    what = together(", ", [phrase("Craft Conductor's settings (hub.json), passwords and sessions, phones, passkeys, people, logs "
                                  "and caches"), *extras])
    if inv.choices.keep_lockbox_key:
        what = phrase("{what} (not the backup lock key)", what=what)
    java = state / "java"
    return Part(key="state", label=phrase("Settings and state"), present=present,
                action=phrase("deleted: {what}", what=what) if present else phrase("nothing here"),
                paths=[state] if present else [], known=[state], user_home=inv.user_home,
                # (#403: a server still running may be running on the shared Java: it stays with that server)
                per_server={root: [java] for root in inv.servers.values()} if os.path.lexists(java) else {})


def _java_part(inv: Inventory) -> Part:
    """Windows: the shared Java Craft Conductor downloaded into ProgramData for this account (java.py's
    ``_plain_store``, when its own folder's name had letters Java can't use). Only that exact folder, and
    only when it's a plain folder this account owns: never another account's of that name, never one
    found by a pattern. Read only (private.own_folder would make it, and change its permissions)."""
    label = phrase("Shared Java")
    if _system() != "windows":
        return _absent("java", label, inv)
    from . import private
    try:
        me = private.account_sid()
        folder = Path(_env(inv.env, "ProgramData") or PROGRAM_DATA) / f"craft-conductor-java-{me}"
        mine = bool(me) and _plain_dir(folder) and private._owner_sid(str(folder)) == me
    except Exception:  # (this account or the folder's owner can't be told: it isn't taken as this account's)
        mine = False
    if not mine:
        return _absent("java", label, inv)
    return Part(key="java", label=label, present=True,
                action=phrase("deleted: the Java Craft Conductor downloaded for this account ({folder})", folder=folder),
                paths=[folder],
                known=[folder], user_home=inv.user_home, system_ok=[folder],
                per_server={root: [folder] for root in inv.servers.values()})  # (a server still running may use it)


def _windows_delete_later(exe: Path, env: Mapping[str, str]) -> list[str] | None:
    """The command that deletes the Windows program once it has closed (a running program can't delete
    itself, and Windows refuses to delete a program file while any process runs it): a cmd started
    without a window tries to delete it every 2 seconds for up to 10 minutes, and stops as soon as it's
    gone. Trying the file, not waiting for a process id: a one-file build's file is held by its
    bootloader (this process's parent), and the control panel's exit can take minutes (a server that
    doesn't stop is given its stop time). Then the leftovers of an update. None when cmd would change
    the paths (a % in them)."""
    from . import selfupdate
    system32 = PureWindowsPath(_env(env, "SystemRoot") or r"C:\Windows") / "System32"
    files = [exe, *(p for p in (selfupdate.old_binary(exe), selfupdate.failed_binary(exe)) if p.is_file())]
    if any(c in str(p) for p in (system32, *files) for c in '%"') or " " in str(system32):
        return None
    tries = (f'(for /l %i in (1,1,{DELETE_TRIES}) do @if exist "{exe}" (del /f /q "{exe}" >nul 2>&1 & '
             f'if exist "{exe}" {system32}\\PING.EXE -n 3 127.0.0.1 >nul))')
    targets = " ".join(f'"{p}"' for p in files)
    return [str(system32 / "cmd.exe"), "/d", "/s", "/c", f'"{tries} & del /f /q {targets} >nul 2>&1"']


DELETE_TRIES = 300  # (every 2 seconds: 10 minutes)


def _program_part(inv: Inventory) -> Part:
    label = phrase("The program")
    base = dict(key="program", label=label, present=True, user_home=inv.user_home)
    if _env(inv.env, "CRAFT_CONDUCTOR_CONTAINER"):
        return Part(**base, action=phrase("listed: {what}", what=phrase("it runs in Docker, which this can't remove from inside")),
                    manual=phrase("On the computer running Docker: docker rm -f craft-conductor, then "
                                  "docker rmi ghcr.io/silverwrx03/craft-conductor (and docker volume rm for its /data volume, "
                                  "if you don't want to keep it)"))
    if not _frozen():
        pipx = any(part.lower() == "pipx" for part in Path(_prefix()).parts)
        command = "pipx uninstall craft-conductor" if pipx else "python -m pip uninstall craft-conductor"
        return Part(**base, action=phrase("listed: {what}", what=phrase("it was installed with {tool}", tool="pipx" if pipx else "pip")),
                    manual=phrase("Remove the program: {command}", command=command))
    exe = Path(_executable())
    if _system() != "windows":
        return Part(**base, action=phrase("deleted: {what}", what=exe), paths=[exe], known=[exe])
    argv = _windows_delete_later(exe, inv.env)
    by_hand = phrase("Delete {file} once Craft Conductor has closed", file=exe)
    if argv is None:
        return Part(**base, action=phrase("listed: {what}", what=phrase("delete {file} yourself once Craft Conductor has closed",
                                                                        file=exe)), manual=by_hand)

    def remove(runner: Runner) -> Outcome:
        no = refusal(exe, inv.user_home, [exe])
        if no:
            return Outcome(failed=[about(label, phrase("{path} wasn't deleted ({why})", path=exe, why=no))])
        code = runner.run(argv, detached=True)
        if code != 0:
            return Outcome(failed=[about(label, phrase("the command to delete {file} didn't start (error {code})", file=exe, code=code))],
                           manual=[by_hand])
        return Outcome(removed=[about(label, phrase("{file} is deleted once Craft Conductor has closed", file=exe))],
                       manual=[about(label, phrase("if {file} is still there 10 minutes after Craft Conductor has closed, "
                                                   "delete it yourself", file=exe))])
    return Part(**base, action=phrase("deleted once Craft Conductor has closed: {file}", file=exe), paths=[exe], known=[exe],
                remove=remove)


# ------------------------------------------------------------------ the system parts
def _ask(inv: Inventory, question: str, *args, default=None):
    """The runner's answer to something only the computer can tell (it changes nothing); ``default``
    when there's no runner, it can't answer, or answering failed."""
    fn = getattr(inv.runner, question, None)
    if not callable(fn):
        return default
    try:
        return fn(*args)
    except Exception:  # (can't tell: the cautious default)
        return default


def _absent(key: str, label: str, inv: Inventory) -> Part:
    return Part(key=key, label=label, present=False, action=phrase("nothing here"), user_home=inv.user_home)


def _tailscale_part(inv: Inventory) -> Part:
    from . import tailscale
    label = phrase("Tailscale Serve")
    tunnels = inv.hub.get("tunnels")
    saved = tunnels.get("tailscale") if isinstance(tunnels, dict) else None
    exe = tailscale.exe() if isinstance(saved, dict) else None
    if not exe:
        return _absent("tunnels", label, inv)  # (never set up, or Tailscale isn't installed any more)
    if _ask(inv, "tailscale_serving", exe) is False:  # (#415: switched off already, e.g. `tailscale serve reset`)
        return _absent("tunnels", label, inv)
    funnel = bool(saved.get("funnel"))
    *first, last = tailscale.unserve_commands(funnel)
    by_hand = "; ".join("tailscale " + " ".join(args) for args in (*first, last))
    who = phrase("your devices and the internet (Funnel)" if funnel else "your devices on Tailscale")

    def remove(runner: Runner) -> Outcome:
        for args in first:
            runner.run([exe, *args])
        code = runner.run([exe, *last])
        if code != 0 and _ask(dataclasses.replace(inv, runner=runner), "tailscale_serving", exe) is False:
            return Outcome(removed=[about(label, phrase("it was already switched off"))])  # (nothing to do)
        if code != 0:
            return Outcome(failed=[about(label, phrase("Tailscale didn't switch it off (error {code})", code=code))],
                           manual=[phrase("Switch off Tailscale Serve: {command}", command=by_hand)])
        return Outcome(removed=[about(label, phrase("switched off the control panel's address for {who}", who=who))])
    return Part(key="tunnels", label=label, present=True,
                action=phrase("switched off: the control panel's address for {who} (the Tailscale app itself stays)", who=who),
                user_home=inv.user_home, remove=remove)


def _cloudflare_part(inv: Inventory) -> Part:
    from . import tunnels
    label = phrase("Cloudflare quick tunnel")
    found = tunnels.recorded_cloudflared(inv.state_dir / "tools")
    if found is None:
        return _absent("tunnels", label, inv)
    pid, exe = found
    by_hand = phrase("If cloudflared (process {pid}) is still running, end it (Windows: Task Manager; elsewhere: {command})",
                     pid=pid, command=f"kill {pid}")

    def remove(runner: Runner) -> Outcome:
        stop = getattr(runner, "stop_process", None)
        if not callable(stop):
            return Outcome(manual=[by_hand])
        if stop(pid, exe):
            return Outcome(removed=[about(label, phrase("stopped (the control panel is off the internet)"))])
        return Outcome()  # (it had closed already)
    return Part(key="tunnels", label=label, present=True,
                action=phrase("stopped, if it's still running (the downloaded cloudflared goes with the settings)"),
                user_home=inv.user_home, remove=remove)


def _tunnels_parts(inv: Inventory) -> list[Part]:
    return [_tailscale_part(inv), _cloudflare_part(inv)]


def _recorded_mappings(inv: Inventory) -> list[tuple[int, str]]:
    """The port mappings Craft Conductor made on the router, as hub.json recorded them (``upnp.mapped``)."""
    u = inv.hub.get("upnp")
    mapped = u.get("mapped") if isinstance(u, dict) else None
    out: list[tuple[int, str]] = []
    for x in mapped if isinstance(mapped, list) else []:
        if (isinstance(x, list) and len(x) == 2 and type(x[0]) is int and 1 <= x[0] <= 65535
                and x[1] in ("TCP", "UDP") and (x[0], x[1]) not in out):
            out.append((x[0], x[1]))
    return out


def _ports(ports: Iterable[tuple]) -> str:
    return ", ".join(f"{p[1]} {p[0]}" for p in ports)


def _router_part(inv: Inventory) -> Part:
    label = phrase("Router port forwarding")
    mapped = _recorded_mappings(inv)
    if not mapped:
        return _absent("router", label, inv)

    def left(ports: list[tuple], reason: str) -> str:
        return about(label, phrase("your router may still forward {ports} to this computer ({why}); remove it in the router's "
                                   "settings (port forwarding, or UPnP)" if len(ports) == 1 else
                                   "your router may still forward {ports} to this computer ({why}); remove them in the router's "
                                   "settings (port forwarding, or UPnP)", ports=_ports(ports), why=reason))

    def remove(runner: Runner) -> Outcome:
        ask = getattr(runner, "router_remove", None)
        if not callable(ask):
            return Outcome(manual=[left(mapped, phrase("the router wasn't asked"))])
        try:
            refused = list(ask(mapped))
        except Exception as e:  # (no router answered, or the network failed)
            return Outcome(manual=[left(mapped, phrase(str(e)) if str(e) else phrase("no router answered"))])
        no = {(r[0], r[1]) for r in refused}
        out = Outcome()
        done = [m for m in mapped if m not in no]
        if done:
            out.removed.append(about(label, phrase("took back {ports}", ports=_ports(done))))
        if refused:
            reasons = sorted({str(r[2]) for r in refused if len(r) > 2 and r[2]})
            out.manual.append(left(refused, together("; ", map(phrase, reasons)) if reasons else phrase("the router refused")))
        return out
    return Part(key="router", label=label, present=True,
                action=phrase("taken back through the router (UPnP): {ports}", ports=_ports(mapped)), user_home=inv.user_home,
                remove=remove)


FIREWALL_BY_HAND = phrase("run `craft-conductor firewall remove` while Craft Conductor is still installed, or later, in "
                          "PowerShell as administrator: Remove-NetFirewallRule -Group 'Craft Conductor'")


def _our_programs(inv: Inventory) -> list[str]:
    """The program files the uninstall deletes that Windows may have made firewall rules for (#407): the
    program itself (a Windows download) and the Java programs Craft Conductor downloaded."""
    out = [str(Path(_executable()))] if _frozen() else []
    stores = [inv.state_dir / "java"]
    try:
        from . import private
        if me := private.account_sid():
            stores.append(Path(_env(inv.env, "ProgramData") or PROGRAM_DATA) / f"craft-conductor-java-{me}")
    except Exception:  # (this account can't be told: only the home's own Java)
        pass
    for store in stores:
        if not _plain_dir(store):
            continue
        for top, dirs, files in os.walk(store):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(top, d))]
            out += [os.path.join(top, f) for f in files if f.lower() in ("java.exe", "javaw.exe")]
    return out


def _firewall_part(inv: Inventory) -> Part:
    from . import firewall
    label = phrase("Windows Firewall rules")
    if _system() != "windows":
        return _absent("firewall", label, inv)
    rules = _ask(inv, "firewall_rules")
    programs = _our_programs(inv)
    # (#407: the rules Windows made itself for Craft Conductor's program and its Java; a runner that can't
    # be asked: taken as none)
    theirs = _ask(inv, "program_rules", programs, default=[]) if programs else []
    if isinstance(rules, list) and not rules and isinstance(theirs, list) and not theirs:
        return _absent("firewall", label, inv)
    names = [str(r) for r in rules] if isinstance(rules, list) else None
    gone_with = programs if theirs is None or theirs else []
    script = (firewall.remove_script(names, gone_with) if names is not None
              else firewall.remove_group_script(gone_with))
    from .desktop import windows_powershell
    argv = [windows_powershell(), "-NoProfile", "-NonInteractive", "-EncodedCommand",
            base64.b64encode(script.encode("utf-16-le")).decode("ascii")]
    what = (phrase('Craft Conductor\'s rules (the group "Craft Conductor"), if there are any') if names is None
            else ", ".join(names))
    if theirs:
        what = phrase("{rules}; and the rules Windows made for Craft Conductor's program and its Java: {names}" if what else
                      "the rules Windows made for Craft Conductor's program and its Java: {names}",
                      rules=what, names=", ".join(dict.fromkeys(str(t) for t in theirs)))
    elif theirs is None:
        what = phrase("{rules}; and any rules Windows made for Craft Conductor's program and its Java", rules=what)

    by_hand = phrase("{commands}; and in Windows Security, Firewall & network protection, Advanced settings, Inbound Rules, delete "
                     "the rules for java.exe and craft-conductor (Windows made them; they point at deleted programs)",
                     commands=FIREWALL_BY_HAND) if gone_with else FIREWALL_BY_HAND

    def remove(runner: Runner) -> Outcome:
        try:
            code = runner.run(argv, elevated=True)
        except Exception as e:
            return Outcome(failed=[about(label, phrase(str(e)))], manual=[about(label, by_hand)])
        if code == DECLINED:
            return Outcome(manual=[about(label, phrase("still there (Windows' administrator prompt was answered No): {by_hand}",
                                                       by_hand=by_hand))])
        if code != 0:
            return Outcome(failed=[about(label, phrase("Windows couldn't remove them (error {code})", code=code))],
                           manual=[about(label, by_hand)])
        return Outcome(removed=[about(label, phrase("removed {what}", what=what))])
    return Part(key="firewall", label=label, present=True,
                action=phrase("removed, with one Windows administrator prompt: {what}", what=what), user_home=inv.user_home,
                remove=remove)


def _euid() -> int:
    return getattr(os, "geteuid", lambda: -1)()


def subprocess_runner(runner: Runner) -> Callable[..., subprocess.CompletedProcess]:
    """``runner`` shaped like ``subprocess.run``, for service.py (ruling R1): the exit code only."""
    def run(args, **_ignored) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(list(args), runner.run(list(args)), "", "")
    return run


def _our_unit(p) -> bool:
    """The unit file is there and is this home's (its folder, and for the panel its home): a unit of the
    same name for another folder is someone else's."""
    try:
        if not p.path.is_file():
            return False
        have = set(p.path.read_text(encoding="utf-8").splitlines())
    except (OSError, UnicodeDecodeError):
        return False
    need = [x for x in p.text.splitlines() if x.startswith(("WorkingDirectory=", "Environment=CRAFT_CONDUCTOR_HOME="))]
    return bool(need) and all(x in have for x in need)


def _other_units(folder: Path, ours: set[str]) -> bool:
    """Another unit is in the person's systemd user folder (or it can't be told), so lingering stays."""
    try:
        for entry in folder.iterdir():
            if entry.name in ours:
                continue
            if entry.is_dir():
                if entry.name.endswith((".wants", ".requires")) and any(x.name not in ours for x in entry.iterdir()):
                    return True
            elif entry.suffix in (".service", ".timer", ".socket", ".path", ".target", ".mount"):
                return True
    except OSError:
        return True
    return False


def _service_part(inv: Inventory) -> Part:
    from . import service
    label = phrase("Background service")
    if _system() != "linux":
        return _absent("service", label, inv)
    units, seen = [], set()
    for root, panel in [*((r, False) for r in inv.servers.values()), (inv.home, True)]:  # (the panel last)
        for system in (False, True):
            try:
                p = service.plan(root, system, panel=panel)
            except Exception:
                continue
            if _lex(p.path) not in seen and _our_unit(p):
                seen.add(_lex(p.path))
                units.append((root, panel, p))
    if not units:
        return _absent("service", label, inv)
    root_now = _euid() == 0
    own = _ask(inv, "own_unit", default=None)  # (R15: this process runs as one of them)
    user = _env(inv.env, "USER") or _env(inv.env, "LOGNAME")
    if not user:
        import getpass
        user = getpass.getuser()

    def by_hand(p) -> str:
        return about(label, phrase("{name} is a system service, which only root can remove: {command}", name=p.name,
                                   command=f"sudo systemctl disable --now {p.name} && sudo rm {p.path} && sudo systemctl daemon-reload"))

    def remove(runner: Runner) -> Outcome:
        out, gone, inside = Outcome(), [], False
        for root, panel, p in units:
            if p.system and not root_now:
                out.manual.append(by_hand(p))
                continue
            itself = panel and own == p.name  # (stopping it now would stop this uninstall half-way)
            try:
                service.uninstall(root, subprocess_runner(_without_stopping(runner) if itself else runner),
                                  system=p.system, panel=panel)
            except Exception as e:
                out.failed.append(about(label, phrase("{name} couldn't be removed ({why})", name=p.name, why=why(e))))
                if p.system:
                    out.manual.append(by_hand(p))
                continue
            out.removed.append(about(label, phrase("removed {name} ({path}); it stops when Craft Conductor closes, at the end of this"
                                                   if itself else "removed {name} ({path})", name=p.name, path=p.path)))
            inside = inside or (itself and not p.system)
            if not p.system:
                gone.append(p)
        if gone and (LINGER / user).exists() and not _other_units(gone[0].path.parent, {p.name for p in gone}):
            if inside:  # (switching lingering off can end this account's services at once: this one too)
                out.manual.append(about(label, phrase("lingering is still on for {user}; nothing of Craft Conductor's needs it any "
                                                      "more: {command}", user=user, command=f"loginctl disable-linger {user}")))
            elif runner.run(["loginctl", "disable-linger", user]) == 0:
                out.removed.append(about(label, phrase("switched off lingering for {user} (nothing else of yours needed it)", user=user)))
            else:
                out.manual.append(about(label, phrase("lingering is still on for {user}; if nothing else needs it: {command}",
                                                      user=user, command=f"sudo loginctl disable-linger {user}")))
        return out
    names = ", ".join(p.name for _, _, p in units)
    needs_root = [p.name for _, _, p in units if p.system and not root_now]
    action = phrase("removed: {names}; lingering is switched off too unless other services of yours use it", names=names)
    if needs_root:
        action = phrase("{action} (listed for you: {names} needs root)", action=action, names=", ".join(needs_root))
    return Part(key="service", label=label, present=True, action=action, user_home=inv.user_home, remove=remove)


def _without_stopping(runner: Runner) -> Runner:
    """``runner``, with `systemctl disable --now` made a plain `disable` (R15): for the control panel's
    own unit while it runs this uninstall. The rest goes through as it is."""
    class Disable:
        def __getattr__(self, name):
            return getattr(runner, name)

        def run(self, argv, **kw):
            if "disable" in argv and "--now" in argv:
                argv = [a for a in argv if a != "--now"]
            return runner.run(argv, **kw)
    return Disable()  # type: ignore[return-value]


def _invite_part(inv: Inventory) -> Part:
    from . import urlhandler
    label = phrase("Invite link handler")
    system = _system()
    if system == "windows":
        present = bool(_ask(inv, "registry_has", urlhandler.REGISTRY_KEY, default=True))
        where = urlhandler.REGISTRY_KEY
    elif system == "linux":
        entry = urlhandler.desktop_file(inv.env)
        present = os.path.lexists(entry)
        where = str(entry)
    else:
        present = False  # (macOS: there isn't one)
    if not present:
        return _absent("invite", label, inv)

    def remove(runner: Runner) -> Outcome:
        if system == "linux" and (no := refusal(entry, inv.user_home, [entry])):
            return Outcome(failed=[about(label, phrase("{path} wasn't deleted ({why})", path=entry, why=no))])
        done = urlhandler.unregister(runner, system=system, env=inv.env)
        return Outcome(removed=[about(label, phrase("removed {what}" if system == "windows" else "deleted {path}",
                                                    what=where, path=where))] if done else [])
    return Part(key="invite", label=label, present=True,
                action=phrase("removed: craft-conductor:// links stop opening Craft Conductor ({path})", path=where),
                user_home=inv.user_home, remove=remove)


# ------------------------------------------------------------------ games in launchers
# How Craft Conductor records what it sets up in a launcher (join.py, launchers.py). Play on this
# computer and single-player games go through the same page as a friend joining a server, so they're
# recorded the same way, in the launchers' own folders:
# * the Minecraft Launcher: an installation keyed "craft-conductor-<name>" in launcher_profiles.json
#   (and the Microsoft Store launcher's file), whose game folder is <.minecraft>/craft-conductor/<name>
#   with Craft Conductor's record of the files it put there (join.MANIFEST), and its own version,
#   versions/craft-conductor-<name>. Its notes are in that craft-conductor folder too: servers.json,
#   invites.json, join-running.json, the friend's extras, a Java of its own;
# * Prism Launcher: the instance "craft-conductor-<name>" in Prism's instances folder, with that
#   record in its .minecraft folder;
# * the Modrinth App and CurseForge: only a modpack file to import; the app makes the profile itself,
#   so there's no record of it, and it's listed for the person.
# Anything else (named like Craft Conductor's but not as it made it, or from before the rename) is
# listed for the person, never guessed.
GAME_PREFIX = "craft-conductor-"
OLD_PREFIX = "mcsm-"  # (Craft Conductor's name before 2026-10-01: those setups aren't recorded the same way)
GAME_NOTES = ("servers.json", "invites.json", "loaders.json", "join-running.json", "extras", ".craft-conductor")
PROFILE_BACKUP = ".craft-conductor-backup"  # (join.write_profiles' copy of the launcher's file)
LAUNCHER_PROCESSES = {  # (a launcher's program, as the process list names it, lower case; a wrong yes only lists)
    # (minecraft.exe: the Microsoft Store edition may run under that name; Bedrock's is Minecraft.Windows.exe)
    "minecraft": ("minecraftlauncher.exe", "minecraft.exe", "minecraft-launc", "minecraft.app/contents/macos/"),
    "prism": ("prismlauncher", "prism launcher.app/contents/macos/"),
}


@dataclass
class _Games:
    """What one launcher holds of Craft Conductor's games."""
    names: list[str] = field(default_factory=list)       # the recorded games, by name
    paths: list[Path] = field(default_factory=list)      # what's deleted with them
    known: list[Path] = field(default_factory=list)      # the places those are in
    keep: list[Path] = field(default_factory=list)       # the recorded games' folders (kept unless ticked)
    listed: list[str] = field(default_factory=list)      # for the person: unrecorded, unclear, or older
    worlds: list[Path] = field(default_factory=list)     # the recorded games' worlds
    stays: bool = False                                  # it all stays, as a folder couldn't be looked at (said in ``listed``)
    # the launcher's file -> Craft Conductor's installations in it (key -> (their game folder as written, name))
    edits: dict[Path, dict[str, tuple[str, str]]] = field(default_factory=dict)
    held: dict[str, list[Path]] = field(default_factory=dict)  # key -> what goes only once it's out of the file
    backups: list[Path] = field(default_factory=list)
    unread: list[Path] = field(default_factory=list)     # the launcher's files that couldn't be read (said in ``listed``)


def _in(path: str, folder: Path, exact: bool = False) -> bool:
    """``path`` (as a launcher's file wrote it) is ``folder`` (``exact``) or inside it; a path that
    isn't one (a NUL in it, say) is neither."""
    try:
        return _lex(path) == _lex(folder) if exact else _lex_inside(path, folder)
    except (ValueError, OSError):
        return False


def _names(names: Iterable[str]) -> str:
    names = list(dict.fromkeys(names))
    return (f'"{names[0]}"' if len(names) == 1 else
            phrase('"{names}" and "{name}"', names='", "'.join(names[:-1]), name=names[-1]) if names else "")


def _marked(game: Path) -> bool:
    """Craft Conductor made this game folder: its record of the files it put there is in it."""
    from .join import MANIFEST
    return _plain_dir(game) and (game / MANIFEST).is_file()


def _worlds(game: Path) -> list[Path]:
    try:
        return [e for e in (game / "saves").iterdir() if e.is_dir()]
    except OSError:
        return []


def _entries(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir()) if folder.is_dir() else []
    except OSError:
        return []


def _our_version(folder: Path) -> bool:
    """A version Craft Conductor wrote (join.write_version): its json names it."""
    try:
        data = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return _plain_dir(folder) and isinstance(data, dict) and data.get("id") == folder.name


def _not_through_links(found: _Games) -> None:
    """Nothing is deleted through a link or junction (R10): such a path is listed for the person."""
    ok = []
    for p in found.paths:
        link = link_on_the_way(p, found.known)
        if link is None:
            ok.append(p)
        else:
            found.listed.append(phrase("{path} is reached through a link or junction ({link}), so it wasn't deleted; "
                                       "delete it yourself if you don't want it", path=p, link=link))
    found.paths = ok


def _launcher_file(f: Path) -> tuple[dict, dict]:
    """What's in the launcher's file ``f``, and the installations in it; raises when that can't be read."""
    data = json.loads(f.read_text(encoding="utf-8"))
    profiles = data.get("profiles") if isinstance(data, dict) else None
    if not isinstance(profiles, dict):
        raise ValueError(phrase("it has no list of installations"))
    return data, profiles


def _minecraft_games(mc: Path) -> _Games:
    """Craft Conductor's installations in the Minecraft Launcher (``mc``: its folder), as recorded."""
    from .join import PROFILE_FILES, _SLUG
    found = _Games()
    ours, versions = mc / "craft-conductor", mc / "versions"
    files: dict[Path, dict[str, dict]] = {}
    unreadable = False
    for name in PROFILE_FILES:
        f = mc / name
        if not os.path.lexists(f):
            continue
        try:
            _, profiles = _launcher_file(f)
        except (OSError, ValueError) as e:
            unreadable = True
            found.unread.append(f)
            found.listed.append(phrase("{file} couldn't be read ({why}), so it wasn't changed and the games in {folder} stay; "
                                       "delete Craft Conductor's installations (named after its servers and games) in the "
                                       "launcher yourself if you don't want them", file=f, why=why(e), folder=ours))
            continue
        files[f] = {k: v for k, v in profiles.items() if isinstance(v, dict)}
        if os.path.lexists(backup := f.with_name(f.name + PROFILE_BACKUP)):
            found.backups.append(backup)
    recorded: set[str] = set()
    staying: list[tuple[str, str]] = []           # (name, game folder) of every installation that stays
    staying_versions: dict[str, list[str]] = {}   # version -> the installations that stay using it
    old: list[str] = []
    for f, profiles in files.items():
        for key, p in profiles.items():
            game_dir, name = p.get("gameDir"), str(p.get("name") or key)
            slug = key[len(GAME_PREFIX):] if key.startswith(GAME_PREFIX) else None
            if (slug is not None and _SLUG.fullmatch(slug) and isinstance(game_dir, str) and _in(game_dir, ours / slug, exact=True)
                    and (not os.path.lexists(ours / slug) or _marked(ours / slug))):
                found.edits.setdefault(f, {})[key] = (game_dir, name)
                found.held[key] = [ours / slug, versions / key, *found.backups]
                found.names.append(name)
                recorded.add(slug)
                continue
            if slug is not None:
                found.listed.append(phrase('the installation "{name}" ({key}) doesn\'t use the folder Craft Conductor made for it '
                                           "({folder}), so it stays; delete it in the launcher yourself if you don't want it",
                                           name=name, key=key, folder=game_dir or phrase("it uses the launcher folder itself")))
            elif key.startswith(OLD_PREFIX):
                old.append(name)
            if isinstance(game_dir, str) and game_dir:
                staying.append((name, game_dir))
            if isinstance(p.get("lastVersionId"), str):
                staying_versions.setdefault(p["lastVersionId"], []).append(name)
    named = {k[len(GAME_PREFIX):] for profiles in files.values() for k in profiles if k.startswith(GAME_PREFIX)}
    real = _Real()

    def plays_in(game_dir: str, folder: Path) -> bool:
        try:
            return real.inside(game_dir, folder)
        except (ValueError, OSError):   # (not a folder's name: a NUL in it, say)
            return False

    def ours_to_delete(slug: str) -> bool:
        """Recorded, or Craft Conductor's own with no installation left that could be using it."""
        return slug in recorded or (slug not in named and not unreadable)

    members = []
    for e in _entries(ours):
        if e.name in GAME_NOTES:
            members.append(e)
        elif not _marked(e):
            found.listed.append(phrase("{path} isn't something Craft Conductor has a record of making, so it stays", path=e))
        elif ours_to_delete(e.name):
            users = [n for n, d in staying if plays_in(d, e)]
            if users:
                found.listed.append(phrase("{folder} is also the game folder of the installation {names}, so it stays with its "
                                           "worlds", folder=e, names=_names(users)))
                continue
            members.append(e)
            found.keep.append(e)
            found.worlds += _worlds(e)
            if e.name not in recorded:
                found.names.append(e.name)  # (its installation was removed already)
    found.paths += _whole_or_each(ours, members, empty_too=True)
    for e in _entries(versions):
        if e.name.startswith(OLD_PREFIX) and _plain_dir(e):
            old.append(f"versions/{e.name}")
        slug = e.name[len(GAME_PREFIX):]
        if (not e.name.startswith(GAME_PREFIX) or not _SLUG.fullmatch(slug) or not _our_version(e)
                or not ours_to_delete(slug)):
            continue  # (only a version named as join.py names them, that it wrote)
        if users := staying_versions.get(e.name):
            if e.name[len(GAME_PREFIX):] in recorded:
                found.listed.append(phrase("{folder} is also used by the installation {names}, so it stays", folder=e,
                                           names=_names(users)))
            continue
        found.paths.append(e)
    _minecraft_loaders(found, mc, versions, staying_versions, unreadable)
    found.paths += found.backups
    if os.path.lexists(mc / "mcsm"):
        old.append(str(mc / "mcsm"))
    if old:
        found.listed.append(phrase("older setups from before Craft Conductor's rename ({names}) weren't recorded the way "
                                   "today's are, so they stay; delete them in the launcher (and their folders) yourself if you "
                                   "don't want them", names=_names(old)))
    found.known = [ours, versions, *found.backups]
    _not_through_links(found)
    return found


LOADER_VERSION = re.compile(r"(fabric-loader|quilt-loader)-.+|neoforge-.+|.+-forge-.+")  # (how loaders name theirs)


def _inherits(folder: Path) -> str | None:
    """The version a launcher version is built on (its json's ``inheritsFrom``)."""
    try:
        data = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    base = data.get("inheritsFrom") if isinstance(data, dict) else None
    return base if isinstance(base, str) else None


def _minecraft_loaders(found: _Games, mc: Path, versions: Path, staying_versions: dict[str, list[str]],
                       unreadable: bool) -> None:
    """The mod loader versions under Craft Conductor's games (#401): one it put in the launcher itself
    (join.loaders_installed) goes with them when no installation or other version that stays uses it;
    one it has no record of putting there is listed for the person (it may have been there before)."""
    from .join import loaders_installed
    recorded = set(loaders_installed(mc))
    going = [p for p in found.paths if _same(p.parent, versions)]
    bases = {p.name: _inherits(p) for p in going}
    others: dict[str, list[str]] = {}  # loader version -> the versions that stay built on it
    for e in _entries(versions):
        if not any(_same(e, g) for g in going) and (base := _inherits(e)):
            others.setdefault(base, []).append(e.name)
    for vid in sorted({b for b in bases.values() if b} | recorded):
        folder = versions / vid
        if vid.startswith(GAME_PREFIX) or not _plain_dir(folder) or folder.name != vid:
            continue
        users = [*staying_versions.get(vid, []), *(f"versions/{n}" for n in others.get(vid, []))]
        if vid not in recorded:
            if LOADER_VERSION.fullmatch(vid) and vid in bases.values() and not users:
                found.listed.append(phrase("{folder} is the mod loader Craft Conductor's games used. It has no record of putting it "
                                           "there (it may have been there before), so it stays; delete it if nothing else uses it",
                                           folder=folder))
            continue
        if users or unreadable:
            found.listed.append(phrase("{folder} (the mod loader Craft Conductor put there) is also used by {names}, so it stays",
                                       folder=folder, names=_names(users) or phrase("installations it could not read")))
            continue
        found.paths.append(folder)
        for key, base in bases.items():  # (it stays while a game built on it stays in the launcher)
            if base == vid and key in found.held:
                found.held[key].append(folder)


def _drop_profiles(f: Path, keys: dict[str, tuple[str, str]], runner: Runner) -> tuple[list[str], list[str], list[str], list[str]]:
    """Take Craft Conductor's installations ``keys`` (key -> (game folder, name) as planned) out of the launcher's
    file ``f``: only those still as planned; everything else in it stays as it was. Written whole, the way
    join.py wrote them in (a temporary file, then a swap), through the runner. Returns (the names
    removed, the keys left in, failure lines, lines for the person)."""
    by_hand = phrase("delete the installations {names} in the launcher yourself (their folders were kept)",
                     names=_names(n for _, n in keys.values()))
    try:
        if folders.link_stat(os.lstat(f)):
            raise ValueError(phrase("it's a link, so what it leads to isn't changed"))
        data, profiles = _launcher_file(f)
    except FileNotFoundError:
        return [], [], [], []  # (gone, with everything in it)
    except (OSError, ValueError) as e:
        return [], list(keys), [phrase("{file} couldn't be read ({why})", file=f, why=why(e))], [by_hand]
    gone, left, later = [], [], []
    for key, (game_dir, _name) in keys.items():
        p = profiles.get(key)
        if p is None:
            continue  # (removed already)
        name = str(p.get("name") or key) if isinstance(p, dict) else key
        if not isinstance(p, dict) or p.get("gameDir") != game_dir:
            left.append(key)
            later.append(phrase('the installation "{name}" changed after the list was made, so it stays; delete it in the '
                                "launcher yourself if you don't want it", name=name))
            continue
        gone.append(name)
        del profiles[key]
    if not gone:
        return [], left, [], later
    write = getattr(runner, "write_text", None)
    if not callable(write):
        return [], list(keys), [], [*later, phrase("{file} can't be changed from here", file=f), by_hand]
    try:
        write(f, json.dumps(data, indent=2) + "\n")
    except Exception as e:
        return [], list(keys), [phrase("{file} couldn't be written ({why})", file=f, why=why(e))], [*later, by_hand]
    return gone, left, [], later


def _launcher_now(mc: Path, found: _Games) -> tuple[list[tuple[Path, str, dict]], list[str]]:
    """Every installation in the launcher now (its file, its key, what the file says of it), and what the report says of a
    file that can't be read any more."""
    from .join import PROFILE_FILES
    now: list[tuple[Path, str, dict]] = []
    failed: list[str] = []
    for f in (mc / name for name in PROFILE_FILES):
        try:
            now += [(f, key, p) for key, p in _launcher_file(f)[1].items() if isinstance(p, dict)]
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as e:
            if f not in found.unread:   # (that one was listed, and what's deleted was chosen without it)
                failed.append(phrase("{file} couldn't be read ({why})", file=f, why=why(e)))
    return now, failed


def _still_used(found: _Games, versions: Path, stays: list[tuple[str, dict]], hold: list[Path]) -> tuple[list[Path], list[str]]:
    """What of ``found.paths`` the installations that stay (name, what the launcher's file says of each) use now, besides what's
    in ``hold``: their game folders, and their versions with what those are built on; and what the report says of it (#679)."""
    real = _Real()
    users: dict[str, tuple[Path, bool, list[str]]] = {}   # (each with whether it's a game folder, and who uses it)

    def use(folder: Path, name: str, worlds: bool) -> None:
        if os.path.lexists(folder) and any(real.inside(folder, p) for p in found.paths) and not any(real.inside(folder, h) for h in hold):
            users.setdefault(_lex(folder), (folder, worlds, []))[2].append(name)
    for name, p in stays:
        try:
            if isinstance(game := p.get("gameDir"), str) and game:
                use(next((e for e in found.keep if real.inside(game, e)), Path(game)), name, True)
        except (ValueError, OSError):  # (not a folder's name: a NUL in it, say)
            pass
        version, seen = p.get("lastVersionId"), set[str]()
        while isinstance(version, str) and version and version not in seen:
            seen.add(version)
            try:
                use(versions / version, name, False)
                version = _inherits(versions / version)
            except (ValueError, OSError):
                break
    return [folder for folder, _, _ in users.values()], [
        phrase("{folder} is also the game folder of the installation {names}, so it stays with its worlds", folder=folder, names=_names(names))
        if worlds else phrase("{folder} is also used by the installation {names}, so it stays", folder=folder, names=_names(names))
        for folder, worlds, names in users.values()]


@dataclass
class _Launchers:
    """The launchers on this computer, and Craft Conductor's games in them."""
    mc: Path                 # the Minecraft Launcher's folder
    prism: list[Path]        # Prism's own folders
    others: list[Path]       # where the Modrinth App and CurseForge keep their profiles
    minecraft: _Games
    in_prism: _Games


def _launchers(inv: Inventory) -> _Launchers:
    from . import join, launchers
    env, home = {k.upper(): v for k, v in inv.env.items()}, inv.user_home  # (the person's own folders, never this process's)
    mc, prism = join.minecraft_dir(env, home), [d for d in launchers.prism_dirs(env, home) if d.is_dir()]
    others = [*(d / "profiles" for d in launchers.modrinth_dirs(env, home)), *(d / "Instances" for d in launchers.curseforge_dirs(env, home))]
    return _Launchers(mc, prism, others, _minecraft_games(mc), _prism_games(prism))


def _played_through(inv: Inventory, going: list[Path], looked: Looked | None = None) -> tuple[list[tuple[Path, Path]], Phrase | None]:
    """The links in the folders of the games that stay, with where each leads (#684, #688): of every installation in the launcher, every
    instance in Prism and every profile in the Modrinth App and CurseForge, and of what else is in Craft Conductor's folder,
    besides what's ``going``. And what to say when a folder can't be looked at, as a link in it may lead to anything.
    .minecraft may be big, and holds the games that go too: what's right in it, right in the folders there, and right in each
    world, is looked at. Of a game folder that holds more than a game (the home folder, a whole drive), its worlds are.
    ``looked``: what was found in them before."""
    from . import launchers
    from .join import PROFILE_FILES
    mc, ours = inv.launchers.mc, inv.launchers.mc / "craft-conductor"
    real, homes = _Real(), [inv.user_home, inv.home, mc]
    gone = {os.path.normcase(os.path.realpath(p)) for p in going}
    found = [*(_entries(ours) if os.path.normcase(os.path.realpath(ours)) not in gone else []),
             *(e for d in (*map(launchers.prism_instances, inv.launchers.prism), *inv.launchers.others) for e in _entries(d))]
    for name in PROFILE_FILES:
        try:
            found += [Path(d) for p in _launcher_file(mc / name)[1].values()
                      if isinstance(p, dict) and isinstance(d := p.get("gameDir"), str) and os.path.isabs(d)]
        except (OSError, ValueError):   # (it's not there, or said already)
            continue
    tops: list[Path] = []
    for top in found:
        try:
            if os.path.normcase(os.path.realpath(top)) not in gone and os.stat(top):
                tops.append(top / "saves" if _broad(real.real(top), real, homes) else top)
        except (FileNotFoundError, NotADirectoryError, ValueError):   # (nothing's there, or it's not a folder's name)
            continue
        except OSError as e:
            real.failed[str(top)] = e
    inside, links, _ = _look_in(mc, real.failed)
    for folder in inside:
        if _lex(folder) != _lex(ours):
            worlds, here, _ = _look_in(folder, real.failed)
            links += here
            if _lex(folder) == _lex(mc / "saves"):   # (a world's data packs may be a server's)
                links += [link for world in worlds for link in _look_in(world, real.failed)[1]]
    led = _led_to([*tops, *(Path(x) for x in links if _lex(x) != _lex(ours))], real, homes, gone, looked)
    return led, next((phrase("{path} couldn't be looked at ({why}), and a link in it may lead here, so all of this stays; delete it "
                             "yourself if you don't want it", path=path, why=why(e)) for path, e in real.failed.items()), None)


def _launcher_open(runner: Runner, key: str) -> bool | None:
    """Whether that launcher is open (None: the runner can't tell, which is taken as open)."""
    fn = getattr(runner, "launcher_running", None)
    if not callable(fn):
        return None
    try:
        return fn(key)
    except Exception:
        return None


def _with_worlds(inv: Inventory, games: str, found: _Games) -> str:
    """``games`` ("the installation "Family""), with how many worlds are in them (when they go: how many go with them)."""
    paths = inv.without_kept("games", found.paths)[0]
    n = (len(found.worlds) if found.stays or not inv.choices.games else
         sum(any(inv.real.inside(w / "level.dat", p) for p in paths) for w in found.worlds))
    if not n:
        return games
    if len(found.names) == 1:
        return phrase("{games} with the {n} world in it" if n == 1 else "{games} with the {n} worlds in it", games=games, n=n)
    return phrase("{games} with the {n} world in them" if n == 1 else "{games} with the {n} worlds in them", games=games, n=n)


def _minecraft_part(inv: Inventory) -> Part | None:
    label = phrase("Minecraft Launcher games")
    mc, found, ticked = inv.launchers.mc, inv.launchers.minecraft, inv.choices.games
    if not (found.names or found.paths) and not (ticked and found.listed):
        return None
    games = _with_worlds(inv, phrase("the installation {names}" if len(found.names) == 1 else "the installations {names}",
                                names=_names(found.names)), found) if found.names else ""
    if not ticked:
        return Part(key="games", label=label, present=True, kept=True, user_home=inv.user_home,
                    action=phrase("kept: {games} in the Minecraft Launcher",
                                  games=games or phrase("what Craft Conductor set up")))
    ours = mc / "craft-conductor"
    if any(_lex(p) == _lex(ours) or p.name in GAME_NOTES for p in found.paths):
        games = (phrase("{games} and Craft Conductor's notes in {folder}", games=games, folder=ours) if games else
                 phrase("Craft Conductor's notes in {folder}", folder=ours))
    action = (phrase("deleted: {games}, from the launcher's list and its folders; your other installations stay",
                     games=games or phrase("what Craft Conductor set up"))
              if (found.names or found.paths) and not found.stays else
              phrase("listed for you: {what}", what=games or phrase("installations Craft Conductor has no record of making")))
    if found.listed and (found.names or found.paths) and not found.stays:
        action = phrase("{action} (some are listed for you: see what's left to do)", action=action)
    part = Part(key="games", label=label, present=True, action=action, paths=list(found.paths), known=found.known,
                user_home=inv.user_home, look=lambda going: _played_through(inv, [*going, *inv.launchers.in_prism.paths]))

    def remove(runner: Runner) -> Outcome:
        out = Outcome(manual=[about(label, x) for x in found.listed])
        if found.edits and _launcher_open(runner, "minecraft") is not False:
            where = ", ".join(str(p) for p in part.paths)
            todo = phrase("the Minecraft Launcher is open (or that couldn't be checked), so nothing was changed in it. Close it, "
                          "then delete the installations {names} in it (Installations, the ... button, Delete)",
                          names=_names(found.names))
            out.manual.insert(0, about(label, phrase("{todo}, and these folders: {folders}", todo=todo, folders=where)
                                       if where else todo))
            return out
        now, unread = _launcher_now(mc, found)
        if unread:   # (what's used now can't be told, so everything stays)
            out.failed += [about(label, x) for x in unread]
            if found.edits:
                out.manual.append(about(label, phrase("delete the installations {names} in the launcher yourself (their folders were kept)",
                                                      names=_names(n for keys in found.edits.values() for _, n in keys.values()))))
            return out
        left: list[str] = []
        for f, keys in found.edits.items():
            gone, kept, failed, later = _drop_profiles(f, keys, runner)
            left += kept
            now = [(at, key, p) for at, key, p in now if at != f or key not in keys or key in kept]
            out.failed += [about(label, x) for x in failed]
            out.manual += [about(label, x) for x in later]
            if gone:
                out.removed.append(about(label, phrase("took the installations {names} out of {file}", names=_names(gone), file=f.name)))
        # (what belongs to an installation still in the launcher stays: its folder, its version, the backups; and what
        # any of them uses now, as it may have been changed or made since the list was, #679)
        hold = [p for k in left for p in found.held.get(k, [])]
        used, said = _still_used(found, mc / "versions", [(str(p.get("name") or key), p) for _, key, p in now], hold)
        out.manual += [about(label, x) for x in said]
        paths = _carve(found.paths, [], [*hold, *used], inv.user_home, _Real())
        out.add(delete_paths(dataclasses.replace(part, paths=paths), runner))
        return out
    part.remove = remove
    return part


def _instance_name(folder: Path) -> str:
    from .launchers import ini_text
    try:
        for line in (folder / "instance.cfg").read_text(encoding="utf-8", errors="replace").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == "name" and (name := ini_text(value).strip()):
                return name
    except OSError:
        pass
    return folder.name


def _prism_games(dirs: Iterable[Path]) -> _Games:
    """Craft Conductor's instances in Prism (each of its data folders ``dirs``), as recorded."""
    from . import launchers
    found = _Games()
    old: list[str] = []
    for d in dirs:
        if not d.is_dir():
            continue
        instances = launchers.prism_instances(d)
        entries = _entries(instances)
        if entries:
            found.known.append(instances)
        for e in entries:
            if e.name.startswith(OLD_PREFIX):
                old.append(e.name)
            elif not e.name.startswith(GAME_PREFIX):
                continue
            elif _plain_dir(e) and _marked(e / ".minecraft"):
                found.paths.append(e)
                found.keep.append(e)
                found.names.append(_instance_name(e))
                found.worlds += _worlds(e / ".minecraft")
            else:
                found.listed.append(phrase("{folder} has no record that Craft Conductor made it, so it stays; delete it in Prism "
                                           "yourself if you don't want it", folder=e))
    if old:
        found.listed.append(phrase("older instances from before Craft Conductor's rename ({names}) weren't recorded the way "
                                   "today's are, so they stay; delete them in Prism yourself if you don't want them",
                                   names=_names(old)))
    _not_through_links(found)
    return found


def _prism_part(inv: Inventory) -> Part | None:
    label = phrase("Prism Launcher games")
    found, ticked = inv.launchers.in_prism, inv.choices.games
    if not found.paths and not (ticked and found.listed):
        return None
    games = _with_worlds(inv, phrase("the instance {names}" if len(found.names) == 1 else "the instances {names}",
                                names=_names(found.names)), found)
    if not ticked:
        return Part(key="games", label=label, present=True, kept=True, user_home=inv.user_home,
                    action=phrase("kept: {games} in Prism Launcher", games=games))
    action = (phrase("deleted: {games}; your other instances stay", games=games) if found.paths else
              phrase("listed for you: {what}", what=games if found.stays else phrase("instances Craft Conductor has no record of making")))
    if found.listed and found.paths:
        action = phrase("{action} (some are listed for you: see what's left to do)", action=action)
    part = Part(key="games", label=label, present=True, action=action, paths=list(found.paths), known=found.known,
                user_home=inv.user_home, look=partial(_played_through, inv))

    def remove(runner: Runner) -> Outcome:
        out = Outcome(manual=[about(label, x) for x in found.listed])
        if part.paths and _launcher_open(runner, "prism") is not False:
            out.manual.insert(0, about(label, phrase(
                "Prism Launcher is open (or that couldn't be checked), so nothing was deleted in it. Close it, then delete the "
                "instances {names} in it (right-click, Delete), or these folders: {folders}",
                names=_names(found.names), folders=", ".join(str(p) for p in part.paths))))
            return out
        out.add(delete_paths(part, runner))
        return out
    part.remove = remove
    return part


def _imported_part(inv: Inventory, apps: list[tuple[str, list[str]]]) -> Part | None:
    """The Modrinth App and CurseForge: Craft Conductor only gave them a modpack file to import, and the
    app made the profile itself, so there's no record of which profiles came from it: listed."""
    from . import launchers
    if not apps:
        return None
    label = phrase("Modrinth App and CurseForge games")
    named = dict(zip(("app", "other"), (launchers.LABELS[k] for k, _ in apps)))
    if not inv.choices.games:
        return Part(key="games", label=label, present=True, kept=True, user_home=inv.user_home,
                    action=phrase("kept: the profiles in the {app}" if len(apps) == 1 else
                                  "kept: the profiles in the {app} and {other}", **named))
    lines = []
    for key, made in apps:
        app = launchers.LABELS[key]
        lines.append(about(app, phrase(
            "Craft Conductor only gave it modpack files to import, and the app made the profiles itself, so Craft Conductor has "
            "no record of them and nothing was removed there; delete the ones you don't want in the {app} (single-player games "
            "Craft Conductor put there: {names}). The modpack files it saved are in your Downloads folder unless you moved them."
            if made else
            "Craft Conductor only gave it modpack files to import, and the app made the profiles itself, so Craft Conductor has "
            "no record of them and nothing was removed there; delete the ones you don't want in the {app}. The modpack files it "
            "saved are in your Downloads folder unless you moved them.", app=app, names=_names(made))))
    return Part(key="games", label=label, present=True,
                action=phrase("listed for you: {what}", what=phrase(
                    "the {app} made its profiles itself, so there's no record of them" if len(apps) == 1 else
                    "the {app} and {other} made their profiles themselves, so there's no record of them", **named)),
                user_home=inv.user_home, remove=lambda runner: Outcome(manual=list(lines)))


def _games_parts(inv: Inventory) -> list[Part]:
    """Games Craft Conductor set up in launchers (Play on this computer, single-player games, a friend's
    joined servers): only what was recorded, and only when ticked (see the notes above GAME_PREFIX)."""
    from types import SimpleNamespace
    from . import launchers, singleplayer
    env = {k.upper(): v for k, v in inv.env.items()}  # (the person's own folders, never this process's)
    home = inv.user_home
    made: list[dict] = []
    try:
        made = singleplayer.games(SimpleNamespace(state_dir=inv.state_dir))
    except Exception:
        made = []
    apps = []
    for key, dirs in (("modrinth", launchers.modrinth_dirs(env, home)), ("curseforge", launchers.curseforge_dirs(env, home))):
        names = [str(g.get("name")) for g in made if isinstance(g, dict) and key in (g.get("launchers") or [])]
        if names or any(d.is_dir() for d in dirs):
            apps.append((key, names))
    for games in (inv.launchers.minecraft, inv.launchers.in_prism) if inv.unseen and inv.choices.games else ():
        if games.paths:   # (what leads to them can't be told: they all stay, in the launcher's list too)
            games.listed, games.paths, games.edits, games.stays = [inv.unseen, *games.listed], [], {}, True
    parts = [_minecraft_part(inv), _prism_part(inv), _imported_part(inv, apps)]
    parts = [p for p in parts if p is not None]
    return parts or [_absent("games", phrase("Games in launchers"), inv)]


LISTED = (
    phrase("Tailscale and playit.gg: Craft Conductor didn't install these apps, so they stay; remove them the usual way "
           "(Windows: Settings > Apps; Mac: the Applications folder; Linux: your package manager) if you don't use them any more"),
    phrase("Paired phones: remove the control panel app from the home screen, and delete Craft Conductor's passkey in the "
           "phone's password manager"),
    phrase("Browsers: uninstall the control panel app if you installed it (the browser's apps page), and clear the control "
           "panel's site data in the browser's settings"),
    phrase("Friends' computers and computers you set up over SSH have their own Craft Conductor: uninstall it on each of them "
           "(craft-conductor uninstall)"),
    phrase("Docker: remove containers running Craft Conductor with docker rm -f, and its image with docker rmi, on the "
           "computer running Docker"),
)


def _listed_part(inv: Inventory) -> Part:
    """What Craft Conductor can't reach from here: listed for the person, never touched."""
    return Part(key="listed", label=phrase("Left for you"), present=True,
                action=phrase("listed for you: {what}", what=phrase(
                    "the Tailscale and playit.gg apps, phones, browsers, friends' and SSH computers, Docker")),
                user_home=inv.user_home, remove=lambda runner: Outcome(manual=list(LISTED)))


Builder = Callable[[Inventory], "Part | list[Part] | None"]
BUILDERS: dict[str, Builder] = {
    "tunnels": _tunnels_parts,
    "router": _router_part,
    "firewall": _firewall_part,
    "service": _service_part,
    "invite": _invite_part,
    "games": _games_parts,
    "exports": _exports_part,
    "backups": _backups_part,
    "servers": _servers_part,
    "lockbox": _lockbox_part,
    "state": _state_part,
    "java": _java_part,
    "program": _program_part,
    "listed": _listed_part,
}


def plan(home: Path, choices: Choices, *, env: Mapping[str, str] | None = None, runner: Runner | None = None,
         looked: Looked | None = None) -> list[Part]:
    """Every part, in ``ORDER``: here or not, what will happen, the exact paths. Reads the home
    (hub.json, each server's craft-conductor.toml) without starting Craft Conductor; changes nothing.
    ``runner``: for builders that ask the computer what's there (it changes nothing while planning). ``looked``: what a list
    before this one found in the games, for a short time."""
    inv = _inventory(Path(home), choices, os.environ if env is None else env, runner, looked)
    parts: list[Part] = []
    for key in ORDER:
        builder = BUILDERS.get(key)
        got = builder(inv) if builder else None
        parts += [] if got is None else [got] if isinstance(got, Part) else list(got)
    going: list[Path] = []
    for part in parts:
        part.keep, whole, led = inv.staying(part.key)
        part.whole = [*whole, *(target for _, target in led)]
        if part.present and not part.kept:
            if part.key not in PLACES:   # (those have it done already)
                part.paths, held = inv.without_kept(part.key, part.paths)
                part.action, part.manual = _not_all(part.action) if held else part.action, _with(part.label, part.manual, held)
            going += [p for p in part.paths if not _is_link(p) and not link_on_the_way(p, part.known)]   # (of a link only the link goes)
    said_already: set[str] = set()
    for part in parts:
        if part.present and not part.kept:
            if part.key == "state":  # (what stays in it has it opened up: a link in it goes, and only the link, #674)
                part.links = [p for p in part.paths if _is_link(p) and _strictly_inside(p, inv.state_dir)]
            leads = [(link, target) for p in part.paths
                     for link, target in ([(p, _leads_to(str(p)) or p)] if p in part.links else
                                          _leads_elsewhere(p, inv.real, part.key == "state") if _plain_dir(p) else [])
                     if _lex(link) not in said_already
                     and not any(inv.real.inside(target, x) or   # (all of that goes too)
                                 inv.real.inside(x, target) and any(inv.real.inside(h, target) for h in (inv.user_home, inv.home)) for x in going)]
            said_already |= {_lex(link) for link, _ in leads}
            part.leads = [link for link, _ in leads]
            part.manual = _with(part.label, part.manual, [_lead(link, target, any(inv.real.inside(x, target) for x in going))
                                                          for link, target in leads])
    return parts


# ------------------------------------------------------------------ doing it
def _looked_from(part: Part, path: Path) -> list[Path]:
    return [start for folder, start in part.above if _lex_inside(path, folder)]


def delete_paths(part: Part, runner: Runner) -> Outcome:
    """Delete a part's paths, each checked again first (``refusal``), and again around what stays (``_carve``); one that
    fails doesn't stop the others."""
    out = Outcome()
    home, real, whole = part.user_home or Path.home(), _Real(), part.whole
    if part.look is not None and (going := _carve(part.paths, part.keep, whole, home, real)):
        # (what a game that stays leads to now: a link may have been made since the list was, or since the part before this one)
        led, unseen = part.look(part.paths)
        if unseen:
            out.manual.append(about(part.label, unseen))
            return out
        held, said = _held_by_links(going, led, real)
        whole = [*whole, *held]
        out.manual += [about(part.label, x) for x in said]

    def delete(path: Path, found: bool = False) -> None:
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            return  # (gone already)
        except OSError as e:
            out.failed.append(about(part.label, phrase("{path} couldn't be looked at ({why})", path=path, why=why(e))))
            return
        if found and folders.link_stat(st):
            lead(path, real.real(path))  # (in a folder that's opened up only now: the link stays too)
            return
        # (a link that was one when the plan was made, and said to go: only the link does)
        link = folders.link_stat(st) and path in part.links and link_on_the_way(path, part.known) == path
        no = None if link else refusal(path, home, part.known, part.system_ok, _looked_from(part, path))
        if no:
            out.failed.append(about(part.label, phrase("{path} wasn't deleted ({why})", path=path, why=no)))
            return
        rest = _carve([path], part.keep, whole, home, real)
        if rest != [path]:
            for p in rest:
                delete(p, True)
            return
        folder = stat.S_ISDIR(st.st_mode) and not link
        out.tried += [] if link else [real.real(path)]
        for inner, target in _leads_elsewhere(path, files=part.key == "state") if folder else [(path, _leads_to(str(path)) or path)] if link else []:
            lead(inner, target)
        try:
            if folder:
                runner.delete_tree(path)
            else:
                runner.delete_file(path)
        except Exception as e:  # (anything: the report says so and the rest goes on)
            out.failed.append(about(part.label, phrase("{path} couldn't be deleted ({why})", path=path, why=why(e))))
            return
        out.removed.append(about(part.label, phrase("deleted {path}", path=path)))

    def lead(link: Path, target: Path) -> None:
        # (what links in it lead to stays: said, as the link itself goes, #643; ``run`` takes it back when it went after all)
        if not any(_lex(link) == _lex(x) for x in part.leads):
            line = about(part.label, _lead(link, target))
            out.manual.append(line)
            out.leads[line] = target, about(part.label, _lead(link, target, True))
    for path in part.paths:
        delete(path)
    remove_empty = getattr(runner, "remove_empty_folder", None)
    for folder in part.emptied if callable(remove_empty) else []:
        try:
            if not _plain_dir(folder) or any(folder.iterdir()) or refusal(folder, home, part.known, above=_looked_from(part, folder)):
                continue  # (something is left in it, or it's not one to remove: it stays)
            remove_empty(folder)
        except Exception:  # (it stays, which is fine: only an empty folder)
            continue
        out.removed.append(about(part.label, phrase("deleted the empty folder {folder}", folder=folder)))
    return out


Progress = Callable[[str, str, str], None]  # (part key, label, "working" | "done" | "failed" | "left" | "kept")


def _status(out: Outcome) -> str:
    """How a part ended, for the progress list: "failed" (something went wrong), "left" (nothing was
    done and it's left for the person, such as an administrator prompt answered No: #408), "done"."""
    if out.failed:
        return "failed"
    return "left" if out.manual and not out.removed else "done"


StopServers = Callable[[], "Iterable[Path | str] | None"]


def _hold_running(parts: list[Part], running: list[Path], everyone: bool) -> list[tuple[Part, list[str]]]:
    """``parts`` without what belongs to a server that's still running (R13), and what the report says of each: that
    server's folders, its own backups, and what links in them lead to stay, whichever part they're in the way of (another
    server's whole folder too, #674). A running server that's none of a part's servers can't be told apart, so every server
    is kept (fail closed)."""
    real, home = _Real(), [k.parent for part in parts if part.key == "state" for k in part.known]
    todo = [part for part in parts if part.present and not part.kept]
    going = [p for part in todo for p in part.paths]
    held: list[dict[Path, tuple[list[Path], list[Path]]]] = []   # (each part's: a server's folder -> its own there, where links lead)
    for part in todo:
        every = everyone or any(not any(real.same(root, r) for root in part.per_server) for r in running)
        # (one to the whole Craft Conductor folder keeps nothing by that, but what links in there lead to is looked at)
        held.append({root: (pieces, [target for _, target in _led_to(pieces, real, [part.user_home or Path.home()])
                                     if not any(real.inside(x, target) for x in (root, *home)) and not any(real.inside(target, x) for x in pieces)
                                     and any(real.inside(target, x) or real.inside(x, target) for x in going)])
                     for root, pieces in part.per_server.items() if pieces and (every or any(real.same(root, r) for r in running))})
    kept = [p for h in held for own, _ in h.values() for p in own]
    led = [p for h in held for _, there in h.values() for p in there]
    said: dict[int, list[str]] = {}
    for part, h in zip(todo, held):   # (the part itself is changed: one with work of its own, ``remove``, goes by it)
        part.keep = [*part.keep, *kept]
        part.whole = [*part.whole, *led, *(p for own, _ in h.values() for p in own)]
        part.emptied = [e for e in part.emptied if not any(real.same(e, r) or real.inside(e, r) for r in h)]
        said[id(part)] = [about(part.label, phrase("{paths} kept, because the server in {root} may still be running",
                                                   paths=", ".join(str(p) for p in (*own, *there)), root=root)) for root, (own, there) in h.items()]
    return [(part, said.get(id(part), [])) for part in parts]


def run(parts: list[Part], *, runner: Runner | None = None, progress: Progress | None = None,
        stop_servers: StopServers | None = None) -> Report:
    """Do the plan, in its order: first ``stop_servers``, then each part that's here and not kept. A
    part that fails goes in the report and the rest goes on.

    ``stop_servers()`` stops every server cleanly and returns the folders (roots) of the servers that
    are still running (empty or None: all stopped). If it raises, which servers stopped isn't known,
    so every server is treated as still running. A server still running is never deleted: its
    folders and its own backups are kept, and the report says so."""
    runner = runner if runner is not None else SystemRunner()
    tell = progress or (lambda key, label, status: None)
    report, done = Report(), Outcome()
    running: list[Path] = []
    everyone = False
    if stop_servers is not None:
        stopping = phrase("Stopping the servers")
        tell("stop", stopping, "working")
        try:
            running = [Path(p) for p in (stop_servers() or [])]
        except Exception as e:
            everyone = True
            report.failed.append(about(stopping, phrase("{why} (so every server and its backups are kept)", why=why(e))))
        for root in running:
            report.failed.append(about(stopping, phrase("the server in {root} is still running, so it's kept with its own backups",
                                                        root=root)))
        tell("stop", stopping, "failed" if everyone or running else "done")
    for part, held in _hold_running(parts, running, everyone) if everyone or running else [(part, []) for part in parts]:
        report.kept += held
        if part.kept:
            report.kept.append(about(part.label, part.action))
            tell(part.key, part.label, "kept")
            continue
        if not part.present:
            continue
        tell(part.key, part.label, "working")
        try:
            out = part.remove(runner) if part.remove is not None else delete_paths(part, runner)
        except Exception as e:
            out = Outcome(failed=[about(part.label, phrase(str(e)))])
        report.removed += out.removed
        report.failed += out.failed
        report.manual += out.manual + ([part.manual] if part.manual else [])
        done.add(out)
        tell(part.key, part.label, _status(Outcome(out.removed, out.failed, out.manual + ([part.manual] if part.manual else []))))

    homes = {os.path.realpath(h) for part in parts
             for h in (part.user_home or Path.home(), *(k.parent for k in part.known if part.key == "state"))}

    def still_so(line: str) -> str:
        """"Nothing was deleted there", where all of it was, or some: a link into another server's folder that went too."""
        if line not in done.leads:
            return line
        target, some = done.leads[line]
        if any(_lex_inside(target, p) for p in done.tried):
            return ""
        return line if not any(_lex_inside(p, target) for p in done.tried) else "" if any(_lex_inside(h, target) for h in homes) else some
    report.manual = [x for x in map(still_so, report.manual) if x]
    return report


STOP_UNANSWERED = 20.0  # seconds: a stop request nothing has taken by then has nobody to take it
STOP_POLL = 0.2


def server_status(root: Path) -> dict | None:
    """What the server in ``root`` answers on its port on this computer (``online``: players on), or
    None when nothing answers there like a Minecraft server."""
    from . import tunnel
    from .properties import number, read_properties
    port = number(read_properties(game_dir(root) / "server.properties"), "server-port", 25565)
    try:
        return tunnel.ping("127.0.0.1", port, timeout=2)
    except (OSError, ValueError):
        return None


def stop_timeout(root: Path) -> int:
    """How long the server in ``root`` is given to stop (``[server] stop_timeout``, read only)."""
    try:
        data = tomllib.loads(configmod.read_text(root / configmod.CONFIG_NAME))
        return configmod.parse_duration(data["server"]["stop_timeout"])
    except (OSError, ValueError, KeyError, TypeError, configmod.ConfigError):
        return 120


def left_running(root: Path):
    """The Minecraft of the server in ``root`` that a Craft Conductor ended by force left running (leftover.py), or None."""
    from . import leftover
    return leftover.find(root / configmod.STATE_DIR, game_dir(root))


def stop_others(roots: Iterable[Path], *, check_ports: bool = True, unanswered: float = STOP_UNANSWERED,
                poll: float = STOP_POLL, status: Callable[[Path], dict | None] | None = None,
                say: Callable[[str], None] | None = None, own_pid: int | None = None, told: Iterable[Path] = ()) -> list[Path]:
    """Stop every server in ``roots`` that a `craft-conductor run` or another Craft Conductor looks after
    (a pid other than ``own_pid`` in its state folder), the usual way (its stop request, as
    `craft-conductor stop`): cleanly, with players on told in game and given a minute. Returns the
    folders (as given) of those still running: one that didn't stop in time, one whose request nothing
    took, and (``check_ports``) one answering on its port (``status``) with nothing looking after it.
    A Minecraft left running from before is told to save its world and stop too (but for ``told``: those have
    been), and is still running when it doesn't (#609).
    Used by the command and by the control panel (after it has stopped its own servers)."""
    import time
    from . import leftover
    from .daemon import STOP_REQUEST, STOP_WARNING, request_stop_in, running_pid_in
    status = status or server_status
    roots, told = list(roots), set(told)

    def other(state: Path) -> bool:
        try:
            pid = running_pid_in(state)
        except OSError:
            return True  # (its pid file can't be read: taken as running, so it's kept, never deleted)
        return bool(pid) and pid != own_pid
    started = time.monotonic()
    asked: dict[Path, float] = {}
    still: list[Path] = []
    for root in roots:
        state = root / configmod.STATE_DIR
        if other(state):
            if say:
                say(f"  Stopping the server in {root}...")
            try:
                request_stop_in(state, PLAYERS_TOLD)
            except OSError:
                still.append(root)  # (it couldn't be asked to stop: kept)
                continue
            asked[root] = started + STOP_WARNING + stop_timeout(root) + 30
    left = {root: x for root in roots if root not in asked and root not in still and root not in told and (x := left_running(root))}
    for root, x in left.items():
        if say:
            say(f"  Stopping the server in {root}...")
        if leftover.ask(x, root / configmod.STATE_DIR, game_dir(root)):
            leftover.wait(x, stop_timeout(root))
    while asked:
        time.sleep(poll)
        now = time.monotonic()
        for root, deadline in list(asked.items()):
            state = root / configmod.STATE_DIR
            if not other(state):
                del asked[root]
            elif (state / STOP_REQUEST).exists() and now - started > unanswered:
                try:
                    (state / STOP_REQUEST).unlink(missing_ok=True)  # (whatever runs there isn't looking after the server)
                except OSError:
                    pass
                still.append(root)
                del asked[root]
            elif now > deadline:
                still.append(root)
                del asked[root]
    return still + [root for root in roots if root not in still
                    and (left_running(root) or (check_ports and status(root) is not None))]


def run_elsewhere(root: Path, own_pid: int | None = None) -> bool:
    """The server in ``root`` is looked after by another process (`craft-conductor run`, another Craft
    Conductor window): a live pid other than ``own_pid`` in its state folder, or a pid file that's
    there but can't be read (taken as running: such a server is kept)."""
    from .daemon import running_pid_in
    try:
        pid = running_pid_in(root / configmod.STATE_DIR)
    except OSError:
        return True
    return bool(pid) and pid != own_pid


def what_goes(home: Path, env: Mapping[str, str] | None = None, choices: Choices | None = None,
              looked: Looked | None = None) -> tuple[list[str], int]:
    """The servers (ids) that are deleted when they're ticked, and how many worlds: said in the second confirmation, on
    the page and in the command. Told from the paths that go, so what stays isn't counted. (What a game leads to only once
    something is ticked: that has to be looked for in every game. ``looked`` as in ``plan``.)"""
    choices = choices or Choices()
    inv = _inventory(Path(home), dataclasses.replace(choices, servers=True), os.environ if env is None else env, None, looked,
                     through=choices.servers or choices.backups or choices.exports or choices.games)
    paths = _servers_part(inv).paths
    return inv.servers_in(paths), inv.worlds_in(paths)


def remove_empty_home(home: Path) -> str | None:
    """Craft Conductor's own folder (~/craft-conductor), when everything in it went: a report line."""
    if home != (Path.home() / "craft-conductor").resolve():
        return None  # (a home set with CRAFT_CONDUCTOR_HOME may be a folder that's there for more than this)
    try:
        if folders.link_stat(os.lstat(home)) or any(home.iterdir()):
            return None
        os.rmdir(home)  # (only ever an empty folder)
    except OSError:
        return None
    return about(phrase("The Craft Conductor folder"), phrase("deleted the empty folder {folder}", folder=home))


def save_report(text: str) -> Path:
    """Keep the report in the person's Downloads folder (the home folder may be gone): where it went.
    Raises OSError when it can't be saved."""
    folder = folders.downloads_dir()
    if folder is None:
        raise OSError(phrase("there's no Downloads folder here"))
    saved = folder / REPORT_FILE
    saved.write_text(text, encoding="utf-8")
    return saved


# ------------------------------------------------------------------ the real runner
class SystemRunner:
    """The Runner that changes this computer. Never used by the tests."""

    timeout = 300.0

    def run(self, argv: list[str], *, elevated: bool = False, detached: bool = False) -> int:
        if os.name == "nt" and elevated:
            from . import firewall
            code = firewall.elevate(argv[0], subprocess.list2cmdline(argv[1:]), self.timeout)
            return DECLINED if code is None else code
        # (elsewhere ``elevated`` is the caller's: it passes sudo or pkexec in argv when it needs them)
        command = _command_line(argv)
        if detached:
            from .desktop import outside_bundle
            if os.name == "nt":
                # (a console of its own with no window, so what it runs opens none either; not
                # DETACHED_PROCESS: a console-less cmd gives every command it starts a window)
                how: dict = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
            else:
                how = {"start_new_session": True}
            with outside_bundle():
                subprocess.Popen(command, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, **how)
            return 0
        from .desktop import NO_WINDOW
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=self.timeout,
                              **NO_WINDOW).returncode

    def delete_tree(self, path: Path) -> None:
        from . import removal
        removal.rmtree(path)  # (read-only files and folders too: #216)

    def remove_empty_folder(self, path: Path) -> None:
        os.rmdir(path)  # (only ever an empty folder: fails otherwise)

    def delete_file(self, path: Path) -> None:
        try:
            os.unlink(path)
        except PermissionError:
            if _is_link(path):
                raise  # (that would change what it leads to)
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)  # (a read-only file: Windows won't delete it otherwise)
            os.unlink(path)

    def registry_delete(self, key: str) -> None:
        """Delete a key of this account's (``HKCU\\...``) with everything under it; one that isn't there is fine."""
        import winreg
        top, _, sub = key.partition("\\")
        if top.upper() not in ("HKCU", "HKEY_CURRENT_USER") or not sub.strip("\\"):
            raise ValueError(f"only this account's own keys are deleted, not {key}")

        def delete(path: str) -> None:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
                    while True:
                        try:
                            child = winreg.EnumKey(k, 0)
                        except OSError:
                            break
                        delete(f"{path}\\{child}")
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
            except FileNotFoundError:
                pass
        delete(sub.strip("\\"))

    # (the optional questions and jobs a Runner may have: see Runner)
    def program_rules(self, programs: list[str]) -> list[str] | None:
        """The names of the Windows Firewall rules outside Craft Conductor's group for exactly these programs
        (Windows makes them itself: #407); None when they couldn't be read."""
        from . import firewall
        if not firewall.available():
            return []
        state = firewall.read()  # (firewall_rules read them just before: one PowerShell read for both)
        return None if state is None else firewall.program_rules(state, programs)

    def firewall_rules(self) -> list[str] | None:
        """The names of Craft Conductor's own Windows Firewall rules (one PowerShell read, no
        administrator rights); None when they couldn't be read."""
        from . import firewall
        if not firewall.available():
            return []
        state = firewall.read(fresh=True)
        return None if state is None else [r["name"] for r in firewall.own_rules(state)]

    def tailscale_serving(self, exe: str) -> bool | None:
        """Tailscale Serve has something on HTTPS port 443 (None: Tailscale couldn't say)."""
        from . import tailscale
        from .desktop import NO_WINDOW
        try:
            r = subprocess.run([exe, "serve", "status", "--json"], stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=15, **NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            return None
        return tailscale.serves_https(r.stdout) if r.returncode == 0 else None

    def registry_has(self, key: str) -> bool:
        """An ``HKCU\\...`` key of this account's is there."""
        import winreg
        top, _, sub = key.partition("\\")
        if top.upper() not in ("HKCU", "HKEY_CURRENT_USER") or not sub.strip("\\"):
            raise ValueError(f"only this account's own keys are looked at, not {key}")
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub.strip("\\")).Close()
        except FileNotFoundError:
            return False
        return True

    def router_remove(self, ports: list[tuple[int, str]]) -> list[tuple[int, str, str]]:
        """Take these mappings back on the router (UPnP); the ones it refused, with why. Raises
        upnp.UpnpError (or OSError) when no router answers."""
        from . import upnp
        gw = upnp.find(timeout=3.0)
        refused = []
        for port, proto in ports:
            try:
                upnp.remove(gw, port, proto)
            except upnp.UpnpError as e:
                refused.append((port, proto, str(e)))
        return refused

    def stop_process(self, pid: int, exe: str) -> bool:
        """Stop the cloudflared Craft Conductor started, only if that process is still it."""
        from . import tunnels
        return tunnels.stop_cloudflared(pid, exe)

    def launcher_running(self, key: str) -> bool | None:
        """Whether that launcher ("minecraft", "prism") is open; None when it can't be told."""
        names = _process_names()
        if names is None:
            return None
        return any(want in name for name in names for want in LAUNCHER_PROCESSES[key])

    def write_text(self, path: Path, text: str) -> None:
        """Replace a launcher's file whole, the way join.py writes it: a temporary file next to it,
        then a swap, so the launcher never reads half a file."""
        path = Path(path)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(text, encoding="utf-8")
        private.replace(tmp, path)

    def own_unit(self) -> str | None:
        """The systemd unit this process runs in (Linux: the last part of its cgroup), or None."""
        if _system() != "linux":
            return None
        try:
            lines = Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        # (systemd's own line: "0::/..." with cgroup v2, ":name=systemd:/..." with v1)
        for line in [x for x in lines if x.startswith("0::")] or [x for x in lines if ":name=systemd:" in x]:
            last = line.rpartition(":")[2].rstrip("/").rpartition("/")[2]
            if last.endswith(".service"):
                return last
        return None


def _process_names() -> list[str] | None:
    """The running programs' names (Windows), short names (Linux) or paths (macOS), in lower case;
    None when they can't be read."""
    try:
        if os.name == "nt":
            from .desktop import running_programs
            return running_programs()
        if os.path.isdir("/proc") and sys.platform != "darwin":
            out = []
            for pid in os.listdir("/proc"):
                if pid.isdigit():
                    try:
                        with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
                            out.append(f.read().strip().lower())
                    except OSError:
                        continue
            return out
        done = subprocess.run(["ps", "-A", "-o", "comm="], capture_output=True, text=True, timeout=15,
                              errors="replace", stdin=subprocess.DEVNULL)
        return [line.strip().lower() for line in done.stdout.splitlines()] if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _command_line(argv: list[str]) -> list[str] | str:
    """What to start: ``argv``, except for Windows' cmd: everything after its ``/c`` goes to it as
    written (cmd reads its own quotes, not the ones Python would add)."""
    if os.name == "nt" and argv and Path(argv[0]).name.lower() in ("cmd", "cmd.exe"):
        lowered = [a.lower() for a in argv]
        if "/c" in lowered:
            i = lowered.index("/c")
            return subprocess.list2cmdline(argv[:i + 1]) + " " + " ".join(argv[i + 1:])
    return argv
