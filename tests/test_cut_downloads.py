"""A download that's cut off part-way isn't used (#752): a loader's installer has no checksum that would tell."""
import gzip
import hashlib
import json
import socket
import struct
import threading

import pytest

from craft_conductor import http as httpmod, join, lock as lockmod
from craft_conductor.http import CutOff, HashMismatch, HttpClient, HttpError

from conftest import FakeLoader
from test_friends import launcher, pack  # noqa: F401 (a fixture)
from test_manager import manager, update

JAR = bytes(range(256)) * 800


class Site:
    """A website that gives one answer (the bytes as they are) per connection, the last one again and again."""

    def __init__(self, answers):
        self.answers, self.asked = answers, 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}/loader-installer.jar"
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            answer = self.answers[min(self.asked, len(self.answers) - 1)]
            self.asked += 1
            reset = isinstance(answer, tuple)
            with c:
                c.recv(4096)
                c.sendall(answer[0] if reset else answer)
                if reset:  # (the connection breaks, instead of ending)
                    c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if httpmod._WINDOWS else "ii", 1, 0))
                else:
                    c.shutdown(socket.SHUT_WR)


def answer(body, *headers, length=None):
    lines = ["HTTP/1.1 200 OK", "Connection: close", *headers, *([] if length is None else [f"Content-Length: {length}"])]
    return "\r\n".join(lines).encode() + b"\r\n\r\n" + body


def pieces(body, end=True):
    return f"{len(body):x}\r\n".encode() + body + b"\r\n" + (b"0\r\n\r\n" if end else b"")


CUT = answer(JAR[:90_000], length=len(JAR))
WHOLE = answer(JAR, length=len(JAR))


@pytest.fixture
def site(monkeypatch):
    made = []
    monkeypatch.setattr(httpmod.time, "sleep", lambda s: None)

    def make(*answers):
        made.append(Site(answers))
        return made[-1]
    yield make
    for s in made:
        s.sock.close()


@pytest.mark.parametrize("cut", [CUT, (CUT,), answer(pieces(JAR[:90_000], end=False), "Transfer-Encoding: chunked"), answer(b"", length=9)],
                         ids=["ended", "broken", "in pieces", "nothing came"])
def test_a_download_that_is_cut_off_is_tried_again(site, tmp_path, cut):
    s, seen = site(cut, WHOLE), []
    dest = HttpClient().download(s.url, tmp_path / "a" / "x.jar", progress=lambda got, total: seen.append(got))
    assert dest.read_bytes() == JAR and s.asked == 2 and seen[-1] == len(JAR)
    assert [p.name for p in dest.parent.iterdir()] == ["x.jar"]


@pytest.mark.parametrize("sums", [{}, {"sha1": hashlib.sha1(JAR).hexdigest()}], ids=["no checksum", "with one"])
def test_one_that_is_cut_off_every_time_fails_in_plain_words(site, tmp_path, sums):
    s = site(CUT)
    (tmp_path / "a").mkdir()
    kept = tmp_path / "a" / "x.jar"
    kept.write_bytes(b"the one before")
    with pytest.raises(CutOff) as e:
        HttpClient().download(s.url, kept, **sums)
    assert isinstance(e.value, HttpError) and s.asked == 3
    assert str(e.value) == e.value.friendly == ("the download from 127.0.0.1 was cut off before it was complete, "
                                                "so it wasn't used; try again")
    assert kept.read_bytes() == b"the one before" and [p.name for p in kept.parent.iterdir()] == ["x.jar"]


def test_what_a_site_may_say_of_the_length_does_no_harm(site, tmp_path):
    def got(reply, **sums):
        s = site(reply)
        data = HttpClient().download(s.url, tmp_path / "x", **sums).read_bytes()
        assert s.asked == 1
        return data
    assert got(answer(JAR)) == JAR                                                          # (none)
    assert got(answer(JAR, "Content-Length: many")) == JAR
    assert got(answer(pieces(JAR), "Transfer-Encoding: chunked")) == JAR
    assert got(answer(pieces(JAR), "Transfer-Encoding: chunked", length=5)) == JAR          # (means nothing there)
    small = gzip.compress(JAR)
    assert got(answer(small, "Content-Encoding: gzip", length=len(small))) == small         # (the length of what's sent)
    assert got(answer(JAR, length=len(JAR) + 7), sha256=hashlib.sha256(JAR).hexdigest()) == JAR  # (its checksum is right)
    assert got(answer(b"", length=0)) == b""


def test_a_whole_file_that_is_another_one_isnt_asked_for_again(site, tmp_path):
    s = site(WHOLE)
    with pytest.raises(HashMismatch):
        HttpClient().download(s.url, tmp_path / "x", sha1="0" * 40)
    assert s.asked == 1


def test_a_full_disk_isnt_taken_for_a_cut_download(site, tmp_path):
    s = site(WHOLE)

    def full(got, total):
        raise OSError(28, "No space left on device")
    with pytest.raises(OSError, match="No space"):
        HttpClient().download(s.url, tmp_path / "x", progress=full)
    assert s.asked == 1


def test_an_update_whose_loader_is_cut_off_is_made_the_next_time(site, make_config, http, monkeypatch):
    m = manager(make_config(), http, ["1.21.1"])
    assert update(m).ok
    m.mojang.set_releases(["1.21.1", "1.21.2"])
    s, install = site(CUT), FakeLoader.install

    def through_the_net(self, minecraft, version, dest, java):
        HttpClient().download(s.url, dest / "installer.jar")
        return install(self, minecraft, version, dest, java)
    monkeypatch.setattr(FakeLoader, "install", through_the_net)
    result = update(m)
    assert not result.ok and result.message == (
        "could not prepare update (Minecraft 1.21.1 -> 1.21.2): the download from 127.0.0.1 was cut off before it was "
        "complete, so it wasn't used; try again")
    assert m.lock.minecraft == "1.21.1" and not lockmod.load(m.config.root).failed_plans   # (nothing is wrong with it)
    s.answers = (WHOLE,)
    assert update(m).ok and m.lock.minecraft == "1.21.2"


def test_on_a_friends_pc_the_cut_installer_isnt_run(site, launcher, http, monkeypatch):  # noqa: F811
    s, ran = site(CUT), []
    monkeypatch.setattr(join, "NEOFORGE_MAVEN", s.url)
    monkeypatch.setattr(http, "download", HttpClient().download)
    j = join.Joiner(join.Invite("h", 1, "A" * 24), mc_dir=launcher, http=http, say=lambda s: None,
                    run=lambda *a, **k: ran.append(a), java_probe=lambda binary: 21)
    [r] = j.run_targets(pack(loader="neoforge", loader_version="21.1.1"), ["minecraft"], open_after=False)
    assert not r["ok"] and "was cut off before it was complete" in r["message"] and not ran
    assert "craft-conductor-weekend-survival" not in json.loads((launcher / "launcher_profiles.json").read_text())["profiles"]
