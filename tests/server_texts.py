"""What the server says on the page, besides the message a job ends with (job_messages.py): see test_i18n.py (#549).

- notices: what a server sends to the bell (and to Discord and phones): ``notifier.send(text)``,
  ``keep_notice(sid, text)`` and ``notice(sid, text)``;
- replies: the ``message`` of an action's answer, which the page shows in a note (``toast(r.message)``): web.py's
  answers, Tailscale's (tailscale.py) and the folder move's (hub.py);
- errors: the server's error messages: ``ApiError(status, text)``, and every other ``raise SomeError(text)``, Python's
  own errors (ValueError, OSError...) too. The page gets their words when a request or a job fails (web.py's and
  joinui.py's ``str(e)``, daemon.py's jobs), alone or inside another's ("couldn't add X: {e}"). NOT_SHOWN has the ones
  that never get there, and why.

Each text has a blank, {v1}, {v2}..., for each value in it (job_messages.Reader reads them).
"""
import ast
import functools
import itertools

from craft_conductor import config, locations, players, schedule
from craft_conductor.http import HttpError
from job_messages import SRC, Reader, _numbered, _own_returns

FILES = tuple(sorted(p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py")))
REPLY_FILES = ("web.py", "tailscale.py", "hub.py")
# What the scan can't read as texts, and why each needs no entry of its own: (file, code) -> why.
NOT_TEXTS = {
    ("tailscale.py", "message[:300]"): "Tailscale's own words (what its program printed)",
    ("tailscale.py", "text.splitlines()[-1][:300] if text else 'tailscale serve failed'"): "Tailscale's own words",
    ("web.py", "r['message']"): "Tailscale's own words (tailscale.serve's answer, above)",
    ("web.py", "d.m.recovered['message']"): "manager.py's recovered text, scanned where it's written (its notice)",
}
# Names that hold another part's sentence, put on a line of its own in a notice (read as a blank): (file, name) -> what.
VALUES = {
    ("daemon.py", "summary"): "the lag finder's summary (lagfinder.py), as the Dashboard shows it",
    ("daemon.py", "why"): "the trial update's verdict or error (rehearsal.py), as the Updates page shows it",
}
# Texts that fill a notice's blank (the page translates a value with spaces in it): the reasons a server's whitelist
# was turned on, "...reached from the internet ({reason})": (file, function whose out.append(...) texts, or None for
# the texts given to the function named).
FILLS = (("reach.py", "why_reachable"), (None, "whitelist_when_reachable"))
# Texts an error is, or has in a blank ("couldn't look up {name}: {why}"): what a function returns, or a constant.
ERROR_PARTS = (("http.py", "friendly"), ("players.py", "MOJANG_BUSY"))
# Errors whose words never reach a page: a file, or (file, function) -> why.
NOT_SHOWN = {
    "cli.py": "a command's own errors: the terminal shows them",
    "service.py": "the service commands: the terminal shows them",
    "rcon.py": "the console command: the terminal shows them",
    "uninstall.py": "lines of the uninstaller's report, which is in English",
    "handdownload.py": "logged: the file is looked for again",
    "nbt.py": "logged, or said in other words (areas.py)",
    "private.py": "logged",
    "remotezip.py": "logged: the pack is downloaded whole instead",
    "stats.py": "a reading that can't be made is left out",
    "aes.py": "a mistake in the code",
    "webpush.py": "a key no browser makes",
    "guide.py": "a request no page makes",
    ("sides.py", "set_side"): "a request no page makes",
    ("http.py", "connect"): "said as an HttpError (its friendly text)",
    ("lockbox.py", "unlock"): "logged (snapshots.py)",
    ("snapshots.py", "_opened"): "logged",
    ("tunnel.py", "_read_varint"): "logged (uninstall.py asks whether a server answers)",
    ("tunnel.py", "_recv_exact"): "as _read_varint",
    ("tunnel.py", "ping"): "as _read_varint",
    ("web.py", "start"): "PortBusy: the control panel isn't there to show it",
}
# What a value in an error's text can be, when it's one of a few English words: (file, code) -> the words.
CHOICES = {
    ("config.py", "' or '.join((_KIND_WORDS[k] for k in kinds))"):
        list(dict.fromkeys(" or ".join(config._KIND_WORDS[k] for k in kinds) for kinds in config._KINDS.values())),
    ("schedule.py", "name"): [name for name, _, _ in schedule.FIELDS],
    ("locations.py", "other"): list(locations.KINDS),
    ("players.py", "MOJANG_BUSY[0].lower()"): [players.MOJANG_BUSY[0].lower()],
    ("players.py", "MOJANG_BUSY[1:]"): [players.MOJANG_BUSY[1:]],
}
# Functions given words for their error's text (``what="cloudflared"``): the words of each call.
GIVEN = ("check_signature", "ensure_space", "_download")
# What the Dashboard's box says, by the function that writes it: (file, function), its dict's title, words and label.
BOXES = (("explain.py", "missing_problem"),)  # (the other causes in explain.py have no entries yet)
RECORDED = ("daemon.py", "outcome.get('message') or 'Craft Conductor was updated.'")  # (an update's result: rollback.record_result's)


class Texts:
    def __init__(self):
        self.notices: dict[str, str] = {}  # text -> where (file:line)
        self.replies: dict[str, str] = {}
        self.errors: dict[str, str] = {}
        self.unread: list[str] = []        # a notice or reply that isn't a text the scan can read (file:line code)


class ErrorReader(Reader):
    """Reads an error's text with the English words in it that depend on something (``{'has' if one else 'have'}``, a
    name set to one of a few texts, CHOICES, GIVEN): each way it can read, a text of its own to translate."""

    def __init__(self, code):
        super().__init__(())
        self.code, self.given = code, {}

    def calls(self, fn):
        """The text each call to ``fn`` gives its parameters: [{name: text}, ...]."""
        args = [a.arg for a in fn.args.args]
        usual = {a: d for a, d in zip(args[len(args) - len(fn.args.defaults):], fn.args.defaults)}
        got = [usual] if len(usual) and fn.name == "check_signature" else []  # (called by another name too: check(path))
        for file, tree in self.code.trees.items():
            for n in ast.walk(tree):
                if (isinstance(n, ast.Call) and (getattr(n.func, "attr", "") or getattr(n.func, "id", "")) == fn.name
                        and any(g is fn for _, g in self.target(file, self.code.enclosing(n), n.func))):
                    got.append({**usual, **dict(zip(args, n.args)), **{k.arg: k.value for k in n.keywords}})
        return [{a: v.value if isinstance(v, ast.Constant) else _joined(v) for a, v in x.items()
                 if isinstance(v, (ast.Constant, ast.JoinedStr))} for x in got]

    def constant(self, file, node):
        """What a module's constant is set to (OLD_INVITE, world.OPEN_IN_MINECRAFT)."""
        name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
        where = f"{ast.unparse(node.value)}.py" if isinstance(node, ast.Attribute) else file
        for n in self.code.trees[where].body if where in self.code.trees else []:
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
                return n.value
        return None

    def ways(self, file, fn, part):
        """The texts one part of an f-string can be."""
        if isinstance(part, ast.Constant):
            return [str(part.value)]
        x = part.value
        if any(f == file for f, _ in CHOICES) and (file, ast.unparse(x)) in CHOICES:
            return CHOICES[file, ast.unparse(x)]
        if part.conversion != -1:
            return ["{v}"]
        got = None
        if isinstance(x, ast.IfExp):
            got = self.texts(file, fn, x, True)
        elif isinstance(x, ast.Name) and isinstance(fn, ast.FunctionDef) and (file, x.id) not in self.values:
            sets = self.assigned(fn, x.id)
            if sets and all(isinstance(v, (ast.Constant, ast.JoinedStr, ast.IfExp)) for v in sets):
                got = [t for v in sets for t in self.texts(file, fn, v, True) or ["{v}"]]
                got = got if any(" " in t for t in got) else None  # (one word: a file's name, a state)
        return list(dict.fromkeys(got)) if got else ["{v}"]

    def texts(self, file, fn, node, part=False):
        if any(f == file for f, _ in CHOICES) and (file, ast.unparse(node)) in CHOICES:
            return CHOICES[file, ast.unparse(node)]
        if isinstance(node, ast.JoinedStr):
            ways = [{}]
            if isinstance(fn, ast.FunctionDef) and fn.name in GIVEN:
                used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
                ways = [dict(x) for x in dict.fromkeys(tuple((a, v) for a, v in c.items() if a in used) for c in self.calls(fn))]
            out = []
            for given in ways or [{}]:
                parts = [[given[x.value.id]] if isinstance(x, ast.FormattedValue) and isinstance(x.value, ast.Name) and x.value.id in given
                         else self.ways(file, fn, x) for x in node.values]
                out += ["".join(p) for p in itertools.product(*parts)]
            return list(dict.fromkeys(out))
        if not part and isinstance(node, (ast.Name, ast.Attribute)) and not (isinstance(fn, ast.FunctionDef) and isinstance(node, ast.Name)
                                                                and self.assigned(fn, node.id)):
            value = self.constant(file, node)
            if value is not None:
                return self.texts(file, None, value, part)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and len(node.args) == 2
                and isinstance(d := self.constant(file, node.func.value), ast.Dict)):  # (ERRORS.get(code, "..."))
            return [t for v in [*d.values, node.args[1]] for t in self.texts(file, fn, v, part) or []]
        if fn is None and isinstance(node, ast.Name):
            return ["{v}"] if part else None
        return super().texts(file, fn, node, part)

    def raised(self, file, fn, exc):
        """The texts ``raise exc`` raises: SomeError(text), or a function that answers with one (held_elsewhere(...))."""
        name = getattr(exc.func, "attr", "") or getattr(exc.func, "id", "")
        if name == "HttpError":  # (a page shows its friendly text: the reason itself only when that's what it is)
            why = exc.args[2] if len(exc.args) > 2 else None
            why = why.value if isinstance(why, ast.Constant) else None
            return [why] if why and HttpError("https://example.com", None, why).friendly == why else []
        made = self.target(file, fn, exc.func) if name.lstrip("_")[:1].islower() else []
        if made:
            return [t for f, g in made for v in _own_returns(g) if isinstance(v, ast.Call) and v.args
                    for t in self.texts(f, g, v.args[0]) or []]
        return self.texts(file, fn, exc.args[0]) or [] if exc.args else []


def _joined(node) -> str:
    return "".join(str(x.value) if isinstance(x, ast.Constant) else "{v}" for x in node.values)


def _parameter(scope, node) -> bool:
    """``node`` is a parameter of the function it's in (its callers give the text: they're scanned themselves)."""
    if not isinstance(node, ast.Name) or scope is None:
        return False
    a = scope.args
    return node.id in [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]


@functools.cache  # (one scan for every test that asks: read it, don't change it)
def server_texts() -> Texts:
    reader = Reader(FILES)
    reader.values |= set(VALUES)
    code, out = reader.code, Texts()
    code.imported = functools.cache(code.imported)  # (asked for the same names over and over, a whole file read each time)
    errors = ErrorReader(code)
    errors.values |= {("web.py", "said")}  # (mods' names)

    def error(file, scope, texts, where):
        for text in texts or []:
            if text.strip() and text.strip() != "{v}" and not text.endswith(": "):  # (f"...: {why}" if why else "...")
                out.errors.setdefault(_numbered(text), where)

    def keep(into, file, scope, node, where, unread=True):
        if (file, ast.unparse(node)) in NOT_TEXTS:
            return
        if (file, ast.unparse(node)) == RECORDED:  # (each message an update's result is recorded with)
            got = ["Craft Conductor was updated."]
            for f, tree in code.trees.items():
                for n in ast.walk(tree):
                    if (isinstance(n, ast.Call) and len(n.args) >= 5
                            and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")) == "record_result"):
                        got += reader.texts(f, code.enclosing(n), n.args[4]) or []
            for text in got:
                into.setdefault(_numbered(text), where)
            return
        got = reader.texts(file, scope, node)
        if got is None:
            if unread:
                out.unread.append(f"{where} {ast.unparse(node)[:100]}")
            return
        for text in got:
            if text.strip() and text.strip() != "{v}":
                into.setdefault(_numbered(text), where)

    for file, tree in code.trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f, where = node.func, f"{file}:{node.lineno}"
            scope = code.enclosing(node)
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            text = None
            if name == "send" and isinstance(f, ast.Attribute) and "notifier" in ast.unparse(f.value) and node.args:
                text = node.args[0]
            elif name in ("keep_notice", "notice") and isinstance(f, ast.Attribute) and len(node.args) == 2:
                text = node.args[1]
            if text is not None:
                lam = next((p for p in [code.parents.get(node)] if isinstance(p, ast.Lambda)), None)
                if _parameter(scope, text) or lam is not None and text.id in [a.arg for a in lam.args.args]:
                    continue
                keep(out.notices, file, scope, text, where)
            if name == "ApiError" and len(node.args) >= 2:
                for arg in node.args[1].values if isinstance(node.args[1], ast.BoolOp) else [node.args[1]]:
                    error(file, scope, errors.texts(file, scope, arg), where)  # (str(e) or "check the map settings")
        for node in ast.walk(tree) if file not in NOT_SHOWN else []:
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and ast.unparse(node.exc.func) != "ApiError":
                scope = code.enclosing(node)
                if (file, getattr(scope, "name", "")) not in NOT_SHOWN:
                    error(file, scope, errors.raised(file, scope, node.exc), f"{file}:{node.lineno}")
        if file in REPLY_FILES:
            for node in ast.walk(tree):
                if not isinstance(node, ast.Dict):
                    continue
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == "message":
                        scope = code.enclosing(node)
                        if file == "hub.py" and not _in(code, node, "_move"):
                            continue  # (hub.py's other dicts with a message are notices and jobs, scanned as such)
                        keep(out.replies, file, scope, v, f"{file}:{node.lineno}")
            for node in ast.walk(tree):  # message = {"playit": "...", ...}[way]: each of them
                if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "message" for t in node.targets)
                        and isinstance(node.value, ast.Subscript) and isinstance(node.value.value, ast.Dict)):
                    for v in node.value.value.values:
                        keep(out.replies, file, code.enclosing(node), v, f"{file}:{node.lineno}")
    for file, fn in BOXES:
        for node in ast.walk(code.methods[(file, fn)]):
            for k, v in zip(node.keys, node.values) if isinstance(node, ast.Dict) else ():
                if isinstance(k, ast.Constant) and k.value in ("title", "words", "label"):
                    keep(out.replies, file, code.enclosing(node), v, f"{file}:{node.lineno}")
    for file, fn in FILLS:
        for f, tree in code.trees.items():
            for node in ast.walk(tree):
                if file is None and isinstance(node, ast.Call) and node.args and (
                        (node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")) == fn):
                    keep(out.notices, f, code.enclosing(node), node.args[0], f"{f}:{node.lineno}")
                if (f == file and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "append" and node.args and getattr(code.enclosing(node), "name", "") == fn):
                    keep(out.notices, f, code.enclosing(node), node.args[0], f"{f}:{node.lineno}")
    for file, name in ERROR_PARTS:
        fn = code.methods.get((file, name))
        error(file, None, reader.returns(file, fn) if fn else errors.texts(file, None, ast.Name(name)), file)
    return out


def _in(code, node, attr) -> bool:
    """``node`` is set as self.<attr> (self._move = {...})."""
    p = code.parents.get(node)
    return isinstance(p, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == attr for t in p.targets)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    t = server_texts()
    for kind in ("notices", "replies"):
        print(f"--- {kind}:")
        for text, where in sorted(getattr(t, kind).items(), key=lambda x: x[1]):
            print(f"{where:18} {text!r}")
    print(f"--- errors: {len(t.errors)}")
    print("--- unread:")
    for u in t.unread:
        print(u)
