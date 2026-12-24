"""The messages a job can end with (see test_i18n.py, #542).

A job is ``submit(name, fn, ...)`` or web.py's ``_job(name, fn, ...)``: when ``fn`` returns, what it returned is the
job's message, shown in the note when it's done ("{job}: {message}") and kept in the bell. This reads the code
(``ast``), finds each job's ``fn`` and every text it can return, following calls it returns the answer of, and
gives each text with a blank (``{x}``) for each value in it.
"""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "craft_conductor"
FILES = ("daemon.py", "web.py", "hub.py", "packupdate.py", "snapshots.py", "selfupdate.py", "manager.py", "ownfiles.py")


class Found:
    def __init__(self):
        self.texts: dict[str, str] = {}  # text -> where (file:line)
        self.unread: list[str] = []      # returns that aren't a text or a call to follow (file:line code)


def _templates(node: ast.AST) -> list[str] | None:
    """The texts an expression can be: a text, an f-string with each value as a blank, texts joined with +, either
    side of an ``if``; None when it isn't text."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        out = []
        for part in node.values:
            out.append(str(part.value) if isinstance(part, ast.Constant) else "{v}")
        return ["".join(out)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _templates(node.left), _templates(node.right)
        if left is None and right is None:
            return None
        return [a + b for a in (left or ["{v}"]) for b in (right or ["{v}"])]
    if isinstance(node, ast.IfExp):
        a, b = _templates(node.body), _templates(node.orelse)
        return None if a is None or b is None else a + b
    return None


def _numbered(text: str) -> str:
    """{v} blanks numbered in order: {v1}, {v2}..."""
    parts = text.split("{v}")
    return "".join(p + (f"{{v{i + 1}}}" if i < len(parts) - 1 else "") for i, p in enumerate(parts))


class _Code:
    def __init__(self, files=FILES):
        self.trees = {name: ast.parse((SRC / name).read_text(encoding="utf-8")) for name in files}
        self.methods: dict[tuple[str, str], ast.FunctionDef] = {}  # (file, name) -> def (methods and functions)
        self.classes: dict[str, str] = {}  # class name -> its file
        self.parents: dict[ast.AST, ast.AST] = {}
        for file, tree in self.trees.items():
            for node in ast.walk(tree):
                for child in ast.iter_child_nodes(node):
                    self.parents[child] = node
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    self.classes.setdefault(node.name, file)
                for d in ([node] if isinstance(node, ast.FunctionDef) else node.body if isinstance(node, ast.ClassDef) else []):
                    if isinstance(d, ast.FunctionDef):
                        self.methods.setdefault((file, d.name), d)

    def imported(self, file, name):
        """The module file a name is imported from in ``file`` (from .x import name), if it's read."""
        for node in ast.walk(self.trees[file]):
            if (isinstance(node, ast.ImportFrom) and node.level == 1 and node.module
                    and any((a.asname or a.name) == name for a in node.names) and f"{node.module}.py" in self.trees):
                return f"{node.module}.py"
        return None

    def enclosing(self, node):
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node
        return None

    def local(self, scope, name):
        """A function defined (or a lambda named) in ``scope``, or in the functions around it."""
        while scope is not None:
            for node in ast.walk(scope):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name and node is not scope:
                    return node
                if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Lambda)
                        and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)):
                    return node.value
            scope = self.enclosing(scope)
        return None


def _own_returns(fn):
    """The return statements of ``fn`` itself (not of the functions inside it)."""
    if isinstance(fn, ast.Lambda):
        yield fn.body
        return
    todo = list(fn.body)
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, ast.Return) and node.value is not None:
            yield node.value
        todo.extend(ast.iter_child_nodes(node))


class Reader:
    """Reads the texts an expression can be, in the files given: following the calls it's the answer of (the
    functions they name, and what those return) and the names it's set from."""

    def __init__(self, files=FILES):
        self.code = _Code(files)
        self.found = Found()
        self.answers = {}  # id(function) -> [(text, where)] it returns
        self.values: set[tuple[str, str]] = set()  # (file, name): a name that holds a value, read as a blank

    def target(self, file, scope, expr):
        """The function an expression names: a local one or lambda; self.x (in its file), self.d.x, d.x or copy.x
        (a server's: daemon.py); module.x (that module's)."""
        if isinstance(expr, ast.Lambda):
            return [(file, expr)]
        if isinstance(expr, ast.Name):
            fn = self.code.local(scope, expr.id) or self.code.methods.get((file, expr.id))
            if fn is None:  # (from .sides import set_side)
                module = self.code.imported(file, expr.id)
                fn = self.code.methods.get((module, expr.id)) if module else None
                return [(module, fn)] if fn is not None else []
            return [(file, fn)] if fn is not None else []
        if isinstance(expr, ast.Attribute):
            owner = ast.unparse(expr.value)
            where = ("daemon.py" if owner in ("self.d", "d", "copy") or (owner == "self" and file == "daemon.py")
                     else "selfupdate.py" if owner in ("u", "self.updater")  # (the Updater, daemon.py's apply_self_update)
                     else "hub.py" if owner in ("self.hub", "self.web.hub", "hub") and "hub.py" in self.code.trees
                     else "manager.py" if owner in ("self.m", "d.m", "self.d.m") and "manager.py" in self.code.trees
                     else file if owner == "self" else f"{owner}.py" if f"{owner}.py" in self.code.trees else None)
            if where is None and isinstance(expr.value, ast.Call):  # (self._players().act: what _players returns)
                made = self.target(file, scope, expr.value.func)
                kind = made and getattr(made[0][1], "returns", None)
                where = self.code.classes.get(kind.id) if isinstance(kind, ast.Name) else None
            fn = self.code.methods.get((where, expr.attr))
            return [(where, fn)] if fn is not None else []
        return []

    def returns(self, file, fn):
        if id(fn) not in self.answers:
            self.answers[id(fn)] = []  # (a function that calls itself)
            got = []
            for value in _own_returns(fn):
                t = self.texts(file, fn, value)
                if t is None:
                    self.found.unread.append(f"{file}:{value.lineno} {ast.unparse(value)[:120]}")
                else:
                    got += [(x, f"{file}:{value.lineno}") for x in t]
            self.answers[id(fn)] = got
        return [x for x, _ in self.answers[id(fn)]]

    @staticmethod
    def assigned(fn, name):
        if isinstance(fn, ast.Lambda):
            return []
        return [n.value for n in ast.walk(fn) if isinstance(n, ast.Assign)
                and any(isinstance(x, ast.Name) and x.id == name for x in n.targets)]

    def texts(self, file, fn, node, part=False):
        """The texts ``node`` can be, each value a {v}; None when it can't be read. ``part``: a piece of a text
        joined with +, where anything else is a value."""
        scope = self.code.enclosing(fn) if isinstance(fn, ast.Lambda) else fn
        if isinstance(node, ast.Constant):
            return [node.value] if isinstance(node.value, str) else [] if node.value is None else None
        if isinstance(node, ast.JoinedStr):
            return ["".join(str(x.value) if isinstance(x, ast.Constant) else "{v}" for x in node.values)]
        if isinstance(node, ast.IfExp):
            a, b = self.texts(file, fn, node.body, part), self.texts(file, fn, node.orelse, part)
            return None if a is None or b is None else a + b
        if isinstance(node, ast.BoolOp):  # (x or "done")
            got = [self.texts(file, fn, v, part) for v in node.values]
            return None if any(g is None for g in got) else [x for g in got for x in g]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self.texts(file, fn, node.left, True), self.texts(file, fn, node.right, True)
            return None if a is None or b is None else [x + y for x in a for y in b]
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "str" and len(node.args) == 1
                and isinstance(node.args[0], ast.Call) and isinstance(node.args[0].func, ast.Name)
                and node.args[0].func.id in self.code.classes):
            # (str(SomeError(...)): the text its __init__ gives the error)
            kind = node.args[0].func.id
            init = next((d for c in ast.walk(self.code.trees[self.code.classes[kind]]) if isinstance(c, ast.ClassDef) and c.name == kind
                         for d in c.body if isinstance(d, ast.FunctionDef) and d.name == "__init__"), None)
            given = [n.args[0] for n in ast.walk(init) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and n.func.attr == "__init__" and n.args] if init else []
            if given:
                return self.texts(self.code.classes[kind], init, given[0], part)
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Attribute) and f.attr == "join" and isinstance(f.value, ast.Constant)
                    and f.value.value == "\n" and len(node.args) == 1):
                # Lines, which the page translates one by one: each line's texts.
                arg = node.args[0]
                elts = arg.elts if isinstance(arg, (ast.List, ast.Tuple)) else [arg]
                got = []
                for e in elts:
                    e = e.value if isinstance(e, ast.Starred) else e
                    made = self.assigned(fn, e.id) if isinstance(e, ast.Name) else []
                    if len(made) == 1 and isinstance(made[0], (ast.GeneratorExp, ast.ListComp)):
                        e = made[0]  # (lines = [f"..." for m in mods])
                    if isinstance(e, (ast.GeneratorExp, ast.ListComp)):
                        t = self.texts(file, fn, e.elt)
                    elif isinstance(e, ast.Name) and not self.assigned(fn, e.id) or isinstance(e, ast.Name) and any(
                            isinstance(v, ast.List) for v in self.assigned(fn, e.id)):
                        # (a list made with .append(text))
                        t = []
                        for n in ast.walk(fn):
                            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "append"
                                    and isinstance(n.func.value, ast.Name) and n.func.value.id == e.id):
                                more = self.texts(file, fn, n.args[0])
                                t = None if t is None or more is None else t + more
                    else:
                        t = self.texts(file, fn, e)
                    if t is None:
                        return None
                    got += t
                return got
            fns = self.target(file, scope, f)
            if fns:
                return [x for g, h in fns for x in self.returns(g, h)]
            return ["{v}"] if part else None
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):  # (note[:1000]: the text, cut short)
            return self.texts(file, fn, node.value, part)
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Call) and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)):  # (self.doctor_fix(...)["message"]: that key of the answers it returns)
            scope = self.code.enclosing(fn) if isinstance(fn, ast.Lambda) else fn
            got = []
            for g, h in self.target(file, scope, node.value.func):
                for value in _own_returns(h):
                    for d in [value] if isinstance(value, ast.Dict) else []:
                        for k, v in zip(d.keys, d.values):
                            if isinstance(k, ast.Constant) and k.value == node.slice.value:
                                more = self.texts(g, h, v, part)
                                if more is None:
                                    return None
                                got += more
            if got:
                return got
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Dict):  # ({"playit": "...", ...}[way]: any of them)
            got = [self.texts(file, fn, v, part) for v in node.value.values]
            return None if any(g is None for g in got) else [x for g in got for x in g]
        if isinstance(node, ast.Attribute) and node.attr == "message" and file == "manager.py":
            return ["{v}"]  # (Result.text's: read where the Result is made)
        if isinstance(node, ast.Attribute) and node.attr in ("message", "text") and file == "daemon.py":
            # (the update's own answer, manager.apply's Result: a job ends with it when it worked, raises it when not;
            # its ``text`` has lines about the owner's own mod files too)
            got = self.returns("manager.py", self.code.methods[("manager.py", "text")]) if node.attr == "text" else []
            for n in ast.walk(self.code.trees["manager.py"]):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "Result" and n.args
                        and isinstance(n.args[0], ast.Constant) and n.args[0].value is True):
                    got += self.texts("manager.py", fn, n.args[1])
            return got
        if isinstance(node, ast.Name) and (file, node.id) in self.values:
            return ["{v}"]
        if isinstance(node, ast.Name):
            sets = self.assigned(fn, node.id)
            if sets:
                got = [self.texts(file, fn, v, part) for v in sets]
                if all(g is not None for g in got):
                    got = [x for g in got for x in g]
                    for more in ([] if isinstance(fn, ast.Lambda) else ast.walk(fn)):  # (message += ", and ...")
                        if (isinstance(more, ast.AugAssign) and isinstance(more.op, ast.Add)
                                and isinstance(more.target, ast.Name) and more.target.id == node.id):
                            added = self.texts(file, fn, more.value, True)
                            if added is None:
                                return None
                            got += [x + y for x in got for y in added]
                    return got
        return ["{v}"] if part else None



def job_messages() -> Found:
    reader = Reader()
    code, found = reader.code, reader.found
    for file, tree in code.trees.items():
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("submit", "_job") and len(node.args) >= 2):
                continue
            if node.func.attr == "submit" and file not in ("daemon.py", "hub.py", "web.py"):
                continue
            scope = code.enclosing(node)
            if isinstance(node.args[1], ast.Name) and scope and node.args[1].id in [a.arg for a in scope.args.args]:
                continue  # (web.py's _job itself: its callers are the jobs)
            fns = reader.target(file, scope, node.args[1])
            if not fns:
                found.unread.append(f"{file}:{node.lineno} job fn {ast.unparse(node.args[1])[:80]}")
            for f, g in fns:
                reader.returns(f, g)
    for got in reader.answers.values():
        for text, where in got:
            if text.strip() and text.strip() != "{v}":
                found.texts.setdefault(_numbered(text), where)
    found.texts.pop("done", None)  # (submit()'s own word for a job with nothing to say: it has its entry)
    return found


if __name__ == "__main__":
    import sys
    f = job_messages()
    sys.stdout.reconfigure(encoding="utf-8")
    for t, w in sorted(f.texts.items(), key=lambda x: x[1]):
        print(f"{w:18} {t!r}")
    print("--- unread:")
    for u in f.unread:
        print(u)
