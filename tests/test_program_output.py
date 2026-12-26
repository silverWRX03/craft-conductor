"""What other programs answer is read whatever is in it (#645). One name with a letter this computer's own encoding
doesn't have (a running program's, a Tailscale user's) left no answer at all, and pages failed. And on Windows, none of
them opens a window."""
import ast
import os
import subprocess
import sys
import venv
from pathlib import Path
from types import SimpleNamespace

import pytest

import craft_conductor
from craft_conductor import peer, service, tailscale, tunnel, uninstall

status = tailscale.status  # (conftest.py puts a stand-in in its place for each test)
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
# (Á in UTF-8 has a byte Windows' usual encoding hasn't got; the second name isn't UTF-8 either)
NAMES = {"UTF-8": "\u00c1gi".encode(), "neither": b"\x81gi"}


def prints(folder: Path, data: bytes) -> list[str]:
    """How to start a program that answers ``data``."""
    script = folder / "answers.py"
    script.write_text(f"import sys\nsys.stdout.buffer.write({data!r})\n", encoding="utf-8")
    return [sys.executable, str(script)]


@pytest.fixture(params=NAMES)
def answering(request, tmp_path, monkeypatch):
    """Tailscale answers this, with somebody's name in it."""
    def answer(data: bytes) -> None:
        argv = prints(tmp_path, data.replace(b"NAME", NAMES[request.param]))
        monkeypatch.setattr(tailscale, "exe", lambda: argv[0])
        monkeypatch.setattr(tailscale, "_argv", lambda args: [*argv, *args])
        real = subprocess.run
        monkeypatch.setattr(uninstall.subprocess, "run", lambda args, **kw: real([*argv, *args[1:]] if args[0] == "tailscale" else args, **kw))
    return answer


def test_tailscales_status_is_read_whatever_the_names_in_it(answering):
    answering(b'{"BackendState": "Running", "Self": {"DNSName": "pc.tail1234.ts.net."}, "User": {"1": {"DisplayName": "NAME"}}}')
    got = status(8765)
    assert got["running"] and got["name"] == "pc.tail1234.ts.net"


def test_the_link_to_switch_serve_on_is_found(answering):
    answering(b"NAME, Serve is not enabled on your tailnet.\nTo enable, visit:\n\n  https://login.tailscale.com/f/serve?node=x\n")
    got = tailscale.serve(8765)
    assert got["enable_url"] == "https://login.tailscale.com/f/serve?node=x" and "Serve is not enabled" in got["message"]


def test_the_uninstaller_reads_what_tailscale_serves(answering):
    answering(b'{"TCP": {"443": {"HTTPS": true}}, "Name": "NAME"}')
    assert uninstall.SystemRunner().tailscale_serving("tailscale") is True


@pytest.mark.skipif(os.name != "nt", reason="Windows' list of programs")
def test_a_running_program_can_have_any_name(tmp_path):
    venv.EnvBuilder(with_pip=False).create(tmp_path / "v")
    program = (tmp_path / "v" / "Scripts" / "python.exe").rename(tmp_path / "v" / "Scripts" / "M\u00fcller.exe")
    running = subprocess.Popen([str(program), "-c", "print('on', flush=True); input()"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, **NO_WINDOW)
    try:
        assert running.stdout.readline().strip() == b"on"
        assert "m\u00fcller.exe" in uninstall._process_names()
    finally:
        running.communicate(b"\n", timeout=30)


@pytest.mark.skipif(os.name == "nt", reason="ps")
def test_a_running_program_can_have_any_name_on_a_mac_too(tmp_path, monkeypatch):
    argv, real = prints(tmp_path, b"/Applications/M\xfcller\n/usr/bin/java\n"), subprocess.run
    monkeypatch.setattr(uninstall.sys, "platform", "darwin")
    monkeypatch.setattr(uninstall.subprocess, "run", lambda args, **kw: real(argv, **kw))
    assert uninstall._process_names() == ["/applications/m\ufffdller", "/usr/bin/java"]


def test_what_a_command_says_is_passed_on_whatever_is_in_it(tmp_path):
    assert service._run(lambda args, **kw: subprocess.run(args, **kw, **NO_WINDOW), prints(tmp_path, b"Dienst \x81 l\xe4uft\n")).stdout.startswith("Dienst ")


def sources():
    """Craft Conductor's own files, each with its name and what's in it."""
    folder = Path(craft_conductor.__file__).parent
    for path in sorted(folder.rglob("*.py")):
        yield path.relative_to(folder).as_posix(), ast.parse(path.read_text(encoding="utf-8"))


def test_no_programs_answer_is_read_without_errors_replace():
    """A program's answer read as text needs errors="replace": without it, one strange letter and there's no answer."""
    read, without = 0, []
    for name, tree in sources():
        for node in ast.walk(tree):
            given = {k.arg: k.value for k in node.keywords} if isinstance(node, ast.Call) else {}
            as_text = any(isinstance(v := given.get(k), ast.Constant) and v.value is True for k in ("text", "universal_newlines"))
            if as_text or "encoding" in given and given.keys() & {"capture_output", "stdout"}:
                read += 1
                if "errors" not in given:
                    without.append(f"{name}:{node.lineno}")
    assert read > 15 and without == []


STARTS = {f"subprocess.{f}" for f in ("run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput")}
SHELL = {"os.system", "os.popen"}  # (these always open one)
# Every start without "no window", by file and function: a new one fails the test until it has it, or a reason here.
WITHOUT_NO_WINDOW = sorted([
    # Never on Windows
    "clipboard.py:read_text", "java.py:_rosetta", "java.py:process_mark", "peer.py:_mac", "service.py:_run",
    "service.py:control", "service.py:run_apart",
    "setup.py:total_ram_gb", "stats.py:_ps", "tunnel.py:agent_running", "uninstall.py:_process_names", "urlhandler.py:_linux",
    "remoteinstall.py:launch", "remoteinstall.py:launch",  # (a Mac's Terminal, and Linux's)
    # A window is what was asked for: the launcher, the folder, the installer, the command prompt to sign in to a server
    "join.py:open_launcher", "launchers.py:open_prism", "opener.py:_spawn", "tunnel.py:open_installer", "remoteinstall.py:launch",
    # Craft Conductor itself after an update: it goes on in the command prompt it was started in
    "selfupdate.py:restart",
])


def starts(tree: ast.AST):
    """Every start of a program, with the function it's in: subprocess's own, and through a name that stands for one
    (``runner=subprocess.run``, ``self._popen = popen``)."""
    names = STARTS | SHELL
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            names |= {a.asname or a.name for a in node.names if f"subprocess.{a.name}" in STARTS}
        elif isinstance(node, ast.arguments):
            last = [*node.posonlyargs, *node.args]
            given = [*zip(last[len(last) - len(node.defaults):], node.defaults), *zip(node.kwonlyargs, node.kw_defaults)]
            names |= {a.arg for a, default in given if default and ast.unparse(default) in STARTS}
    pairs = [(t, v) for n in ast.walk(tree) if isinstance(n, ast.Assign) for target in n.targets
             for t, v in (zip(target.elts, n.value.elts) if isinstance(target, ast.Tuple) and isinstance(n.value, ast.Tuple)
                          else [(target, n.value)])]
    names |= {ast.unparse(t) for t, v in pairs if ast.unparse(v) in names}

    def within(node: ast.AST, function):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call) and ast.unparse(child.func) in names:
                yield child, function
            yield from within(child, child if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else function)
    return within(tree, None)


def no_window(call: ast.Call, function) -> bool:
    """Whether it's started with "no window": said in the call, or in the options it's given (``**kwargs``)."""
    for k in call.keywords:
        said = ast.unparse(k.value)
        if k.arg in (None, "creationflags") and "NO_WINDOW" in said:
            return True
        if k.arg is None and isinstance(k.value, ast.Name) and function:
            for n in ast.walk(function):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
                if any(ast.unparse(t).split("[")[0] == said for t in targets) and n.value and "NO_WINDOW" in ast.unparse(n.value):
                    return True
    return False


def test_no_program_is_started_with_a_window():
    """Windows opens a window for every command-line program that's started without "no window" by a program that has
    none itself, as the download, and what watches an update: it flashed by when an update was put back."""
    found, without = 0, []
    for name, tree in sources():
        for call, function in starts(tree):
            found += 1
            if not no_window(call, function):
                without.append((f"{name}:{function.name if function else ''}", call.lineno))
    assert found > 30
    assert sorted(where for where, _ in without) == WITHOUT_NO_WINDOW, without


@pytest.mark.parametrize("source, wrong", [
    ("subprocess.run(a)", 1), ("subprocess.run(a, **NO_WINDOW)", 0), ("subprocess.Popen(a, creationflags=0x8)", 1),
    ("subprocess.check_output(a, creationflags=subprocess.CREATE_NO_WINDOW)", 0), ("os.system(a)", 1),
    ("def f(runner=subprocess.run): runner(a)", 1), ("def f(*, popen=subprocess.Popen): popen(a, **NO_WINDOW)", 0),
    ("class C:\n def __init__(self, run=subprocess.run): self.x, self._run = 1, run\n def f(self): self._run(a)", 1),
    ("def f():\n how = {}\n how['creationflags'] = 0x8 | 0x200\n subprocess.Popen(a, **how)", 1),
    ("def f():\n how = {}\n how['creationflags'] = subprocess.CREATE_NO_WINDOW\n subprocess.Popen(a, **how)", 0),
    ("from subprocess import Popen as start\nstart(a)", 1), ("rclone.run(a)", 0)])
def test_a_start_is_recognised_however_its_written(source, wrong):
    assert sum(not no_window(*start) for start in starts(ast.parse(source))) == wrong


def test_a_name_that_linux_cut_off_in_a_letter(tmp_path, monkeypatch):
    """Linux keeps 15 bytes of a program's name: \u0401 has two, and only the first one may be left of the last."""
    for pid, name in (("7", "\u0401" * 8), ("8", "playitd")):
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "comm").write_bytes(name.encode()[:15] + b"\n")

    class Linux:  # (what agent_running asks of the system)
        name, path = "posix", SimpleNamespace(isdir=lambda _: True)
        listdir = staticmethod(lambda _: ["7", "8"])
    monkeypatch.setattr(tunnel, "os", Linux)
    monkeypatch.setattr(tunnel, "open", lambda path, *a, **kw: open(tmp_path / Path(path).parent.name / "comm", *a, **kw), raising=False)
    assert tunnel.agent_running() is True

    monkeypatch.setattr(peer, "_holds", lambda entry, target: entry.name == "7")
    monkeypatch.setattr(peer, "_recent", [])
    found = peer._holder("socket:[1]", tmp_path)
    assert found == peer.Program(7, ("\u0401" * 8).encode()[:15].decode("utf-8", "replace"))
