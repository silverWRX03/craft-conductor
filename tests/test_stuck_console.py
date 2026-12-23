"""A server that hangs so badly that it doesn't read its console any more: Stop still ends it, and nothing else that
types into the console waits forever (#574)."""

import sys
import threading
import time

import pytest

from craft_conductor import process
from craft_conductor.process import ConsoleStuck, ServerProcess

FROZEN = "import time\nprint(']: Done (1.0s)!', flush=True)\ntime.sleep(300)\n"
# Reads its console only once the file named on its command line is there, then until "stop".
WAKES = """
import os, sys, time
print("]: Done (1.0s)!", flush=True)
while not os.path.exists(sys.argv[1]):
    time.sleep(0.05)
for line in sys.stdin:
    print("got", line.strip()[:40], flush=True)
    if line.strip() == "stop":
        break
"""


def stuck(tmp_path, monkeypatch, script=FROZEN, *args):
    """A running server whose console is full."""
    monkeypatch.setattr(process, "SEND_WAIT", 0.3)
    proc = ServerProcess([sys.executable, "-c", script, *args], tmp_path, echo=False)
    proc.start()
    assert proc.wait_ready(20)
    with pytest.raises(ConsoleStuck):
        for _ in range(500):
            proc.send("say " + "x" * 5000)
    return proc


def console_threads():
    return [t for t in threading.enumerate() if t.name == "server-console"]


def test_stop_ends_a_server_that_doesnt_read_its_console(tmp_path, monkeypatch):
    before = len(console_threads())
    proc = stuck(tmp_path, monkeypatch)
    began = time.monotonic()
    proc.stop(timeout=1)
    assert not proc.running and time.monotonic() - began < 10
    deadline = time.monotonic() + 10
    while len(console_threads()) > before and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(console_threads()) <= before  # (the write that waited has ended with the server)


def test_nothing_else_waits_for_a_frozen_server(tmp_path, monkeypatch):
    proc = stuck(tmp_path, monkeypatch)
    try:
        time.sleep(0.4)
        began = time.monotonic()
        with pytest.raises(ConsoleStuck, match="isn't reading its console"):
            proc.send("list")
        proc.say("Server stopping in 1 minute")  # (the warning before a stop: told in the log, the stop goes on)
        assert proc.players_online() is None
        assert proc.pause_saving() is False  # (a backup still copies its files)
        proc.resume_saving()
        assert time.monotonic() - began < 2
    finally:
        proc.stop(timeout=0.1)


def test_a_server_that_reads_on_gets_stop_and_not_what_was_given_up(tmp_path, monkeypatch):
    proc = stuck(tmp_path, monkeypatch, WAKES, str(tmp_path / "wake"))
    with pytest.raises(ConsoleStuck):
        proc.send("op Steve")
    done = threading.Thread(target=proc.stop, args=(20,))
    done.start()
    time.sleep(0.5)
    (tmp_path / "wake").write_text("")
    done.join(20)
    assert not proc.running and proc.returncode == 0  # (it stopped by itself: not ended by force)
    assert proc.lines[-1] == "got stop" and "got op Steve" not in proc.lines


def test_commands_sent_at_once_dont_mix(tmp_path):
    (tmp_path / "wake").write_text("")
    proc = ServerProcess([sys.executable, "-c", WAKES, str(tmp_path / "wake")], tmp_path, echo=False)
    proc.start()
    threads = [threading.Thread(target=lambda n=n: [proc.send(f"say {n}-{i}") for i in range(20)]) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    proc.stop(timeout=20)
    got = [x for x in proc.lines if x.startswith("got say")]
    assert sorted(got) == sorted(f"got say {n}-{i}" for n in range(8) for i in range(20))
    for n in range(8):  # (and each sender's in the order it sent them)
        assert [x for x in got if x.startswith(f"got say {n}-")] == [f"got say {n}-{i}" for i in range(20)]
    with pytest.raises(RuntimeError):
        proc.send("list")
