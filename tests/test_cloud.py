"""Backups in the cloud (roadmap 40, cloud.py): rclone downloaded and checked, connecting (a browser
sign-in, or S3-style keys), each backup copied in the background, the newest few kept there, and a
backup downloaded back. rclone itself is a fake here (FakeRclone): a cloud in a dict."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import sys
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import backup, cloud
from craft_conductor.cloud import CloudError

from test_web import wait_for


@pytest.fixture(autouse=True)
def no_built_in_google_client(monkeypatch):
    """(as when run from the source: no Google client baked in, whatever this computer's build left behind)"""
    monkeypatch.setitem(sys.modules, "craft_conductor._buildkeys", SimpleNamespace())


# ------------------------------------------------------------------ a fake rclone
class FakeProc:
    def __init__(self, lines, code=0, on_wait=None):
        self.stdout = io.StringIO("".join(line + "\n" for line in lines))
        self.code, self.returncode, self.on_wait, self.killed = code, None, on_wait, False

    def wait(self):
        if self.on_wait:
            self.on_wait()
        self.returncode = self.code
        return self.code

    def kill(self):
        self.killed = True


class Waiting:
    """``rclone authorize``'s output: its link, then (once the service's answer came back) the token."""

    def __init__(self, first, rest):
        self.first, self.rest, self.answered = list(first), rest, threading.Event()

    def __iter__(self):
        yield from (line + "\n" for line in self.first)
        if self.answered.wait(10):
            yield from (line + "\n" for line in self.rest())


class FakeRclone:
    """rclone's commands Craft Conductor uses, on a cloud kept in ``files`` (path -> bytes); ``get`` is
    rclone's own sign-in pages (http://127.0.0.1:53682/)."""

    LINK = "https://accounts.google.com/o/oauth2/auth?client_id=test&state=abcDEF123"

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.calls: list[list[str]] = []
        self.envs: list[dict] = []
        self.fail: dict[str, str] = {}     # command -> its error
        self.token = {"access_token": "test-access", "token_type": "Bearer", "refresh_token": "test-refresh"}
        self.link = self.LINK
        self.asked: list[str] = []         # the pages of rclone's asked for
        self.waiting: Waiting | None = None
        self.refusal: list[str] = []       # what rclone authorize prints when the service refused (no code)

    def get(self, url):
        self.asked.append(url)
        if url == "http://127.0.0.1:53682/auth?state=abcDEF123":
            return 307, self.link
        if url.startswith("http://127.0.0.1:53682/?") and "state=abcDEF123" in url and "code=" in url:
            self.waiting.answered.set()
            return 200, ""
        return 404, ""

    @staticmethod
    def _path(arg: str) -> str:
        return arg.split(":", 1)[1] if arg.startswith(cloud.REMOTE + ":") else arg

    def _args(self, argv):
        assert argv[1] == "--config" and argv[3] == "--ask-password=false"
        self.calls.append(argv[4:])
        return argv[2], argv[4:]

    def run(self, argv, capture_output=True, input=None, timeout=None, env=None, **kw):
        assert capture_output and timeout
        self.envs.append(env)
        conf, args = self._args(argv)
        cmd = args[0]
        if cmd in self.fail:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=f"2026/11/30 10:00:00 ERROR : {self.fail[cmd]}\n".encode())
        out = b""
        if cmd == "lsjson":
            folder = self._path(args[-1]).rstrip("/") + "/"
            names = [p for p in self.files if p.startswith(folder) and "/" not in p[len(folder):]]
            if not names and "--dirs-only" not in args:
                return SimpleNamespace(returncode=3, stdout=b"", stderr=b"ERROR : directory not found\n")
            out = json.dumps([{"Name": p[len(folder):], "Size": len(self.files[p]), "ModTime": "2026-11-30T10:00:00Z"}
                              for p in sorted(names)]).encode()
        elif cmd == "cat":
            p = self._path(args[1])
            if p not in self.files:
                return SimpleNamespace(returncode=3, stdout=b"", stderr=b"ERROR : error listing: directory not found\n")
            out = self.files[p]
        elif cmd == "rcat":
            self.files[self._path(args[1])] = input
        elif cmd == "deletefile":
            del self.files[self._path(args[1])]
        elif cmd == "mkdir":
            pass
        elif cmd == "copyto":  # (a small file, waited for: a backup's details)
            src, dest = args[1], args[2]
            if src.startswith(cloud.REMOTE + ":"):
                Path(dest).write_bytes(self.files[self._path(src)])
            else:
                self.files[self._path(dest)] = Path(src).read_bytes()
        elif cmd == "about":
            out = json.dumps({"total": 100, "used": 40, "free": 60}).encode()
        else:
            raise AssertionError(f"rclone {cmd} wasn't expected")
        return SimpleNamespace(returncode=0, stdout=out, stderr=b"")

    def popen(self, argv, **kw):
        assert "shell" not in kw and kw["stdin"] is not None
        self.envs.append(kw["env"])
        conf, args = self._args(argv)
        cmd = args[0]
        if cmd == "authorize":
            assert "--auth-no-open-browser" in args
            proc = FakeProc([])
            given = [a for a in args[1:] if not a.startswith("--")]

            def answer():  # (as rclone 1.76 prints it: given settings, it answers with them encoded, #507)
                if self.refusal:  # (the browser came back with the service's error instead of a code)
                    proc.code = 1
                    return self.refusal
                out = json.dumps(self.token)
                if len(given) == 2:
                    out = base64.b64encode(json.dumps({"token": out}).encode()).decode().rstrip("=")
                return ["Paste the following into your remote machine --->", out, "<---End paste"]
            self.waiting = proc.stdout = Waiting(
                ["NOTICE: Please go to the following link: http://127.0.0.1:53682/auth?state=abcDEF123",
                 "NOTICE: Log in and authorize rclone for access", "NOTICE: Waiting for code..."], answer)
            return proc
        if cmd == "copyto":
            if cmd in self.fail:
                return FakeProc([json.dumps({"level": "error", "msg": self.fail[cmd]})], code=1)
            src, dest = args[1], args[2]
            stats = [json.dumps({"level": "notice", "msg": "stats", "stats": {"bytes": 50, "totalBytes": 100}})]

            def copy():
                if src.startswith(cloud.REMOTE + ":"):
                    Path(dest).write_bytes(self.files[self._path(src)])
                else:
                    self.files[self._path(dest)] = Path(src).read_bytes()
            return FakeProc(stats, on_wait=copy)
        raise AssertionError(f"rclone {cmd} wasn't expected")


def tools_with_rclone(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    exe = cloud.program_path(folder)
    exe.write_bytes(b"pretend rclone")
    (folder / cloud.STATE).write_text(json.dumps({"version": cloud.VERSION, "sha256": hashlib.sha256(b"pretend rclone").hexdigest()}))
    return folder


def make_cloud(tmp_path, fake=None, http=None, notes=None):
    fake = fake or FakeRclone()
    tools = tools_with_rclone(tmp_path / "tools")
    notes = notes if notes is not None else []
    c = cloud.Cloud(tmp_path / "state", lambda: tools, http, notify=notes.append, run=fake.run, popen=fake.popen, get=fake.get)
    return c, fake


def connect_s3(c):
    return c.connect_s3("Other", "https://s3.example.test", "", "my-bucket", "TESTKEYID", "test-secret-value")


def a_backup(folder: Path, name="20261130-100000-test.tar.gz", data=b"backup bytes") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    p.write_bytes(data)
    return p


# ------------------------------------------------------------------ the program
def test_rclone_is_pinned_for_each_computer():
    assert cloud.asset_name("Windows", "AMD64") == f"rclone-{cloud.VERSION}-windows-amd64.zip"
    assert cloud.asset_name("Linux", "aarch64") == f"rclone-{cloud.VERSION}-linux-arm64.zip"
    assert cloud.asset_name("Linux", "armv7l") == f"rclone-{cloud.VERSION}-linux-arm-v7.zip"
    assert cloud.asset_name("Darwin", "arm64") == f"rclone-{cloud.VERSION}-osx-arm64.zip"
    assert cloud.asset_name("Linux", "mips") is None
    for name, (sha, size) in cloud.ZIPS.items():
        assert name.startswith(f"rclone-{cloud.VERSION}-") and re.fullmatch(r"[0-9a-f]{64}", sha) and 20 << 20 < size < 60 << 20


class ZipHttp:
    def __init__(self, content: bytes):
        self.content, self.urls = content, []

    def download(self, url, dest, sha256=None, max_bytes=None, progress=None):
        self.urls.append(url)
        dest.write_bytes(self.content)
        if hashlib.sha256(self.content).hexdigest() != sha256 or len(self.content) > max_bytes:
            dest.unlink()
            raise ValueError("checksum mismatch")
        return dest


def zipped(name: str, inner: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for path, data in inner.items():
            z.writestr(name.removesuffix(".zip") + "/" + path, data)
    return buf.getvalue()


def test_the_download_is_checked_and_only_the_program_is_kept(tmp_path, monkeypatch):
    name = f"rclone-{cloud.VERSION}-test-amd64.zip"
    exe = cloud.program_path(tmp_path).name
    good = zipped(name, {exe: b"the real rclone", "README.txt": b"readme", "../evil": b"x"})
    monkeypatch.setitem(cloud.ZIPS, name, (hashlib.sha256(good).hexdigest(), len(good)))
    tools = tmp_path / "tools"
    with pytest.raises(ValueError):   # (changed on the way)
        cloud.download(ZipHttp(good + b"!"), tools, name=name)
    assert not cloud.installed(tools) and not list(tools.iterdir())
    empty = zipped(name, {"README.txt": b"readme"})
    monkeypatch.setitem(cloud.ZIPS, name, (hashlib.sha256(empty).hexdigest(), len(empty)))
    with pytest.raises(CloudError, match="didn't hold the program"):
        cloud.download(ZipHttp(empty), tools, name=name)
    assert not list(tools.iterdir())

    monkeypatch.setitem(cloud.ZIPS, name, (hashlib.sha256(good).hexdigest(), len(good)))
    http = ZipHttp(good)
    path = cloud.download(http, tools, name=name)
    assert http.urls == [f"https://github.com/rclone/rclone/releases/download/{cloud.VERSION}/{name}"]
    assert path.read_bytes() == b"the real rclone" and sorted(p.name for p in tools.iterdir()) == sorted([exe, cloud.STATE])
    assert cloud.verify(tools) == str(path)
    path.write_bytes(b"changed afterwards")
    with pytest.raises(CloudError, match="changed since"):
        cloud.verify(tools)
    # An older version downloaded before: downloaded again.
    (tools / cloud.STATE).write_text(json.dumps({"version": "v1.60.0", "sha256": "0" * 64}))
    assert cloud.installed(tools) == {}


def test_rclone_runs_without_secrets_or_its_own_settings_from_the_environment(monkeypatch):
    monkeypatch.setenv("RCLONE_CONFIG", "/somewhere/else.conf")
    monkeypatch.setenv("RCLONE_CONFIG_CC_TYPE", "local")
    monkeypatch.setenv("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "test-not-a-key")
    env = cloud.child_env()
    assert not [k for k in env if k.upper().startswith("RCLONE")] and "CRAFT_CONDUCTOR_CURSEFORGE_API_KEY" not in env


def test_a_setting_cant_add_another():
    assert cloud.conf_text({"type": "s3", "region": "eu"}) == "[cc]\ntype = s3\nregion = eu\n"
    with pytest.raises(CloudError):
        cloud.conf_text({"type": "s3", "region": "eu\n[other]\ntype = local"})


def test_rclone_errors_are_said_in_a_line():
    assert cloud.why("2026/11/30 10:00:00 NOTICE: starting\n2026/11/30 10:00:01 ERROR : Failed to copy: quota exceeded\n") \
        == "Failed to copy: quota exceeded"
    assert cloud.why(json.dumps({"level": "error", "msg": "couldn't connect"})) == "couldn't connect"
    assert cloud.why("") == "rclone stopped with an error"
    assert cloud.expired("oauth2: cannot fetch token: 400 Bad Request Response: invalid_grant")
    assert cloud.expired("InvalidAccessKeyId: The key doesn't exist") and not cloud.expired("quota exceeded")


# ------------------------------------------------------------------ connecting
def test_s3_keys_are_tried_then_kept_in_a_file_of_this_accounts_own(tmp_path):
    c, fake = make_cloud(tmp_path)
    for bad, words in ((("Other", "", "", "my-bucket", "k", "s"), "endpoint"),
                       (("Other", "http://plain.example.test", "", "my-bucket", "k", "s"), "https://"),
                       (("Other", "https://s3.example.test", "", "My Bucket", "k", "s"), "bucket name"),
                       (("Other", "https://s3.example.test", "", "my-bucket", "", "s"), "access key"),
                       (("Nope", "https://s3.example.test", "", "my-bucket", "k", "s"), "which storage")):
        with pytest.raises(CloudError, match=words):
            c.connect_s3(*bad)
    fake.fail["lsjson"] = "SignatureDoesNotMatch: wrong secret"
    with pytest.raises(CloudError, match="SignatureDoesNotMatch"):
        connect_s3(c)
    assert not c.connected() and not (c.dir / "trial.conf").exists()
    del fake.fail["lsjson"]
    info = connect_s3(c)
    assert info["connected"] and info["label"] == "Backblaze B2 or another" and info["bucket"] == "my-bucket"
    conf = (c.dir / cloud.CONF).read_text()
    assert "secret_access_key = test-secret-value" in conf and "endpoint = https://s3.example.test" in conf
    # The secret is in the file, never on a command line, nor in what the page gets.
    assert not any("test-secret-value" in " ".join(call) for call in fake.calls)
    assert "test-secret-value" not in json.dumps(c.info()) and "test-secret-value" not in (c.dir / cloud.CONNECTION).read_text()
    # A wrong key tried later doesn't replace the working one.
    fake.fail["lsjson"] = "AccessDenied"
    with pytest.raises(CloudError):
        c.connect_s3("AWS", "", "us-east-1", "other-bucket", "k2", "s2")
    assert c.connection()["bucket"] == "my-bucket"


def test_a_sign_in_from_another_device_keeps_the_token_and_asks_drive_for_its_own_files_only(tmp_path):
    c, fake = make_cloud(tmp_path)
    c.start_signin("drive")
    wait_for(lambda: c.info()["signin"]["link"] == fake.LINK)   # (the service's own page: opened on any device)
    authorize = next(call for call in fake.calls if call[0] == "authorize")
    assert authorize[1] == "drive" and "=" not in authorize[2]   # (rclone refuses padding: #398)
    assert json.loads(__import__("base64").urlsafe_b64decode(authorize[2] + "=" * (-len(authorize[2]) % 4))) == {"scope": "drive.file"}
    # On a phone, the browser ends on http://127.0.0.1:53682/?... (the phone itself): its address is pasted.
    good = "http://127.0.0.1:53682/?state=abcDEF123&code=test-code&scope=https://www.googleapis.com/auth/drive.file"
    for bad, words in (("https://example.test/?state=abcDEF123&code=x", "isn't the address"),
                       ("http://127.0.0.1:8080/?state=abcDEF123&code=x", "isn't the address"),
                       ("http://127.0.0.1:53682/admin?state=abcDEF123&code=x", "isn't the address"),
                       ("http://user:pw@127.0.0.1:53682/?state=abcDEF123&code=x", "isn't the address"),
                       ("http://127.0.0.1:53682/?state=other&code=x", "another sign-in"),
                       ("http://127.0.0.1:53682/?state=abcDEF123&error=access_denied", "Google Drive wasn't allowed access"),
                       ("http://127.0.0.1:53682/?state=abcDEF123&error=server_error", r"refused \(server_error\)"),
                       ("http://127.0.0.1:53682/?state=abcDEF123", "no sign-in code"),
                       ("http://127.0.0.1:53682/", "no sign-in code.*whole address"),   # (all a phone's page shows, #506)
                       ("not an address at all", "isn't the address")):
        with pytest.raises(CloudError, match=words):
            c.finish_signin(bad)
    assert [u for u in fake.asked if "code=" in u] == []   # (nothing wrong was handed on)
    c.finish_signin(good)
    wait_for(lambda: c.signin.state == "done" and c.connected())
    assert fake.asked[-1] == "http://127.0.0.1:53682/?" + good.split("?", 1)[1]
    conf = (c.dir / cloud.CONF).read_text()
    assert "type = drive" in conf and "scope = drive.file" in conf and '"refresh_token": "test-refresh"' in conf
    info = c.info()
    assert info["label"] == "Google Drive" and "test-refresh" not in json.dumps(info) and c.signin.token == ""
    with pytest.raises(CloudError, match="no sign-in waiting"):
        c.finish_signin(good)
    with pytest.raises(CloudError):
        c.start_signin("s3")


def test_rclones_answer_is_read_plain_or_encoded():
    """rclone authorize prints the token's JSON, or, given settings (Drive's drive.file scope), the settings
    encoded: unpadded base64 of {"token": "<the token's JSON>"} (#507: it never connected)."""
    token = '{"access_token":"test-access","refresh_token":"test-refresh","expiry":"2026-12-15T13:00:00Z"}'
    blob = base64.b64encode(json.dumps({"token": token}).encode()).decode().rstrip("=")
    def pasted(answer):
        return f"NOTICE: Got code\nPaste the following into your remote machine --->\n{answer}\n<---End paste\n"
    for answer in (token, blob, blob[:40] + "\n" + blob[40:]):
        assert cloud.answer_token(pasted(answer)) == token
    for answer in ("", "not base64 at all!", base64.b64encode(b"[1]").decode(),
                   base64.b64encode(json.dumps({"token": '{"error": "x"}'}).encode()).decode(),
                   base64.b64encode(json.dumps({"token": 5}).encode()).decode()):
        assert cloud.answer_token(pasted(answer)) == ""
    assert cloud.answer_token("no answer at all") == ""


def test_google_drive_through_your_own_client_id(tmp_path):
    """rclone's shared Google app is limited for everyone at once (Error 403: rate_limit_exceeded, #473): your own
    Google client signs in instead. Its secret goes to rclone in its environment, never on its command line, and
    is kept with the sign-in (rclone renews it through the same client)."""
    c, fake = make_cloud(tmp_path)
    client_id, secret = "123456789012-abcdefgh1234.apps.googleusercontent.com", "test-client-secret"
    for kw, words in ((dict(client_id="nope"), "isn't a Google client ID"),
                      (dict(client_id=client_id, client_secret="x"), "isn't the client secret"),
                      (dict(client_id=client_id, client_secret=secret, service="dropbox"), "Google Drive only")):
        with pytest.raises(CloudError, match=words):
            c.start_signin(kw.pop("service", "drive"), **kw)
    assert not any(call[0] == "authorize" for call in fake.calls)
    c.start_signin("drive", client_id, secret)
    wait_for(lambda: c.info()["signin"]["link"])
    authorize = next(call for call in fake.calls if call[0] == "authorize")
    assert secret not in " ".join(authorize) and client_id not in " ".join(authorize)
    env = fake.envs[-1]
    assert env["RCLONE_DRIVE_CLIENT_ID"] == client_id and env["RCLONE_DRIVE_CLIENT_SECRET"] == secret
    assert secret not in json.dumps(c.info())
    c.finish_signin("http://127.0.0.1:53682/?state=abcDEF123&code=test-code")
    wait_for(lambda: c.signin.state == "done" and c.connected())
    conf = (c.dir / cloud.CONF).read_text()
    assert f"client_id = {client_id}" in conf and f"client_secret = {secret}" in conf and "scope = drive.file" in conf
    # Sign in again (the page gives no client): through the same client, not rclone's shared one (#515)
    c.start_signin("drive")
    wait_for(lambda: c.info()["signin"]["link"])
    assert fake.envs[-1]["RCLONE_DRIVE_CLIENT_ID"] == client_id and fake.envs[-1]["RCLONE_DRIVE_CLIENT_SECRET"] == secret
    c.signin.cancel()
    # without one, rclone's own environment (nothing of Craft Conductor's) as before
    c2, fake2 = make_cloud(tmp_path / "two")
    c2.start_signin("drive")
    wait_for(lambda: c2.info()["signin"]["link"])
    assert not any(k.startswith("RCLONE") for k in fake2.envs[-1])


def test_google_drive_through_craft_conductors_own_client(tmp_path, monkeypatch):
    """A release build has Craft Conductor's own Google client baked in (#473): Drive signs in through it, not
    rclone's shared one that Google limits for everyone at once. It's kept with the sign-in (rclone renews it through
    the same client), your own client wins over it, and other services never get it."""
    ours = ("123456789012-craftconductor0.apps.googleusercontent.com", "test-not-a-secret")
    monkeypatch.setitem(sys.modules, "craft_conductor._buildkeys",
                        SimpleNamespace(GOOGLE_CLIENT_ID=ours[0], GOOGLE_CLIENT_SECRET=ours[1]))
    assert cloud.builtin_google_client() == ours
    c, fake = make_cloud(tmp_path)
    assert c.info()["google_app"] == "craft-conductor"
    c.start_signin("drive")
    wait_for(lambda: c.info()["signin"]["link"])
    env = fake.envs[-1]
    assert env["RCLONE_DRIVE_CLIENT_ID"] == ours[0] and env["RCLONE_DRIVE_CLIENT_SECRET"] == ours[1]
    assert ours[1] not in json.dumps(c.info())
    # Google limiting this one is said as this one's
    with pytest.raises(CloudError, match="Craft Conductor's Google app.*your own Google client ID"):
        c.finish_signin("http://127.0.0.1:53682/?state=abcDEF123&error=rate_limit_exceeded")
    c.finish_signin("http://127.0.0.1:53682/?state=abcDEF123&code=test-code")
    wait_for(lambda: c.signin.state == "done" and c.connected())
    conf = (c.dir / cloud.CONF).read_text()
    assert f"client_id = {ours[0]}" in conf and f"client_secret = {ours[1]}" in conf
    # your own client wins
    mine = ("123456789012-abcdefgh1234.apps.googleusercontent.com", "test-client-secret")
    c.start_signin("drive", *mine)
    wait_for(lambda: c.info()["signin"]["link"])
    assert fake.envs[-1]["RCLONE_DRIVE_CLIENT_ID"] == mine[0] and c.signin.limited == ""
    c.signin.cancel(why="time")
    assert "rate_limit_exceeded" not in c.info()["signin"]["error"]  # (yours: no one else's limit)
    # other services: rclone's own environment
    fake.link = "https://www.dropbox.com/oauth2/authorize?state=abcDEF123"
    c.start_signin("dropbox")
    wait_for(lambda: c.info()["signin"]["link"])
    assert not any(k.startswith("RCLONE") for k in fake.envs[-1])
    c.signin.cancel()
    # a baked-in client that isn't one is never used
    monkeypatch.setitem(sys.modules, "craft_conductor._buildkeys",
                        SimpleNamespace(GOOGLE_CLIENT_ID="nope", GOOGLE_CLIENT_SECRET=ours[1]))
    assert cloud.builtin_google_client() is None and c.info()["google_app"] == "rclone"


END_PAGE_ACTIONS = {"{{ if .OK }}", "{{ else }}", "{{ end }}", '{{ if eq .Name "Auth Error" }}', "{{ .Description }}"}


def test_a_sign_in_ends_on_craft_conductors_own_page(tmp_path):
    """The browser came back to rclone's own page: "Success! All done. Please go back to rclone." (#530). It comes back
    to Craft Conductor's, in the control panel's language, which closes itself once the service has answered (the
    control panel's tab says when it's connected), with a button back to the control panel on this computer."""
    for service in ("drive", "dropbox"):
        c, fake = make_cloud(tmp_path / service)
        c.start_signin(service, lang="de", back="http://localhost:8765")   # (rclone started as it returns)
        page = c.dir / cloud.END_PAGE
        assert f"--template={page}" in next(call for call in fake.calls if call[0] == "authorize")
        text = page.read_text(encoding="utf-8")
        assert "rclone" not in text.lower() and 'lang="de"' in text and 'dir="ltr"' in text
        for words in cloud.END_PAGE_WORDS:
            assert __import__("html").escape(cloud.page_words("de")[words]) in text
        assert '<a id="back" href="http://localhost:8765/">Zurück zu Craft Conductor</a>' in text
        c.signin.cancel()
    # rclone fills it in (Go's html/template): gone through, it closes itself; not, the service's reason (escaped by
    # rclone), and Craft Conductor's own words for anything else (rclone's "Auth state doesn't match: Expecting …").
    ok, failed = text.split("{{ else }}", 1)
    assert "{{ if .OK }}window.close();{{ end }}" in text and "window.close();" not in text.replace(
        "{{ if .OK }}window.close();{{ end }}", "").replace('addEventListener("click", () => window.close())', "")
    assert "{{ .Description }}" in failed and "{{ .Description }}" not in ok
    assert set(re.findall(r"\{\{.*?\}\}", text)) == END_PAGE_ACTIONS


def test_the_end_page_is_in_every_language_and_its_words_cant_change_it(monkeypatch):
    from craft_conductor import web
    english = cloud.end_page("en")
    assert 'lang="en"' in english and all(__import__("html").escape(w) in english for w in cloud.END_PAGE_WORDS[:-1])
    assert 'id="back"' not in english   # (no address of this computer's given: no button)
    for code in web.LANGUAGES:
        page = cloud.end_page(code)
        words = cloud.page_words(code)
        assert all(words.get(w) for w in cloud.END_PAGE_WORDS), code
        assert not any(__import__("html").escape(w) in page for w in cloud.END_PAGE_WORDS), code   # (no English left)
        assert f'lang="{code}"' in page and ('dir="rtl"' in page) == (code == "ar")
        assert set(re.findall(r"\{\{.*?\}\}", page)) == END_PAGE_ACTIONS, code
    for lang in ("xx", "../../etc", "EN", "", "es/../de"):   # (an unknown language: English)
        assert cloud.end_page(lang) == english
    # A translation that looked like an action or markup stays text.
    monkeypatch.setattr(cloud, "page_words", lambda lang: {"You can close this tab": '{{ template "x" }} <script>alert(1)</script>'})
    page = cloud.end_page("es")
    assert "{{ template" not in page and "<script>alert" not in page and "&#123;&#123; template" in page


def test_the_end_pages_button_goes_back_only_to_this_computer():
    assert cloud.back_address("http://localhost:29990") == "http://localhost:29990/"
    assert cloud.back_address("http://127.0.0.1:8765/") == "http://127.0.0.1:8765/"
    assert cloud.back_address("https://[::1]:8443") == "https://[::1]:8443/"
    for other in ("https://pc.tailnet.ts.net", "http://192.168.1.20:29990", "http://localhost.example.test:80",
                  "javascript:alert(1)", "http://user@localhost:1", "http://localhost:1/admin", "http://localhost:1/?x",
                  "http://localhost:99999", "", "localhost:29990"):
        assert cloud.back_address(other) == "", other
    assert 'id="back"' not in cloud.end_page("en", "https://pc.tailnet.ts.net")   # (a phone's page doesn't load anyway)


def test_google_limiting_sign_ins_is_said_plainly(tmp_path):
    """Google's "rate_limit_exceeded" (#473): said in plain words, from a pasted address or when the sign-in
    runs out of time (Google shows it on its own page and never comes back)."""
    c, fake = make_cloud(tmp_path)
    c.start_signin("drive")
    wait_for(lambda: c.info()["signin"]["link"])
    with pytest.raises(CloudError, match="Google is limiting sign-ins.*your own Google client ID"):
        c.finish_signin("http://127.0.0.1:53682/?state=abcDEF123&error=rate_limit_exceeded")
    c.signin.cancel(why="time")
    error = c.info()["signin"]["error"]
    assert error.startswith(f"The sign-in took longer than {cloud.SIGN_IN_MINUTES} minutes: start it again. ") and "rate_limit_exceeded" in error
    assert "your own Google client ID" in error
    fake.link = "https://www.dropbox.com/oauth2/authorize?state=abcDEF123"
    c.start_signin("dropbox")
    wait_for(lambda: c.info()["signin"]["link"])
    c.signin.cancel(why="time")
    assert c.info()["signin"]["error"] == f"The sign-in took longer than {cloud.SIGN_IN_MINUTES} minutes: start it again."


def test_a_link_to_anywhere_else_isnt_given(tmp_path):
    c, fake = make_cloud(tmp_path)
    fake.link = "https://accounts.google.com.evil.example/o/oauth2/auth"
    c.start_signin("drive")
    wait_for(lambda: c.info()["signin"]["error"])
    assert c.info()["signin"]["link"] == ""


def test_onedrive_is_told_which_drive(tmp_path):
    class Graph:
        def get_json(self, url, headers=None, cache=True):
            assert url == "https://graph.microsoft.com/v1.0/me/drive" and headers == {"Authorization": "Bearer test-access"}
            assert cache is False
            return {"id": "b!abc123", "driveType": "personal"}
    c, fake = make_cloud(tmp_path, http=Graph())
    fake.link = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?state=abcDEF123"
    c.start_signin("onedrive")
    wait_for(lambda: c.info()["signin"]["link"])
    c.finish_signin("http://127.0.0.1:53682/?code=test-code&state=abcDEF123")
    wait_for(lambda: c.signin.state == "done")
    wait_for(c.connected)
    conf = (c.dir / cloud.CONF).read_text()
    assert "drive_id = b!abc123" in conf and "drive_type = personal" in conf


# rclone 1.76's output, word for word, when the browser came back without a code (Cancel on Google's page)
RCLONE_REFUSED = ['NOTICE: Fatal error: config failed to refresh token: Error: Auth Error', 'Code: ""',
                  "Description: No code returned by remote server: access_denied", "Help:"]


def test_a_refused_sign_in_says_so(tmp_path):
    """Cancel on Google's page, on this computer: rclone's error ends with an empty "Help:", which was all the sign-in
    box said (#531). It says what happened, in the same words as a refusal pasted back from a phone."""
    for error, said in (("access_denied", "Google Drive wasn't allowed access on its page: Connect again, and allow it there"),
                        ("server_error", "the sign-in was refused (server_error)")):
        c, fake = make_cloud(tmp_path / error)
        fake.refusal = [line.replace("access_denied", error) for line in RCLONE_REFUSED]
        c.start_signin("drive")
        wait_for(lambda: c.info()["signin"]["link"])
        fake.waiting.answered.set()   # (the browser on this computer came back to rclone)
        wait_for(lambda: c.signin.state == "failed")
        assert c.info()["signin"]["error"] == said and not c.connected()
        c.start_signin("drive")
        wait_for(lambda: c.info()["signin"]["link"])
        with pytest.raises(CloudError) as refused:
            c.finish_signin(f"http://127.0.0.1:53682/?state=abcDEF123&error={error}")
        assert str(refused.value) == said
        c.signin.cancel()


def test_a_sign_in_that_doesnt_finish_isnt_kept(tmp_path):
    c, fake = make_cloud(tmp_path)
    fake.token = {"error": "access_denied"}
    fake.link = "https://www.dropbox.com/oauth2/authorize?state=abcDEF123"
    c.start_signin("dropbox")
    wait_for(lambda: c.info()["signin"]["link"])
    c.finish_signin("http://127.0.0.1:53682/?code=test-code&state=abcDEF123")
    wait_for(lambda: c.signin.state == "failed")
    assert not c.connected() and c.info()["signin"]["error"]


def test_disconnect_forgets_the_cloud_here(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    c.disconnect()
    assert not c.connected() and not (c.dir / cloud.CONF).exists()


# ------------------------------------------------------------------ copies
def test_each_backup_is_copied_in_its_servers_folder_keeping_the_newest(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "servers" / "Survival"
    root.mkdir(parents=True)
    names = [f"20261130-10000{i}-test.tar.gz" for i in range(4)]
    for name in names:
        c.upload(root, a_backup(root / "backups", name), keep=2)
    base = "my-bucket/Craft Conductor backups/Survival/"
    assert sorted(p for p in fake.files if p.startswith(base) and p.endswith(".tar.gz")) == [base + n for n in names[2:]]
    assert fake.files[base + cloud.OWNER].decode() == backup.copy_owner(root)
    assert c.statuses(root)[names[-1]]["state"] == "done"
    assert [b["name"] for b in c.backups(root, fresh=True)] == names[:1:-1]   # (newest first)


def test_another_server_of_the_same_name_gets_its_own_folder(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    fake.files["my-bucket/Craft Conductor backups/Survival/" + cloud.OWNER] = b"another computer's server"
    root = tmp_path / "elsewhere" / "Survival"
    root.mkdir(parents=True)
    c.upload(root, a_backup(root / "backups"), keep=5)
    assert "my-bucket/Craft Conductor backups/Survival-2/20261130-100000-test.tar.gz" in fake.files


def test_the_servers_folder_is_made_once_when_its_asked_for_twice_at_once(tmp_path):
    """#819: the Backups page asks for its list while the first copy is on its way. Both found no folder and both made it, and
    Google Drive keeps two files of one name: the folder had two marks, which read as another server's from then on."""
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "servers" / "Survival"
    root.mkdir(parents=True)
    archive, plain, asked = a_backup(root / "backups"), fake.run, threading.Event()
    page = threading.Thread(target=c.backups, args=(root, True))

    def slow(argv, **kw):
        if "cat" in argv and not page.ident:  # (the copy looks for the folder: the page asks now, before there's an answer)
            answer = plain(argv, **kw)
            page.start()
            asked.wait(2)
            return answer
        out = plain(argv, **kw)
        if "cat" in argv:
            asked.set()
        return out
    c._run = slow
    c.upload(root, archive, 5)
    page.join(30)
    assert len([call for call in fake.calls if call[0] == "rcat"]) == 1
    assert [b["name"] for b in c.backups(root, fresh=True)] == [archive.name]


def test_a_new_server_doesnt_get_the_folder_of_the_one_deleted_before_it(tmp_path, monkeypatch):
    """#839: a server is deleted while its page still asks for its copies in the cloud. The answer came afterwards and was kept
    for the place it was in: the next server there copied its backups to a folder with the deleted one's mark, and they were
    gone from its list as soon as whose folder is whose was looked up again."""
    owners: dict = {}
    monkeypatch.setattr(backup, "moved_owners", lambda: owners)
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "servers" / "Survival"
    root.mkdir(parents=True)
    plain = fake.run

    def deleted_meanwhile(argv, **kw):  # (Hub.remove, after its page's list was asked for)
        if "rcat" in argv and not owners:
            was = backup.copy_owner(root)
            owners.update({f"deleted {was}": was, backup.path_mark(root): "the new one's mark"})
            c.servers_moved([])
        return plain(argv, **kw)
    c._run = deleted_meanwhile
    assert c.backups(root, fresh=True) == [] and owners
    archive = a_backup(root / "backups")
    c.upload(root, archive, 5)
    folder = next(x for x in fake.files if x.endswith("/" + archive.name)).rsplit("/", 1)[0]
    assert fake.files[f"{folder}/{cloud.OWNER}"] == b"the new one's mark"
    c.servers_moved([])  # (or Craft Conductor is opened again)
    assert [b["name"] for b in c.backups(root, fresh=True)] == [archive.name]


def test_copies_in_a_folder_with_two_marks_are_found_again(tmp_path):
    """#819: the ones 0.31.4 left behind that way, in a folder it no longer took for the server's own: they're on the list, can be
    downloaded, and count in how many to keep. New ones go where the last ones went."""
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "servers" / "Survival"
    root.mkdir(parents=True)
    base, me = "my-bucket/Craft Conductor backups/Survival", backup.copy_owner(root).encode()
    old, new = [f"20261129-10000{i}-old.tar.gz" for i in range(2)], [f"20261130-10000{i}-new.tar.gz" for i in range(3)]
    fake.files.update({f"{base}/{cloud.OWNER}": me + me, f"{base}-2/{cloud.OWNER}": b"another server's" * 2, f"{base}-3/{cloud.OWNER}": me,
                       f"{base}/{old[0]}": b"the oldest", f"{base}/{old[0]}.json": b"{}", f"{base}/{old[1]}": b"the older one",
                       f"{base}-2/20261130-090000-theirs.tar.gz": b"not ours", f"{base}-3/{new[0]}": b"the last one"})
    names = lambda: [b["name"] for b in c.backups(root, fresh=True)]  # noqa: E731
    assert names() == [new[0], old[1], old[0]]
    assert c.fetch(root, old[1], tmp_path / "back").read_bytes() == b"the older one"
    c.upload(root, a_backup(root / "backups", new[1]), keep=3)
    assert f"{base}-3/{new[1]}" in fake.files and names() == [new[1], new[0], old[1]]
    assert f"{base}/{old[0]}.json" not in fake.files  # (its details went with it)
    c.upload(root, a_backup(root / "backups", new[2]), keep=3)
    assert names() == [new[2], new[1], new[0]] and f"{base}-2/20261130-090000-theirs.tar.gz" in fake.files
    # Only one folder, with two marks: it's the server's, and no other is made.
    for path in [x for x in fake.files if x.startswith((base + "-2/", base + "-3/"))]:
        del fake.files[path]
    c.servers_moved([])
    c.upload(root, a_backup(root / "backups", "20261201-100000-next.tar.gz"), keep=3)
    assert f"{base}/20261201-100000-next.tar.gz" in fake.files and not any(x.startswith(base + "-") for x in fake.files)


def test_a_copy_that_fails_says_why_and_an_expired_sign_in_tells_the_owner(tmp_path):
    notes = []
    c, fake = make_cloud(tmp_path, notes=notes)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    fake.fail["copyto"] = "quota exceeded"
    c.upload(root, a_backup(root / "backups"), keep=5)
    assert c.statuses(root)["20261130-100000-test.tar.gz"] == {"state": "failed", "error": "quota exceeded"}
    assert not c.problem and not notes
    fake.fail["copyto"] = "oauth2: cannot fetch token: invalid_grant"
    c.upload(root, a_backup(root / "backups"), keep=5)
    assert "Sign in again" in c.problem and notes == [c.problem]
    # (and the backup's Not copied says so in words, not rclone's "couldn't fetch token: invalid_grant", #513)
    assert c.statuses(root)["20261130-100000-test.tar.gz"]["error"] == "the sign-in stopped working: sign in again, then Try again"
    c.upload(root, a_backup(root / "backups"), keep=5)
    assert len(notes) == 1   # (said once)


@pytest.mark.parametrize("how", ["blocked", "unreadable", "no note of it", "the details", "a mistake"])
def test_a_copy_that_cant_even_begin_says_so_and_can_be_tried_again(tmp_path, monkeypatch, how):
    """#758: an antivirus that blocks rclone (or holds its file) left "Uploading 0%" or "Waiting" for good."""
    from craft_conductor import snapshots
    notes = []
    c, fake = make_cloud(tmp_path, notes=notes)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    c.upload(root, a_backup(root / "backups"), keep=5)   # (one has worked: the server's folder there is known)
    name = "20261130-100001-test.tar.gz"
    archive = a_backup(root / "backups", name)
    archive.with_name(name + ".json").write_text("{}")

    def no(*a, **k):
        raise RuntimeError("a mistake of ours") if how == "a mistake" else PermissionError(13, "Access is denied", str(tmp_path / "somebody" / "it.exe"))
    with monkeypatch.context() as broken:
        if how == "blocked":
            broken.setattr(c, "_popen", no)
        elif how == "unreadable":
            broken.setattr(cloud, "_sha256", no)
        elif how == "no note of it":
            broken.setattr(cloud, "installed", lambda folder: {"path": str(cloud.program_path(folder)), "version": cloud.VERSION})
            (c.tools() / cloud.STATE).rename(c.tools() / "away")
        else:
            broken.setattr(snapshots, "secure_notes_once", no)
        c.queue(root, archive, 5)
        wait_for(lambda: c.statuses(root)[name]["state"] == "failed")
        error = c.statuses(root)[name]["error"]
        assert error.startswith({"the details": "a file couldn't be read: ", "a mistake": "a mistake of ours"}.get(how, "rclone couldn't run: "))
        assert "somebody" not in error and tmp_path.name not in error   # (whoever sees the backups needn't know where it is)
        assert not c.problem and not notes   # (nothing is wrong with the sign-in)
    if how == "no note of it":
        (c.tools() / "away").rename(c.tools() / cloud.STATE)
    c.queue(root, archive, 5)
    wait_for(lambda: c.statuses(root)[name]["state"] == "done")


def test_a_download_with_an_rclone_that_cant_run_says_why(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    c.upload(root, a_backup(tmp_path / "old"), keep=5)

    def no(*a, **k):
        raise PermissionError(13, "Access is denied")
    c._popen = no
    with pytest.raises(CloudError, match="rclone couldn't run: .*Access is denied"):
        c.fetch(root, "20261130-100000-test.tar.gz", root / "backups")
    assert not list((root / "backups").iterdir())


def test_new_backups_are_queued_only_for_servers_that_copy_to_the_cloud(tmp_path, monkeypatch):
    queued = []
    monkeypatch.setattr(backup, "to_cloud", lambda root, archive, keep: queued.append((root, archive.name, keep)))
    archive = a_backup(tmp_path / "b")
    off = SimpleNamespace(copy_to=None, copy_keep=10, cloud=False, cloud_keep=3)
    backup.send_copies(archive, off, tmp_path)
    assert queued == []
    backup.send_copies(archive, SimpleNamespace(**{**vars(off), "cloud": True}), tmp_path)
    assert queued == [(tmp_path, archive.name, 3)]

    def broken(*a):
        raise RuntimeError("boom")
    monkeypatch.setattr(backup, "to_cloud", broken)
    backup.send_copies(archive, SimpleNamespace(**{**vars(off), "cloud": True}), tmp_path)   # (never the backup's error)


def test_the_queue_copies_in_the_background(tmp_path):
    c, fake = make_cloud(tmp_path)
    root = tmp_path / "s"
    root.mkdir()
    c.queue(root, a_backup(root / "backups"), 5)
    assert c.statuses(root) == {}   # (no cloud connected: nothing queued)
    connect_s3(c)
    c.queue(root, a_backup(root / "backups"), 5)
    wait_for(lambda: c.statuses(root).get("20261130-100000-test.tar.gz", {}).get("state") == "done")


def test_a_copy_deleted_to_keep_the_number_of_copies_isnt_said_to_be_there(tmp_path):
    """#404: the 1st backup's copy was deleted to keep 2, but its Cloud column still said In <cloud>."""
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    names = [f"20261130-10000{i}-test.tar.gz" for i in range(3)]
    for name in names:
        c.upload(root, a_backup(root / "backups", name), keep=2)
    st = c.statuses(root)
    assert st[names[0]] == {"state": "pruned"} and st[names[1]]["state"] == st[names[2]]["state"] == "done"


def test_a_backups_details_go_to_the_cloud_and_come_back(tmp_path):
    """#405: a backup brought back from the cloud restored as an older one (only the files): its details
    (the .json beside it) didn't go with it."""
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    names = [f"20261130-10000{i}-test.tar.gz" for i in range(3)]
    for name in names:
        archive = a_backup(root / "backups", name)
        archive.with_name(name + ".json").write_text(json.dumps({"toml": "[server]\n", "minecraft": "1.21.1"}))
        c.upload(root, archive, keep=2)
    base = "my-bucket/Craft Conductor backups/s/"
    assert sorted(p[len(base):] for p in fake.files if p.endswith(".json")) == [n + ".json" for n in names[1:]]
    for name in names[1:]:  # (the computer's copy is lost)
        (root / "backups" / name).unlink()
        (root / "backups" / (name + ".json")).unlink()
    path = c.fetch(root, names[2], root / "backups")
    assert json.loads(path.with_name(path.name + ".json").read_text())["minecraft"] == "1.21.1"
    assert not list((root / "backups").glob("*.part"))


def test_a_copy_without_details_still_comes_back(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    c.upload(root, a_backup(tmp_path / "old", data=b"the world"), keep=5)
    path = c.fetch(root, "20261130-100000-test.tar.gz", root / "backups")
    assert path.read_bytes() == b"the world" and not path.with_name(path.name + ".json").exists()


# ------------------------------------------------------------------ back from the cloud
def test_a_backup_is_downloaded_back_whole_or_not_at_all(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    c.upload(root, a_backup(tmp_path / "old", data=b"the world"), keep=5)
    dest = root / "backups"
    for bad in ("../../evil.tar.gz", "notes.txt", "20261130-100000-test.tar.gz/../x"):
        with pytest.raises(CloudError, match="isn't a backup"):
            c.fetch(root, bad, dest)
    with pytest.raises(CloudError, match="isn't in the cloud"):
        c.fetch(root, "20261130-100001-other.tar.gz", dest)
    path = c.fetch(root, "20261130-100000-test.tar.gz", dest)
    assert path == dest / "20261130-100000-test.tar.gz" and path.read_bytes() == b"the world"
    assert not list(dest.glob("*.part"))


def test_a_download_cut_short_is_not_kept(tmp_path):
    c, fake = make_cloud(tmp_path)
    connect_s3(c)
    root = tmp_path / "s"
    root.mkdir()
    c.upload(root, a_backup(tmp_path / "old", data=b"the world"), keep=5)
    real = fake.popen

    def short(argv, **kw):
        proc = real(argv, **kw)
        proc.on_wait = lambda: Path(argv[6]).write_bytes(b"the")   # (copyto <from> <to>: cut short)
        return proc
    fake.popen = short
    c._popen = short
    with pytest.raises(CloudError, match="cut short"):
        c.fetch(root, "20261130-100000-test.tar.gz", root / "backups")
    assert not list((root / "backups").iterdir())


# ------------------------------------------------------------------ the pages' routes
def test_the_cloud_is_the_owners_to_connect_and_each_servers_copy_too():
    from craft_conductor import access
    for path in ("/api/hub/cloud", "/api/hub/cloud/s3", "/api/hub/cloud/signin", "/api/hub/cloud/disconnect"):
        assert ("POST", path) not in access.HUB_ROUTES and ("GET", path) not in access.HUB_ROUTES
    assert access.SETTING_NEEDS["backup_cloud"] == (access.OWNER,)
    assert access.SERVER_ROUTES[("POST", "/api/backups/cloud/fetch")] == "backups.restore"


def test_the_routes(hub_env, monkeypatch, tmp_path):
    from test_hub import login
    hub, c = hub_env
    login(c)
    fake = FakeRclone()
    tools = tools_with_rclone(tmp_path / "tools")
    hub._cloud = cloud.Cloud(hub.state_dir, lambda: tools, hub.http, run=fake.run, popen=fake.popen, get=fake.get)
    info = c.get("/api/hub/cloud")[1]
    assert not info["connected"] and info["installed"] and info["servers"] == 0
    status, body, _ = c.post("/api/hub/cloud/s3", {"provider": "Other", "endpoint": "https://s3.example.test", "bucket": "my-bucket",
                                                "key_id": "TESTKEYID", "secret": "test-secret-value"})
    assert status == 200 and body["connected"] and "test-secret-value" not in json.dumps(body)
    assert c.post("/api/servers/alpha/settings", {"backup_cloud": True, "backup_cloud_keep": 3})[0] == 200
    assert c.get("/api/hub/cloud")[1]["servers"] == 1
    d = hub.get("alpha")
    assert d.m.config.backups.cloud and d.m.config.backups.cloud_keep == 3
    assert c.post("/api/servers/alpha/backups/create", {"label": "test"})[0] == 200
    wait_for(lambda: any(v.get("state") == "done" for v in c.get("/api/servers/alpha/backups/cloud")[1]["copies"].values()))
    listed = c.get("/api/servers/alpha/backups/cloud?list=fresh")[1]
    assert listed["on"] and listed["keep"] == 3 and len(listed["backups"]) == 1
    name = listed["backups"][0]["name"]
    (d.m.config.backups.dir / name).unlink()
    wait_for(lambda: d.job is None)
    assert c.post("/api/servers/alpha/backups/cloud/fetch", {"name": name})[0] == 200
    wait_for(lambda: (d.m.config.backups.dir / name).is_file())
    assert c.post("/api/hub/cloud/disconnect", {})[1]["connected"] is False
    # Signing in from this page on a phone: the link, then the address pasted back.
    status, body, _ = c.post("/api/hub/cloud/signin", {"service": "drive", "client_id": "nope", "client_secret": "test-client-secret"})
    assert status == 400 and "Google client ID" in body["error"]   # (your own client: checked, #473)
    # The page the browser ends on: in the panel's language (only one it has), with a button back to it (#530)
    assert c.post("/api/hub/cloud/signin", {"service": "drive", "lang": "es", "back": "http://127.0.0.1:8765"})[0] == 200
    page = (hub._cloud.dir / cloud.END_PAGE).read_text(encoding="utf-8")
    assert 'lang="es"' in page and "Puedes cerrar esta pestaña" in page and 'href="http://127.0.0.1:8765/"' in page
    assert c.post("/api/hub/cloud/signin", {"service": "drive", "lang": "../i18n/es"})[0] == 200
    assert 'lang="en"' in (hub._cloud.dir / cloud.END_PAGE).read_text(encoding="utf-8")
    assert c.post("/api/hub/cloud/signin", {"service": "drive"})[0] == 200
    wait_for(lambda: (c.get("/api/hub/cloud")[1]["signin"] or {}).get("link"))
    status, body, _ = c.post("/api/hub/cloud/signin/finish", {"url": "http://127.0.0.1:53682/?state=nope&code=x"})
    assert status == 400 and "another sign-in" in body["error"]
    assert c.post("/api/hub/cloud/signin/finish", {"url": "http://127.0.0.1:53682/?state=abcDEF123&code=x"})[0] == 200
    wait_for(lambda: c.get("/api/hub/cloud")[1]["connected"])
