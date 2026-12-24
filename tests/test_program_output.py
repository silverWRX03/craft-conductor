"""What other programs answer is read whatever is in it (#645). One name with a letter this computer's own encoding
doesn't have (a running program's, a Tailscale user's) left no answer at all, and pages failed."""
import ast
import os
import subprocess
import sys
import venv
from pathlib import Path

import pytest

import craft_conductor
from craft_conductor import service, tailscale, uninstall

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


def test_no_programs_answer_is_read_without_errors_replace():
    """A program's answer read as text needs errors="replace": without it, one strange letter and there's no answer."""
    source, read, without = Path(craft_conductor.__file__).parent, 0, []
    for path in source.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            given = {k.arg: k.value for k in node.keywords} if isinstance(node, ast.Call) else {}
            as_text = any(isinstance(v := given.get(k), ast.Constant) and v.value is True for k in ("text", "universal_newlines"))
            if as_text or "encoding" in given and given.keys() & {"capture_output", "stdout"}:
                read += 1
                if "errors" not in given:
                    without.append(f"{path.relative_to(source).as_posix()}:{node.lineno}")
    assert read > 15 and without == []
