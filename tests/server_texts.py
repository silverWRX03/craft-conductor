"""What the server says on the page, besides the message a job ends with (job_messages.py): see test_i18n.py (#549).

- notices: what a server sends to the bell (and to Discord and phones): ``notifier.send(text)``,
  ``keep_notice(sid, text)`` and ``notice(sid, text)``;
- replies: the ``message`` of an action's answer, which the page shows in a note (``toast(r.message)``): web.py's
  answers, Tailscale's (tailscale.py) and the folder move's (hub.py);
- errors: the server's error messages, ``ApiError(status, text)``, and the messages of the errors it passes on
  (``ApiError(status, str(e))`` in ``except SomeError as e``: each ``raise SomeError(text)``). Python's own errors
  (ValueError, OSError...) are left out: they're raised for many things that never reach the page.

Each text has a blank, {v1}, {v2}..., for each value in it (job_messages.Reader reads them).
"""
import ast
import functools

from job_messages import SRC, Reader, _numbered

FILES = tuple(sorted(p.name for p in SRC.glob("*.py")))
GENERIC = {"ValueError", "TypeError", "LookupError", "KeyError", "OSError", "RuntimeError", "Exception"}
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
# What the Dashboard's box says, by the function that writes it: (file, function), its dict's title, words and label.
BOXES = (("explain.py", "missing_problem"),)  # (the other causes in explain.py have no entries yet)
# Texts an error is, or has in a blank ("couldn't look up {name}: {why}"): what a function returns, or a constant.
ERROR_PARTS = (("http.py", "friendly"), ("players.py", "MOJANG_BUSY"))
RECORDED = ("daemon.py", "outcome.get('message') or 'Craft Conductor was updated.'")  # (an update's result: rollback.record_result's)


class Texts:
    def __init__(self):
        self.notices: dict[str, str] = {}  # text -> where (file:line)
        self.replies: dict[str, str] = {}
        self.errors: dict[str, str] = {}
        self.unread: list[str] = []        # a notice or reply that isn't a text the scan can read (file:line code)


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
                arg = node.args[1]
                passed = [n for n in ast.walk(arg) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                          and n.func.id == "str" and n.args and isinstance(n.args[0], ast.Name)]
                if passed:
                    handler = node
                    while handler in code.parents and not isinstance(handler, ast.ExceptHandler):
                        handler = code.parents[handler]
                    if isinstance(handler, ast.ExceptHandler) and handler.type is not None:
                        kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
                        for k in kinds:
                            k = k.attr if isinstance(k, ast.Attribute) else getattr(k, "id", "")
                            if k not in GENERIC:
                                _raised(reader, k, out.errors)
                    if isinstance(arg, ast.BoolOp):  # (str(e) or "check the map settings")
                        for v in arg.values[1:]:
                            keep(out.errors, file, scope, v, where, unread=False)
                else:
                    keep(out.errors, file, scope, arg, where, unread=False)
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
        for text in reader.returns(file, fn) if fn else [x for v in reader.assigned(code.trees[file], name) for x in reader.texts(file, None, v)]:
            out.errors.setdefault(_numbered(text), file)
    return out


def _in(code, node, attr) -> bool:
    """``node`` is set as self.<attr> (self._move = {...})."""
    p = code.parents.get(node)
    return isinstance(p, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == attr for t in p.targets)


_RAISES: dict[str, list] = {}


def _raised(reader, kind, into):
    """The texts ``raise <kind>(text)`` raises, anywhere."""
    if kind not in _RAISES:
        got = []
        for file, tree in reader.code.trees.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
                    f = node.exc.func
                    if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) == kind:
                        texts = reader.texts(file, reader.code.enclosing(node), node.exc.args[0])
                        got += [(t, f"{file}:{node.lineno}") for t in texts or []]
        _RAISES[kind] = got
    for text, where in _RAISES[kind]:
        if text.strip() and text.strip() != "{v}":
            into.setdefault(_numbered(text), where)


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
