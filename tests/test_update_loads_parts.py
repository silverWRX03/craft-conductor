"""An update replaces the program's own file while the old copy still runs: every part must be loaded before that (#801).

The standalone program (PyInstaller) reads a module from its own file when it's first imported. The tests run from
the source, so they can't see that fail: they check that nothing is left to import instead."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from craft_conductor import selfupdate

PACKAGE = Path(selfupdate.__file__).parent
ENV = {**os.environ, "PYTHONPATH": str(PACKAGE.parent)}


def late_imports() -> dict[str, str]:
    """Every module that's imported inside a function somewhere in Craft Conductor, and where."""
    found: dict[str, str] = {}
    for f in sorted(PACKAGE.glob("*.py")):
        for fn in ast.walk(ast.parse(f.read_text("utf-8"))):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            for n in ast.walk(fn):
                if isinstance(n, ast.Import):
                    names = [a.name for a in n.names]
                elif isinstance(n, ast.ImportFrom) and n.level:  # (from . import a, b / from .a import x)
                    names = [f"craft_conductor.{n.module}"] if n.module else [f"craft_conductor.{a.name}" for a in n.names]
                elif isinstance(n, ast.ImportFrom):
                    names = [n.module or ""]
                else:
                    continue
                for name in names:
                    found.setdefault(name, f"{f.name}:{n.lineno}")
    return found


def test_everything_that_a_function_imports_is_loaded_before_the_update(tmp_path):
    code = ("import json, sys; from craft_conductor import selfupdate; before = sorted(sys.modules); selfupdate.load_every_part(); "
            "print(json.dumps([before, sorted(sys.modules)]))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=tmp_path, env=ENV)
    before, loaded = json.loads(out.stdout.splitlines()[-1])
    late = late_imports()
    assert "craft_conductor.service" in late and "craft_conductor.service" not in before  # (the one that stopped every update)
    missing = {}
    for name, where in late.items():
        if name in loaded or name == "craft_conductor.__version__":
            continue
        if name.startswith("craft_conductor."):  # (from . import something that isn't a module: a name of the package)
            if (PACKAGE / f"{name.split('.', 1)[1]}.py").is_file():
                missing[name] = where
        elif subprocess.run([sys.executable, "-c", f"import {name}"], capture_output=True, cwd=tmp_path).returncode == 0:
            missing[name] = where  # (one that this system doesn't have can't be missed: winreg on Linux, fcntl on Windows)
    # Compiled modules lie beside the program, not in its file: they can be loaded at any time.
    assert {n: w for n, w in missing.items() if n not in ("fcntl", "winreg", "msvcrt", "_winapi", "pwd", "grp", "termios")} == {}


@pytest.mark.parametrize("packed", [True, False])
def test_the_parts_are_loaded_before_anything_is_replaced(monkeypatch, packed):
    done = []
    monkeypatch.setattr(selfupdate, "load_every_part", lambda: done.append("loaded"))
    monkeypatch.setattr(selfupdate, "install_method", lambda release=None: (True, ""))
    monkeypatch.setattr(selfupdate, "frozen", lambda: packed)
    monkeypatch.setattr(selfupdate, "install_binary", lambda *a: done.append("replaced") or "binary")
    monkeypatch.setattr(selfupdate, "install_wheel", lambda *a: done.append("replaced") or "wheel")
    selfupdate.install(selfupdate.Release.from_dict({"version": "99.0.0", "tag": "v99.0.0"}), http=object())
    assert done == ["loaded", "replaced"]


def test_a_part_that_cannot_be_loaded_does_not_stop_the_update(monkeypatch):
    asked = []

    def load(name):
        asked.append(name)
        raise ImportError("not on this system")
    monkeypatch.setattr(selfupdate.importlib, "import_module", load)
    selfupdate.load_every_part()
    assert "craft_conductor.service" in asked and "ctypes" in asked
    assert "craft_conductor.__main__" not in asked  # (that one is the program itself)
