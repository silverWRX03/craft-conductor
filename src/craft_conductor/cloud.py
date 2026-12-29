"""Backups in the cloud: Google Drive, Dropbox, OneDrive and S3-style storage, through rclone (roadmap 40).

rclone is a free program (MIT license) that talks to all of them. Craft Conductor downloads it only
when the owner connects a cloud: one pinned version (VERSION), the zip for this computer from
rclone's GitHub release, checked against the SHA-256 in ZIPS (written here from rclone's own
SHA256SUMS and GitHub's checksum, which agreed). The program in it is checked again each time
before it runs.

The cloud is connected once, for the whole of Craft Conductor; each server chooses on its Backups
page whether its backups are copied there (``[backups] cloud``), in a folder of its own. Google
Drive, Dropbox and OneDrive are signed in to with rclone's own sign-in (``rclone authorize``), from any
device (see SignIn); Google Drive is asked only for the files rclone makes (drive.file), never
the rest of the Drive. S3-style storage takes its keys in a form.

rclone's settings (rclone.conf) hold the sign-in tokens and keys: Craft Conductor writes the file
itself, in a folder of this account's only (private.own_folder), so no secret is ever on a command
line. rclone runs with an argument list (no shell), without Craft Conductor's secrets or rclone's own
settings from the environment (RCLONE_...: they could point it somewhere else).

Copies go one at a time, in the background, after the backup is made and checked: a backup is never
held up by the cloud, and one that can't be copied is said on the page (and in the bell when the
sign-in has expired), not an error of the backup's. What waits and what failed is noted on disk (COPIES),
so it's known, and goes on, after Craft Conductor was closed or the power went (#754).
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import os
import re
import signal
import subprocess
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import osinfo, private

log = logging.getLogger(__name__)

VERSION = "v1.76.0"
DOWNLOADS = "https://github.com/rclone/rclone/releases/download/"
# name: (SHA-256, size in bytes), from rclone's SHA256SUMS for VERSION (GitHub's checksums agree)
ZIPS = {
    "rclone-v1.76.0-windows-amd64.zip": ("8b4fd2737ade4e70c057ef4a49deb7cffe94b0fb9d7587c189d149823f21a1dc", 32193987),
    "rclone-v1.76.0-windows-arm64.zip": ("c406c8a69a5a408e50624aa990fbb0a6266b3a4e83782a94de3cb96f50f86f10", 29049527),
    "rclone-v1.76.0-windows-386.zip": ("b9c8d062ff61e2addfc31c1981219d90f99e0012cba45b649f728082ad810d5c", 30225774),
    "rclone-v1.76.0-linux-amd64.zip": ("b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7", 32194302),
    "rclone-v1.76.0-linux-arm64.zip": ("ee169016675e23a69d77240565133ff7dbc9b33d16fa8f7053d4af39f1eaeb78", 29231141),
    "rclone-v1.76.0-linux-arm-v7.zip": ("090e1e2ce0f2a27c6c5ad5b2a2f7bbf7570933f3523e8bf83cb25ee50115f885", 30389321),
    "rclone-v1.76.0-linux-386.zip": ("ac5a696aff30c2806475d7c9ae6bbb4eeda47067e5add32448bf33db54552a09", 30575312),
    "rclone-v1.76.0-osx-amd64.zip": ("4f5835733d52b818340f97b1fc0348a70461534d123363a183ca2b660219595a", 35749026),
    "rclone-v1.76.0-osx-arm64.zip": ("e72dc90b70f4947a7b72b61bde4a4fbba5777b2874fb448951ffdde67ebd0ab7", 33189281),
}
MAX_PROGRAM = 160 << 20    # the program in the zip is bigger than the zip: never more than this
STATE = "rclone.json"      # in the tools folder: what was downloaded (version, the program's SHA-256)

SERVICES = {"drive": "Google Drive", "dropbox": "Dropbox", "onedrive": "OneDrive", "s3": "S3-style storage"}
SIGN_IN = ("drive", "dropbox", "onedrive")     # the ones signed in to in a browser
# S3-style storage: rclone's provider name, and what the page calls it
PROVIDERS = {"AWS": "Amazon S3", "Cloudflare": "Cloudflare R2", "Other": "Backblaze B2 or another",
             "Wasabi": "Wasabi", "Minio": "MinIO"}
REMOTE = "cc"                          # the one remote in rclone.conf
FOLDER = "Craft Conductor backups"     # in the cloud: a folder per server in it
OWNER = ".craft-conductor-server"      # in each server's folder there: whose it is (backup.copy_owner)
CONF = "rclone.conf"
CONNECTION = "cloud.json"              # which cloud, and what the page shows of it (no secrets)
COPIES = "copies.json"                 # the copies that wait, and the ones that failed (no secrets)
RCLONE_PID = "rclone.pid"              # the rclone that's copying a backup there, while it does
END_PAGE = "sign-in-page.html"         # the page a sign-in ends on, for rclone (see end_page)
SIGN_IN_MINUTES = 10
# Your own Google client (a "Desktop app" OAuth client): Google signs in through it instead of rclone's shared
# one, which Google limits for everyone at once ("Error 403: rate_limit_exceeded", #473).
GOOGLE_CLIENT_ID = re.compile(r"[0-9]{5,30}-[a-z0-9]{8,64}\.apps\.googleusercontent\.com")
GOOGLE_CLIENT_SECRET = re.compile(r"[A-Za-z0-9_-]{10,100}")
RATE_LIMITED = ("Google is limiting sign-ins through rclone's shared Google app right now (rate_limit_exceeded). "
                "Try again later, or use your own Google client ID (Advanced, under Connect).")
RATE_LIMITED_OURS = ("Google is limiting sign-ins through Craft Conductor's Google app right now (rate_limit_exceeded). "
                     "Try again later, or use your own Google client ID (Advanced, under Connect).")


def builtin_google_client() -> tuple[str, str] | None:
    """Craft Conductor's own Google client (a "Desktop app" OAuth client, drive.file only), put into release builds
    from the repository's secrets by packaging/write_build_keys.py: Google Drive signs in through it, not rclone's
    shared one (#473). None in a copy without one (run from the source, say): rclone's own, as before. Like
    rclone's, a desktop app's client secret isn't secret (Google says so for installed apps): it's in every copy."""
    try:
        from . import _buildkeys  # type: ignore[attr-defined]
    except ImportError:
        return None
    client = (str(getattr(_buildkeys, "GOOGLE_CLIENT_ID", "")), str(getattr(_buildkeys, "GOOGLE_CLIENT_SECRET", "")))
    return client if GOOGLE_CLIENT_ID.fullmatch(client[0]) and GOOGLE_CLIENT_SECRET.fullmatch(client[1]) else None
BACKUP_NAME = re.compile(r"\d{8}-\d{6}(?:\.\d+)?-[A-Za-z0-9._-]+\.tar\.gz")
NOTE_NAME = re.compile(BACKUP_NAME.pattern + r"\.json")  # (its details, beside it: snapshots.note_path)
EXPIRED = re.compile(r"invalid_grant|token (?:has )?expired|unauthorized|401|re-?authori[sz]e|"
                     r"InvalidAccessKeyId|SignatureDoesNotMatch|AccessDenied|403", re.I)
_SAFE = re.compile(r"[^A-Za-z0-9._ -]+")


class CloudError(Exception):
    """Something the page says as it is."""


# ------------------------------------------------------------------ the program
def asset_name(system: str | None = None, machine: str | None = None) -> str | None:
    """rclone's zip for this computer, or None when there's none."""
    system = (system or osinfo.system()).lower()
    machine = (machine or osinfo.machine()).lower()
    os_name = {"windows": "windows", "linux": "linux", "darwin": "osx"}.get(system)
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64",
            "armv7l": "arm-v7", "x86": "386", "i386": "386", "i686": "386"}.get(machine)
    name = f"rclone-{VERSION}-{os_name}-{arch}.zip"
    return name if name in ZIPS else None


def program_path(folder: Path) -> Path:
    return Path(folder) / ("rclone.exe" if os.name == "nt" else "rclone")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def download(http, folder: Path, progress=None, name: str | None = None) -> Path:
    """Download rclone into ``folder``: the zip checked against ZIPS while it downloads, then only
    the program taken out of it. Nothing is kept that fails a check."""
    name = name or asset_name()
    if name is None:
        raise CloudError("rclone has no download for this kind of computer")
    sha, size = ZIPS[name]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    zipped = folder / (name + ".download")
    dest = program_path(folder)
    part = folder / (dest.name + ".download")
    try:
        http.download(DOWNLOADS + VERSION + "/" + name, zipped, sha256=sha, max_bytes=size, progress=progress)
        inner = name.removesuffix(".zip") + "/" + dest.name
        with zipfile.ZipFile(zipped) as z:
            try:
                info = z.getinfo(inner)
            except KeyError:
                raise CloudError("rclone's download didn't hold the program, so it wasn't kept") from None
            if info.file_size > MAX_PROGRAM:
                raise CloudError("rclone's program has an unexpected size, so it wasn't kept")
            with z.open(info) as src, part.open("wb") as out:
                while chunk := src.read(1 << 20):
                    out.write(chunk)
        if os.name != "nt":
            part.chmod(0o755)
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        zipped.unlink(missing_ok=True)
    (folder / STATE).write_text(json.dumps({"version": VERSION, "sha256": _sha256(dest)}) + "\n")
    log.info("downloaded rclone %s (checked)", VERSION)
    return dest


def installed(folder: Path) -> dict:
    """{"path", "version"} of the rclone Craft Conductor downloaded; {} when there's none, or it's
    an older version than VERSION (downloaded again)."""
    path = program_path(folder)
    try:
        state = json.loads((Path(folder) / STATE).read_text())
    except (OSError, ValueError):
        return {}
    if path.is_file() and isinstance(state, dict) and state.get("sha256") and state.get("version") == VERSION:
        return {"path": str(path), "version": VERSION}
    return {}


def verify(folder: Path) -> str:
    """The downloaded rclone, unchanged since it was checked, right before it runs: its path."""
    found = installed(folder)
    if not found:
        raise CloudError("rclone isn't downloaded yet")
    try:
        same = _sha256(Path(found["path"])) == json.loads((Path(folder) / STATE).read_text())["sha256"]
    except (OSError, ValueError, KeyError) as e:  # (an antivirus has it, say, #758)
        raise CloudError(f"rclone couldn't run: {_reason(e)}") from None
    if not same:
        raise CloudError("rclone changed since it was downloaded, so it wasn't run: connect again to download it again")
    return found["path"]


def child_env() -> dict[str, str]:
    """Craft Conductor's environment without its secrets, and without rclone's own settings."""
    from .desktop import child_env as base
    return {k: v for k, v in base().items() if not k.upper().startswith("RCLONE")}


# ------------------------------------------------------------------ rclone.conf
def conf_text(section: dict[str, str]) -> str:
    """rclone.conf with the one remote REMOTE. Values are single lines (a value can't add a setting)."""
    lines = [f"[{REMOTE}]"]
    for key, value in section.items():
        value = str(value)
        if not re.fullmatch(r"[a-z_]+", key) or "\n" in value or "\r" in value:
            raise CloudError("that setting can't be saved")
        lines.append(f"{key} = {value}")
    return "\n".join(lines) + "\n"


def safe_name(name: str) -> str:
    return _SAFE.sub("_", name).strip(" .") or "server"


# ------------------------------------------------------------------ running rclone
class Rclone:
    """rclone with Craft Conductor's rclone.conf. ``run`` and ``popen`` are for the tests."""

    def __init__(self, exe: str, conf: Path, run=subprocess.run, popen=subprocess.Popen):
        self.exe, self.conf, self._run, self._popen = exe, Path(conf), run, popen

    def argv(self, *args: str) -> list[str]:
        return [self.exe, "--config", str(self.conf), "--ask-password=false", *args]

    def run(self, *args: str, timeout: float = 120, input: bytes | None = None) -> str:
        from .desktop import NO_WINDOW
        try:
            r = self._run(self.argv(*args), capture_output=True, input=input, timeout=timeout, env=child_env(),
                          **NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise CloudError("the cloud didn't answer in time") from None
        except OSError as e:
            raise CloudError(f"rclone couldn't run: {_reason(e)}") from None
        out = r.stdout.decode("utf-8", "replace") if isinstance(r.stdout, bytes) else (r.stdout or "")
        if r.returncode:
            err = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else (r.stderr or "")
            raise CloudError(why(err))
        return out

    def popen(self, *args: str, env: dict[str, str] | None = None):
        """``env``: settings for rclone only (a client secret goes this way, never on its command line)."""
        from .desktop import NO_WINDOW
        try:
            return self._popen(self.argv(*args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               text=True, encoding="utf-8", errors="replace", env={**child_env(), **(env or {})},
                               close_fds=True, **NO_WINDOW)
        except OSError as e:
            raise CloudError(f"rclone couldn't run: {_reason(e)}") from None


def why(err: str) -> str:
    """rclone's error, in a line: its last ERROR or CRITICAL message, without the time and the log level."""
    def plain(line: str) -> tuple[str, bool]:
        try:
            data = json.loads(line)  # (--use-json-log)
            if isinstance(data, dict) and data.get("msg"):
                return str(data["msg"]), str(data.get("level", "")).lower() in ("error", "critical")
        except ValueError:
            pass
        m = re.search(r"(?:ERROR|CRITICAL)\s*:\s*(.*)", line)
        return (m.group(1), True) if m else (re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\s*", "", line), False)
    lines = [plain(ln.strip()) for ln in str(err).splitlines() if ln.strip()]
    text = next((t for t, bad in reversed(lines) if bad), lines[-1][0] if lines else "").strip()
    return (text[:300] + "…") if len(text) > 300 else (text or "rclone stopped with an error")


SIGNED_OUT = "the sign-in stopped working: sign in again, then Try again"


def expired(error: str) -> bool:
    """Whether an error says the sign-in (or the keys) don't work any more."""
    return bool(EXPIRED.search(error or ""))


# ------------------------------------------------------------------ sign-in
# Where each service's sign-in page is (the link rclone's own page sends the browser to)
SIGN_IN_HOSTS = {"drive": ("accounts.google.com",), "dropbox": ("www.dropbox.com",),
                 "onedrive": ("login.microsoftonline.com", "login.live.com")}


def _local_get(url: str) -> tuple[int, str]:
    """GET one of rclone's own pages on this computer, without following where it sends: (status, Location)."""
    import urllib.error
    import urllib.request

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None
    opener = urllib.request.build_opener(Stay, urllib.request.ProxyHandler({}))  # (never through a proxy)
    try:
        with opener.open(url, timeout=15) as r:
            return r.status, r.headers.get("Location", "")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "")


def answer_token(text: str) -> str:
    """The token in ``rclone authorize``'s answer (between "--->" and "<---"): the token's JSON itself, or,
    when it was given settings (Drive's drive.file scope), those settings encoded (unpadded base64 of
    {"token": "<the token's JSON>"}, #507). "" when there's none."""
    m = re.search(r"--->(.*?)<---", text, re.S)
    out = m.group(1).strip() if m else ""
    try:
        if out and not out.startswith("{"):
            out = "".join(out.split())
            blob = json.loads(base64.b64decode(out + "=" * (-len(out) % 4)))
            out = blob.get("token") if isinstance(blob, dict) else ""
        data = json.loads(out) if isinstance(out, str) and out else None
    except ValueError:  # (bad base64 or JSON)
        return ""
    return out if isinstance(data, dict) and data.get("access_token") else ""


# The page the browser comes back to on this computer at the end of a sign-in (rclone's, at
# http://127.0.0.1:53682/): Craft Conductor's own, in the control panel's language, instead of rclone's "Success!
# All done. Please go back to rclone." (#530). rclone shows it as soon as the service answers, before it has the
# sign-in itself, so it doesn't say "signed in": the control panel's tab says when it's connected. Gone through,
# it closes itself (the browser allows it: the control panel opened the tab).
END_PAGE_WORDS = (
    "You can close this tab",
    "Craft Conductor finishes signing in by itself: its page says when it's connected.",
    "The sign-in didn't finish",
    "Go back to Craft Conductor and try again.",
    "Back to Craft Conductor",
)
_END_PAGE = """<!DOCTYPE html>
<html lang="@LANG@" dir="@DIR@">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Craft Conductor</title>
<style>
body { font: 17px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; padding: 12vh 1.5em;
       background: #f4f5f2; color: #1d2321; }
main { max-width: 32em; margin: auto; }
h1 { font-size: 1.5em; margin: 0 0 .5em; }
code { font-size: .9em; }
a { display: inline-block; margin-top: 1em; padding: .65em 1.2em; min-height: 44px; box-sizing: border-box;
    border-radius: 8px; background: #1d5c4d; color: #fff; text-decoration: none; }
a:focus-visible { outline: 3px solid #1d2321; outline-offset: 2px; }
</style>
</head>
<body><main>
{{ if .OK }}<h1>@DONE@</h1>
<p>@DONE_MORE@</p>
{{ else }}<h1>@FAILED@</h1>
{{ if eq .Name "Auth Error" }}<p><code>{{ .Description }}</code></p>{{ end }}
<p>@FAILED_MORE@</p>
{{ end }}@BACK@</main>
<script>
"use strict";
const back = document.getElementById("back");
if (back) back.addEventListener("click", () => window.close());  // (else, as a link: to the control panel)
{{ if .OK }}window.close();{{ end }}
</script>
</body>
</html>
"""


def page_words(lang: str) -> dict[str, str]:
    """The control panel's translations for a language (webui/i18n/<lang>.json), or none (English)."""
    if not re.fullmatch(r"[a-z]{2}", lang or "") or lang == "en":
        return {}
    from importlib import resources
    try:
        words = json.loads(resources.files("craft_conductor").joinpath("webui", "i18n", f"{lang}.json")
                           .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return words if isinstance(words, dict) else {}


def back_address(origin: str) -> str:
    """The control panel's address on this computer, for the end page's button; "" for any other address (on a
    phone, the end page doesn't load anyway)."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(str(origin or "")[:200])
        port = u.port
    except ValueError:
        return ""
    if (u.scheme not in ("http", "https") or u.hostname not in ("localhost", "127.0.0.1", "::1")
            or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment):
        return ""
    host = "[::1]" if u.hostname == "::1" else u.hostname
    return f"{u.scheme}://{host}" + (f":{port}" if port else "") + "/"


def end_page(lang: str = "en", back: str = "") -> str:
    """The end page, as rclone reads it (a Go html/template: it fills in .OK, .Name and .Description, escaped)."""
    words = page_words(lang)

    def say(text: str) -> str:  # (as text, never as template: "{" can't start an action)
        said = words.get(text) if isinstance(words.get(text), str) and words.get(text).strip() else text
        return html.escape(said).replace("{", "&#123;").replace("}", "&#125;")
    back = back_address(back)
    button = f'<a id="back" href="{html.escape(back)}">{say("Back to Craft Conductor")}</a>\n' if back else ""
    page = _END_PAGE
    for key, value in (("@DONE_MORE@", say(END_PAGE_WORDS[1])), ("@DONE@", say(END_PAGE_WORDS[0])),
                       ("@FAILED_MORE@", say(END_PAGE_WORDS[3])), ("@FAILED@", say(END_PAGE_WORDS[2])),
                       ("@BACK@", button), ("@LANG@", lang if words else "en"),
                       ("@DIR@", "rtl" if words and lang == "ar" else "ltr")):
        page = page.replace(key, value)
    return page


class SignIn:
    """``rclone authorize``: rclone waits on this computer (http://127.0.0.1:<port>/) for the service's
    answer and prints the token once the owner signed in. The owner signs in from any device, at
    ``link`` (the service's own page). On this computer the browser comes back to rclone by itself; on
    a phone or another device it ends on a page that won't load (127.0.0.1 is that device), whose
    address the owner pastes: finish() hands it to rclone here."""

    def __init__(self, rc: Rclone, service: str, on_done=None, minutes: float = SIGN_IN_MINUTES, get=None,
                 client: tuple[str, str] | None = None, page: Path | None = None):
        if service not in SIGN_IN:
            raise CloudError("that service isn't signed in to in a browser")
        if client is not None and service != "drive":
            raise CloudError("your own client ID is for Google Drive only")
        self.service = service
        self.client = client     # (a Google client of its own: kept with the sign-in, for rclone to renew it)
        # Whose Google app Google limits (rate_limit_exceeded): rclone's shared one, Craft Conductor's, or none (yours)
        self.limited = "" if service != "drive" else "rclone" if client is None else "ours" if client == builtin_google_client() else ""
        self.state = "waiting"   # waiting, done, failed, cancelled
        self.url = ""            # rclone's own page here (http://127.0.0.1:<port>/auth?state=...)
        self.link = ""           # the service's sign-in page it sends to
        self.error = ""
        self.token = ""
        self._on_done = on_done
        self._get = get or _local_get
        args = ["authorize", service]
        if service == "drive":  # (only the files rclone makes: never the rest of the Drive)
            # (unpadded, as rclone reads it: a trailing "=" made it fail with "illegal base64 data", #398)
            args.append(base64.urlsafe_b64encode(json.dumps({"scope": "drive.file"}).encode()).decode().rstrip("="))
        args.append("--auth-no-open-browser")  # (the page gives the link: the owner may be on a phone)
        if page is not None:  # (the page the browser comes back to: Craft Conductor's, not rclone's, #530)
            args.append(f"--template={page}")
        env = {"RCLONE_DRIVE_CLIENT_ID": client[0], "RCLONE_DRIVE_CLIENT_SECRET": client[1]} if client else None
        self.proc = rc.popen(*args, env=env)
        self._timer = threading.Timer(minutes * 60, self.cancel, kwargs={"why": "time"})
        self._timer.daemon = True

    def start(self) -> SignIn:
        """Follow it in the background (once whoever waits for it has it)."""
        self._timer.start()
        threading.Thread(target=self._read, daemon=True, name="rclone-sign-in").start()
        return self

    def _read(self) -> None:
        out, last = [], ""
        for line in self.proc.stdout:
            out.append(line)
            m = re.search(r"(http://127\.0\.0\.1:\d+/auth\?state=[A-Za-z0-9_-]+)", line)
            if m and not self.url:
                self.url = m.group(1)
                threading.Thread(target=self._find_link, daemon=True, name="rclone-sign-in-link").start()
            if line.strip() and not line.lstrip().startswith("{"):
                last = line.strip()
        self.proc.wait()
        self._timer.cancel()
        text = "".join(out)
        if self.state == "waiting":
            token = answer_token(text)
            if token and self.proc.returncode == 0:
                self.token = token  # (still "waiting" while on_done keeps it: the page asks until it's connected)
            elif "<---" in text and self.proc.returncode == 0:
                self.state, self.error = "failed", "rclone's answer couldn't be read: cancel and try again"
            elif refused := re.search(r"No code returned by remote server: ([A-Za-z0-9_.-]+)", text):
                # (refused on the service's page: rclone's error ends with an empty "Help:", which was all it said, #531)
                self.state, self.error = "failed", self.refused(refused.group(1))
            else:
                self.state, self.error = "failed", why(last) if last else "the sign-in didn't finish"
        if self._on_done is not None:
            self._on_done(self)
        if self.state == "waiting":
            self.state = "done"
        self.token = ""

    def refused(self, error: str) -> str:
        """What the service said instead of a sign-in code (error=…: access_denied when Cancel was pressed there)."""
        if error == "rate_limit_exceeded" and self.limited:
            return RATE_LIMITED if self.limited == "rclone" else RATE_LIMITED_OURS
        if error == "access_denied":
            return f"{SERVICES[self.service]} wasn't allowed access on its page: Connect again, and allow it there"
        return f"the sign-in was refused ({error[:80]})"

    def _find_link(self) -> None:
        """The service's sign-in page: where rclone's own page sends (only one of the service's)."""
        from urllib.parse import urlsplit
        try:
            status, where = self._get(self.url)
        except OSError as e:
            status, where = 0, ""
            log.warning("rclone's sign-in page didn't answer: %s", e)
        u = urlsplit(where)
        if status in (301, 302, 303, 307, 308) and u.scheme == "https" and u.hostname in SIGN_IN_HOSTS[self.service]:
            self.link = where
        elif self.state == "waiting":
            self.error = "the sign-in page couldn't be found; cancel and try again"

    def _state(self) -> str:
        from urllib.parse import parse_qs, urlsplit
        return (parse_qs(urlsplit(self.url).query).get("state") or [""])[0]

    def finish(self, pasted: str) -> None:
        """The address the browser ended on (on another device): handed to rclone, which waits for it here.
        Only rclone's own address, with this sign-in's state, is ever asked for."""
        from urllib.parse import parse_qs, urlsplit
        if self.state != "waiting" or not self.url:
            raise CloudError("there's no sign-in waiting: start again")
        try:
            u, mine = urlsplit(str(pasted or "").strip()), urlsplit(self.url)
            port, want = u.port, mine.port
        except ValueError:
            raise CloudError("that isn't the address the browser ended on") from None
        q = parse_qs(u.query)
        if (u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost") or port != want or u.path not in ("", "/")
                or u.username or u.password):
            raise CloudError(f"that isn't the address the browser ended on (it starts with http://127.0.0.1:{want}/)")
        if not q:  # (a phone's page shows only "127.0.0.1:53682": not "from another sign-in", #506)
            raise CloudError("that address has no sign-in code in it: copy the whole address, with everything after "
                             "\"?\" (on a phone: ⋮ → Share → Copy)")
        if (q.get("state") or [""])[0] != self._state():
            raise CloudError("that address is from another sign-in: sign in again with the link above")
        if q.get("error"):
            raise CloudError(self.refused(q["error"][0]))
        if not q.get("code"):
            raise CloudError("that address has no sign-in code in it: copy the whole address")
        try:
            status, _ = self._get(f"http://127.0.0.1:{want}/?{u.query}")
        except OSError as e:
            raise CloudError(f"rclone didn't take the code ({e}): sign in again") from None
        if status >= 400:
            raise CloudError("rclone didn't take the code: sign in again")

    def cancel(self, why: str = "asked") -> None:
        if self.state != "waiting":
            return
        self.state = "cancelled"
        self.error = f"The sign-in took longer than {SIGN_IN_MINUTES} minutes: start it again." if why == "time" else ""
        if why == "time" and self.limited:
            # (Google shows its "Error 403: rate_limit_exceeded" on its own page and never comes back here)
            self.error += (" Did Google say \"rate_limit_exceeded\"? Then try again later, or use your own Google client ID "
                           "(Advanced).")
        try:
            self.proc.kill()
        except OSError:
            pass


def onedrive_drive(http, token: str) -> tuple[str, str]:
    """The signed-in account's own OneDrive: (drive_id, drive_type), which rclone needs besides the token."""
    access = json.loads(token)["access_token"]
    d = http.get_json("https://graph.microsoft.com/v1.0/me/drive", headers={"Authorization": f"Bearer {access}"},
                      cache=False)
    drive_id, drive_type = str(d.get("id") or ""), str(d.get("driveType") or "")
    if not re.fullmatch(r"[A-Za-z0-9!._-]+", drive_id) or drive_type not in ("personal", "business", "documentLibrary"):
        raise CloudError("OneDrive didn't say which drive is yours; try again")
    return drive_id, drive_type


# ------------------------------------------------------------------ the cloud, for every server
@dataclass(eq=False)
class Copy:
    """A backup to copy to the cloud: it waits (or is on its way), or it failed and waits for Try again."""
    root: Path                 # the server's folder
    archive: Path
    keep: int
    error: str | None = None   # (why it failed)
    gone: float | None = None  # (when it was first seen that the backup isn't there)

    @property
    def key(self) -> tuple[str, str]:
        return str(self.root), self.archive.name


def in_use(state_dir: Path) -> bool:
    """Whether a cloud is connected, or copies wait for one (asked without making a Cloud)."""
    return any((Path(state_dir) / "cloud" / name).is_file() for name in (CONNECTION, COPIES))


class Cloud:
    """The connected cloud: connecting and disconnecting, and each backup copied there in the background.

    ``tools()`` is the folder rclone is downloaded to; ``notify(text)`` tells the owner (the bell)."""

    LIST_FRESH = 60  # seconds a server's list of cloud backups is reused for
    RESUME_AFTER = 10       # seconds after opening until the copies from before go on (the servers start first)
    LOOK_AGAIN = 30         # how often it's looked whether a server whose copies wait is there again
    # How long a backup isn't there until its copy is forgotten: in a server that's there (it was deleted, or the
    # server's folder is still being copied here), and with the server away too (its drive isn't plugged in).
    DELETED_AFTER, AWAY_FOR = 86400, 90 * 86400

    def __init__(self, state_dir: Path, tools, http, notify=None, run=subprocess.run, popen=subprocess.Popen, get=None):
        self.dir = Path(state_dir) / "cloud"
        self.tools, self.http, self.notify = tools, http, notify or (lambda text: None)
        self._run, self._popen, self._get = run, popen, get
        self.lock = threading.RLock()
        self.downloading: dict = {"state": "idle"}
        self.signin: SignIn | None = None
        self.problem = ""            # the sign-in expired, or the keys stopped working
        self.space: dict = {}        # what the last Test said: total, used, free (bytes)
        self.status: dict[tuple[str, str], dict] = {}   # (server folder, backup name) -> how its copy is going
        self._folders: dict[str, list[str]] = {}         # server folder -> its folders in the cloud (_folders_there)
        self._finding = threading.Lock()                 # (while they're looked for, or made)
        self._lists: dict[str, tuple[float, list]] = {}  # server folder -> (when, its cloud backups)
        # (_forget_places puts new ones there instead of emptying them: who still looks writes in the old ones)
        self._copies: list[Copy] = []                    # the ones to make, in order, and the ones that failed
        self._copying = threading.RLock()                # (for _copies, its file and _worker)
        self._worker: threading.Thread | None = None
        self._wake, self._closing = threading.Event(), threading.Event()
        self._running: dict = {}                         # each rclone that's copying -> whether it's to the cloud
        self._load_copies()

    # ---------------------------------------------------------- state
    def connection(self) -> dict:
        try:
            data = json.loads((self.dir / CONNECTION).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) and data.get("service") in SERVICES and (self.dir / CONF).is_file() else {}

    def connected(self) -> bool:
        return bool(self.connection())

    def label(self) -> str:
        c = self.connection()
        return SERVICES.get(c.get("service"), "") if c.get("service") != "s3" else PROVIDERS.get(c.get("provider"), "S3")

    def info(self) -> dict:
        c = self.connection()
        s = self.signin
        found = installed(self.tools())
        return {"connected": bool(c), "service": c.get("service", ""), "label": self.label() if c else "",
                "account": c.get("account", ""), "bucket": c.get("bucket", ""), "folder": FOLDER,
                "since": c.get("since"), "problem": self.problem, "space": dict(self.space) if c else {},
                "installed": bool(found), "version": VERSION, "available": asset_name() is not None,
                "download": dict(self.downloading),
                "signin": {"service": s.service, "state": s.state, "link": s.link, "error": s.error,
                           "minutes": SIGN_IN_MINUTES} if s else None,
                "services": SERVICES, "providers": PROVIDERS,
                "google_app": "craft-conductor" if builtin_google_client() else "rclone"}

    def _rc(self) -> Rclone:
        return Rclone(verify(self.tools()), self.dir / CONF, run=self._run, popen=self._popen)

    def _root(self) -> str:
        c = self.connection()
        if not c:
            raise CloudError("no cloud is connected")
        return f"{REMOTE}:{c['bucket']}/{FOLDER}" if c["service"] == "s3" else f"{REMOTE}:{FOLDER}"

    def _save(self, section: dict, connection: dict) -> None:
        """rclone.conf and cloud.json, in a folder of this account's only."""
        def which(c: dict) -> tuple:
            return tuple(c.get(k) for k in ("service", "provider", "bucket"))
        before = self.connection()
        if before and which(before) != which(connection):  # (what waits was for the other one)
            self._forget_copies()
        with self._copying:  # (it can be another account of the same service: only its list says what's there)
            for key in [k for k, st in self.status.items() if st.get("state") in ("done", "pruned")]:
                del self.status[key]
        self.dir.mkdir(parents=True, exist_ok=True)
        private.own_folder(self.dir)
        private.write_text(self.dir / CONF, conf_text(section))
        private.write_text(self.dir / CONNECTION, json.dumps({**connection, "since": int(time.time())}) + "\n")
        self.problem = ""
        self.space = {}
        self._forget_places()
        self._start()  # (signed in again: what waits goes on; what failed waits for Try again, #710)

    # ---------------------------------------------------------- rclone itself
    def download_tool(self) -> None:
        """Download rclone in the background (the page asks how it's going)."""
        with self.lock:
            if self.downloading.get("state") == "downloading" or installed(self.tools()):
                return
            self.downloading = {"state": "downloading", "got": 0, "size": None}

        def progress(got, size):
            self.downloading.update(got=got, size=size)

        def run():
            try:
                download(self.http, self.tools(), progress=progress)
                self.downloading = {"state": "done"}
            except Exception as e:  # (anything: said on the page, nothing kept)
                log.warning("rclone wasn't downloaded: %s", e)
                self.downloading = {"state": "error", "error": str(e)}
        threading.Thread(target=run, daemon=True, name="rclone-download").start()

    # ---------------------------------------------------------- connecting
    def start_signin(self, service: str, client_id: str = "", client_secret: str = "", lang: str = "en",
                     back: str = "") -> dict:
        """``lang``: the control panel's language, and ``back`` its address, for the page the browser ends on."""
        client = None
        if client_id or client_secret:
            if service != "drive":
                raise CloudError("your own client ID is for Google Drive only")
            if not GOOGLE_CLIENT_ID.fullmatch(client_id):
                raise CloudError("that isn't a Google client ID (it ends in .apps.googleusercontent.com)")
            if not GOOGLE_CLIENT_SECRET.fullmatch(client_secret):
                raise CloudError("that isn't the client secret Google gave with that client ID")
            client = (client_id, client_secret)
        elif service == "drive":  # (Sign in again: through the sign-in's own Google client, if it has one, #515;
            client = self._kept_client() or builtin_google_client()  # otherwise Craft Conductor's, #473)
        with self.lock:
            if self.signin is not None and self.signin.state == "waiting":
                self.signin.cancel()
            self.dir.mkdir(parents=True, exist_ok=True)
            private.own_folder(self.dir)
            # (rclone authorize doesn't read or write the settings: an empty file of its own)
            rc = Rclone(verify(self.tools()), self.dir / "authorize.conf", run=self._run, popen=self._popen)
            page = self.dir / END_PAGE
            page.write_text(end_page(lang, back), encoding="utf-8")  # (no secret: the words, the panel's address)
            self.signin = SignIn(rc, service, on_done=self._signed_in, get=self._get, client=client, page=page)
            self.signin.start()
        return self.info()

    def _kept_client(self) -> tuple[str, str] | None:
        """The Google client kept with the Drive sign-in (yours or Craft Conductor's, for rclone's renewals): None
        for rclone's own."""
        if self.connection().get("service") != "drive":
            return None
        try:
            text = (self.dir / CONF).read_text(encoding="utf-8")
        except OSError:
            return None
        kept = dict(re.findall(r"^(client_id|client_secret) = (.+)$", text, re.M))
        client_id, secret = kept.get("client_id", "").strip(), kept.get("client_secret", "").strip()
        return (client_id, secret) if GOOGLE_CLIENT_ID.fullmatch(client_id) and GOOGLE_CLIENT_SECRET.fullmatch(secret) else None

    def _signed_in(self, s: SignIn) -> None:
        if s.state != "waiting" or not s.token or s is not self.signin:
            return
        try:
            section = {"type": s.service, "token": s.token}
            if s.service == "drive":
                section["scope"] = "drive.file"
                if s.client:  # (rclone renews the sign-in through the same client)
                    section["client_id"], section["client_secret"] = s.client
            elif s.service == "onedrive":
                section["drive_id"], section["drive_type"] = onedrive_drive(self.http, s.token)
            self._save(section, {"service": s.service})
            log.info("connected %s for backups", SERVICES[s.service])
        except Exception as e:
            s.state, s.error = "failed", str(e) or "the sign-in couldn't be saved"
            log.warning("connecting %s failed: %s", SERVICES[s.service], e)
        finally:
            s.token = ""

    def finish_signin(self, pasted: str) -> dict:
        s = self.signin
        if s is None:
            raise CloudError("there's no sign-in waiting: start again")
        s.finish(pasted)
        return self.info()

    def cancel_signin(self) -> None:
        s = self.signin
        if s is not None:
            s.cancel()

    def connect_s3(self, provider: str, endpoint: str, region: str, bucket: str, key_id: str, secret: str) -> dict:
        """S3-style storage: checked (the bucket can be listed) before it's kept."""
        if provider not in PROVIDERS:
            raise CloudError("choose which storage it is")
        endpoint, region, bucket, key_id = (str(x or "").strip() for x in (endpoint, region, bucket, key_id))
        secret = str(secret or "").strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise CloudError("the bucket name is 3 to 63 small letters, digits, dots and dashes")
        if not key_id or not secret or len(key_id) > 256 or len(secret) > 256:
            raise CloudError("enter the access key ID and the secret key")
        if endpoint and not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::\d{1,5})?/?", endpoint):
            raise CloudError("the endpoint is an https:// address, e.g. https://s3.eu-central-003.backblazeb2.com")
        if not endpoint and provider != "AWS":
            raise CloudError("enter the endpoint address your storage gives")
        if region and not re.fullmatch(r"[A-Za-z0-9-]{1,40}", region):
            raise CloudError("the region is a short name, e.g. us-east-1 (or leave it empty)")
        section = {"type": "s3", "provider": provider, "access_key_id": key_id, "secret_access_key": secret,
                   "no_check_bucket": "true"}
        if endpoint:
            section["endpoint"] = endpoint
        if region:
            section["region"] = region
        # Tried first with a settings file of its own: a wrong key never replaces a working cloud.
        self.dir.mkdir(parents=True, exist_ok=True)
        private.own_folder(self.dir)
        trial = self.dir / "trial.conf"
        try:
            private.write_text(trial, conf_text(section))
            Rclone(verify(self.tools()), trial, run=self._run, popen=self._popen).run(
                "lsjson", "--max-depth", "1", "--dirs-only", f"{REMOTE}:{bucket}", timeout=60)
        finally:
            trial.unlink(missing_ok=True)
        self._save(section, {"service": "s3", "provider": provider, "bucket": bucket})
        log.info("connected S3-style storage (%s) for backups", PROVIDERS[provider])
        return self.info()

    def disconnect(self) -> None:
        """Forget the cloud here (the backups already there stay)."""
        self.cancel_signin()
        self._forget_copies()
        for name in (CONF, CONNECTION):
            (self.dir / name).unlink(missing_ok=True)
        self._forget_copies()  # (one queued in between)
        self.problem = ""
        self.space = {}
        self._forget_places()
        log.info("the cloud for backups was disconnected")

    def test(self) -> dict:
        """List the backups folder: says whether the cloud still answers; the space when it says."""
        rc = self._rc()
        try:
            rc.run("mkdir", self._root(), timeout=60)
            space = {}
            try:
                about = json.loads(rc.run("about", f"{REMOTE}:", "--json", timeout=60) or "{}")
                space = {k: about[k] for k in ("total", "used", "free") if isinstance(about.get(k), int)}
            except (CloudError, ValueError):
                pass  # (S3-style storage doesn't say)
        except CloudError as e:
            self._failed(str(e))
            raise
        self.problem = ""
        self.space = space
        return space

    def _failed(self, error: str) -> None:
        if expired(error) and not self.problem:
            self.problem = (f"{self.label()}: the sign-in stopped working. Sign in again in Craft Conductor settings "
                            "→ Folders → Cloud backups.")
            log.warning("cloud backups: %s (%s)", self.problem, error)
            self.notify(self.problem)

    # ---------------------------------------------------------- each server's folder there
    def _folders_there(self, rc: Rclone, root: Path) -> list[str]:
        """The server's folders in the cloud, the one its backups are copied to last: named after its folder, or
        "<name>-2" and so on when another server's (another computer's, or one somewhere else here) has it, as
        backup._copy_dir. There's one of them, but two or more when Craft Conductor 0.31.4 or older looked for it twice
        at once (for a copy, and for the page's list): Google Drive keeps two files of one name, so the folder has two marks,
        which read as another server's, and the next copies went in a new folder (#819)."""
        from .backup import copy_owner
        key = str(root)
        with self._finding:  # (one at a time: it's made once)
            folders = self._folders  # (what's found now is of no use once they're forgotten: _forget_places)
            if key in folders:
                return folders[key]
            try:
                me, base = copy_owner(root), self._root()
            except OSError as e:  # (hub.json: without it, whose folder is whose can't be told)
                log.warning("couldn't read which servers were moved: %s", e)
                raise CloudError("Craft Conductor couldn't read its own settings just now") from None
            safe, mine, free = safe_name(root.name), [], ""
            for n in range(1, 100):
                name = safe if n == 1 else f"{safe}-{n}"
                try:
                    owner = rc.run("cat", f"{base}/{name}/{OWNER}", timeout=60).strip()
                except CloudError as e:
                    if not re.search(r"not found|doesn't exist|does not exist|NoSuchKey|directory not found|object not found",
                                     str(e), re.I):
                        raise
                    owner = ""
                if not owner:
                    free = name
                    break
                if not owner.replace(me, "").strip():  # (its mark, once or more)
                    mine.append(name)
            if not mine:
                if not free:
                    raise CloudError(f"too many servers named {safe} copy their backups to the cloud")
                rc.run("rcat", f"{base}/{free}/{OWNER}", timeout=60, input=me.encode())
                mine.append(free)
            folders[key] = mine
            return mine

    def _forget_places(self) -> None:
        """Which folder in the cloud is whose is looked up again, and what's in it. What's still being looked up doesn't count
        any more: a new server in the place of one that was just deleted would copy to that one's folder (#839)."""
        self._folders, self._lists = {}, {}

    def servers_moved(self, moved: list[tuple[Path, Path]]) -> None:
        """The servers' folders are in another place now (was, is): the copies still waiting are of the same servers,
        and which folder there is whose is looked up again."""
        def now(path: Path) -> Path:
            return next((new / path.relative_to(was) for was, new in moved if path.is_relative_to(was)), path)
        with self._copying:
            for copy in self._copies:
                copy.root, copy.archive = now(copy.root), now(copy.archive)
            self._save_copies()
            for root, name in list(self.status):
                if (new := str(now(Path(root)))) != root:
                    self.status[(new, name)] = self.status.pop((root, name))
        self._forget_places()

    # ---------------------------------------------------------- copies
    def queue(self, root: Path, archive: Path, keep: int) -> None:
        """Copy a backup there, in the background (one at a time)."""
        if not self.connected():
            return
        root, archive, keep = Path(root), Path(archive), max(1, int(keep))
        with self._copying:
            copy = self._find(str(root), archive.name)
            if copy is not None and copy.error is None:  # (it waits already, or is on its way: never twice)
                copy.keep = keep
            else:
                if copy is not None:
                    self._copies.remove(copy)
                copy = Copy(root, archive, keep)
                self._copies.append(copy)
                self.status[copy.key] = {"state": "waiting"}
                self._save_copies()
            self._start()

    def resume(self) -> None:
        """Craft Conductor was opened: the copies that waited when it closed go on, in the background."""
        self._start(self.RESUME_AFTER)

    def close(self) -> None:
        """Craft Conductor closes: the rclones it started for copies are ended. What was on its way to the cloud is
        noted as waiting (since it was queued): it's made again, whole."""
        self._closing.set()
        self._wake.set()
        self._end_copying()

    def _find(self, root: str, name: str) -> Copy | None:
        return next((c for c in self._copies if c.key == (root, name)), None)

    def _load_copies(self) -> None:
        """What waited and what had failed when Craft Conductor closed (or the power went)."""
        path = self.dir / COPIES
        try:
            data = private.read_json(path)
        except FileNotFoundError:
            return
        except (OSError, RecursionError) as e:  # (nested too deep: damaged)
            log.warning("couldn't read which copies to the cloud wait: %s", e)
            return
        listed = data.get("copies") if isinstance(data, dict) else None
        if not isinstance(listed, list):
            log.warning("%s is damaged: the copies to the cloud that waited aren't known any more", path)
            return
        for x in listed:
            try:
                error = x["error"]
                copy = Copy(Path(x["root"]), Path(x["archive"]), max(1, int(x["keep"])),
                            None if error is None else str(error), None if x["gone"] is None else float(x["gone"]))
                fits = copy.root.is_absolute() and copy.archive.is_absolute() and copy.archive.name.endswith(".tar.gz")
            except (KeyError, TypeError, ValueError, OverflowError):  # (a number like 1e999)
                continue
            if fits and self._find(*copy.key) is None:
                self._copies.append(copy)
                self.status[copy.key] = {"state": "waiting"} if copy.error is None else {"state": "failed", "error": copy.error}
        for copy in [c for c in self._copies if c.error is not None]:  # (nobody presses Try again for a deleted backup)
            self._is_there(copy)

    def _save_copies(self) -> None:
        """Note them (with ``_copying`` held), whole or not at all, also when the power goes. An error that names a web
        address is noted without what follows its "?" (it can hold a key)."""
        path = self.dir / COPIES
        listed = [{"root": str(c.root), "archive": str(c.archive), "keep": c.keep, "gone": c.gone,
                   "error": None if c.error is None else re.sub(r"(https?://[^\s\"'?]*)\?[^\s\"']*", r"\1", c.error)}
                  for c in self._copies]
        try:
            if not listed:
                private.unlink(path)
            elif self.dir.is_dir():  # (it isn't while Craft Conductor is being uninstalled)
                tmp = path.with_name(path.name + ".tmp")
                with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                    json.dump({"copies": listed}, f, indent=1)
                    f.flush()
                    os.fsync(f.fileno())  # (it's for when the power goes)
                private.replace(tmp, path)
        except OSError as e:  # (the copies go on: only after a restart they wouldn't)
            log.warning("couldn't note which copies to the cloud wait: %s", e)

    def _forget_copies(self) -> None:
        """Another cloud, or none: what waited or failed was for this one, and what's on its way is ended."""
        with self._copying:
            self._copies.clear()
            self.status.clear()
            self._save_copies()
        self._end_copying(only_there=True)

    # (the rclones that copy)
    def _end_copying(self, only_there: bool = False) -> None:
        for proc, there in list(self._running.items()):
            if there or not only_there:
                try:
                    proc.kill()
                except OSError:
                    pass  # (it has ended)

    def _end_leftover(self) -> None:
        """An rclone that went on copying after Craft Conductor was ended by force: ended before its copy is made
        again (both at once could leave the backup in Google Drive twice). Only the very process that was noted."""
        from .daemon import drop_pid, noted_pid, pid_alive
        path = self.dir / RCLONE_PID
        try:
            pid = noted_pid(path, unsure=False)
            if pid:
                log.info("ending the rclone that was still copying from before")
                os.kill(pid, signal.SIGTERM)
                for _ in range(50):
                    if not pid_alive(pid):
                        break
                    time.sleep(0.1)
            drop_pid(path)
        except OSError as e:
            log.warning("couldn't end the rclone from before: %s", e)

    def _run_copy(self, rc: Rclone, src: str, dest: str, progress, there: bool) -> None:
        """rclone copies one file, to the cloud (``there``) or from it. ``progress(percent)`` as it goes."""
        from .daemon import drop_pid, note_pid
        proc = rc.popen("copyto", src, dest, "--use-json-log", "--stats", "2s", "--stats-log-level", "NOTICE", "-v")
        self._running[proc] = there
        noted = there and isinstance(getattr(proc, "pid", None), int)
        done = False
        try:
            if noted:
                try:
                    note_pid(self.dir / RCLONE_PID, proc.pid)
                except OSError as e:
                    log.warning("couldn't note which rclone is copying: %s", e)
            if self._closing.is_set():  # (it closed just as this one started)
                proc.kill()
            said = []
            for line in proc.stdout:
                pct = _progress(line)
                if pct is not None:
                    progress(pct)
                elif line.strip():
                    said = (said + [line])[-20:]
            failed = proc.wait()
            done = True
            if failed:
                raise CloudError(why("".join(said)))
        finally:
            if not done:
                proc.kill()
            self._running.pop(proc, None)
            if noted:
                try:
                    drop_pid(self.dir / RCLONE_PID)
                except OSError:
                    pass  # (it's told by its start too: another program is never taken for it)

    # (the background)
    def _start(self, after: float = 0) -> None:
        """Have the copies that wait made (``after`` so many seconds)."""
        with self._copying:
            if self._closing.is_set() or not any(c.error is None for c in self._copies) or not self.connected():
                return
            self._wake.set()
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, args=(after,), daemon=True, name="cloud-backups")
                self._worker.start()

    def _work(self, after: float) -> None:
        try:
            self._closing.wait(after)
            self._end_leftover()
        except Exception:  # (the copies are made all the same)
            log.exception("something went wrong before the copies to the cloud")
        while True:
            self._wake.clear()
            copy = None
            try:
                copy = self._next()
                if copy is not None:
                    self._copy(copy)
                    continue
            except Exception as e:  # (one copy never stops the next)
                log.exception("copying to the cloud failed")
                if copy is not None:
                    self._failed_copy(copy, str(e) or type(e).__name__)
            with self._copying:
                if (self._closing.is_set() or not self.connected()
                        or not any(c.error is None for c in self._copies)):
                    self._worker = None
                    return
            self._wake.wait(self.LOOK_AGAIN)  # (a server isn't there: its drive is away, or it's still being copied here)

    def _next(self) -> Copy | None:
        """The next copy that can be made. Those of a server that isn't there now wait."""
        if not self.connected():
            return None
        with self._copying:
            waiting = [c for c in self._copies if c.error is None]
        return next((c for c in waiting if not self._closing.is_set() and self._is_there(c)), None)

    def _is_there(self, copy: Copy) -> bool:
        archive, cfg = copy.archive, None
        if not _is_file(archive) and (cfg := _config(copy.root)) is not None:
            archive = cfg.backups.dir / archive.name  # (the server's backups can be in another folder now)
        there = _is_file(archive)
        with self._copying:
            if there != (copy.gone is None) or there and archive != copy.archive:
                copy.gone = None if there else time.time()
                copy.archive = archive if there else copy.archive
                self._save_copies()
            until = self.DELETED_AFTER if cfg is not None and cfg.backups.dir.is_dir() else self.AWAY_FOR
            if copy in self._copies and copy.gone is not None and time.time() - copy.gone > until:
                log.info("the backup %s was deleted before it was copied to the cloud", copy.archive.name)
                self._copies.remove(copy)
                self.status.pop(copy.key, None)
                self._save_copies()
        return there

    # (one copy)
    def upload(self, root: Path, archive: Path, keep: int) -> None:
        """Copy a backup there now."""
        with self._copying:
            copy = self._find(str(root), archive.name)
            if copy is None:
                copy = Copy(Path(root), Path(archive), keep)
                self._copies.append(copy)
            copy.keep, copy.error = keep, None
            self._save_copies()
        self._copy(copy)

    def _copy(self, copy: Copy) -> None:
        from . import backup
        archive = copy.archive
        try:
            if not archive.is_file():
                raise CloudError("the backup isn't there any more")
            rc = self._rc()
            folders = [f"{self._root()}/{name}" for name in self._folders_there(rc, copy.root)]
            folder = folders[-1]
            st = {"state": "uploading", "pct": 0}
            with self._copying:
                if copy not in self._copies:
                    return
                self.status[copy.key] = st
            listed, size = [b for f in folders for b in self._ls(rc, f, notes=True)], archive.stat().st_size
            before = {b["name"]: b["size"] for b in listed if BACKUP_NAME.fullmatch(b["name"])}
            own = backup.copies_made(copy.root, "cloud")
            name = backup.copy_name(archive.name, [n for n in before if before[n] != size], own)
            if own is not None and name in before and name not in own:
                # This very backup is there, and it can't be told who copied it: another computer (it was downloaded from
                # there, or put here by hand), or this server, cut off before it was written down. So it's done, and not
                # written down as its own: the clean-up would delete the other computer's (#781).
                if name + ".json" not in {b["name"] for b in listed}:
                    self._send_note(rc, archive, folder, name)
            else:
                self._run_copy(rc, str(archive), f"{folder}/{name}", lambda pct: st.update(pct=pct), there=True)
                made = backup.note_copy(copy.root, "cloud", name, before)
                self._send_note(rc, archive, folder, name)
                cfg = _config(copy.root)  # (how many to keep can have been changed while it waited)
                self._prune(rc, folders, cfg.backups.cloud_keep if cfg is not None else copy.keep, copy.root, made)
            with self._copying:
                if copy not in self._copies:  # (the cloud was disconnected meanwhile)
                    return
                self._copies.remove(copy)
                if self.status.get(copy.key, {}).get("state") != "pruned":
                    self.status[copy.key] = {"state": "done", "time": int(time.time())}
                self._save_copies()
            self._lists.pop(str(copy.root), None)
            self.problem = ""
            log.info("copied the backup %s to %s", archive.name, self.label())
        except Exception as e:  # (whatever it was: it says so, with Try again, not Uploading or Waiting for good, #758)
            theirs = isinstance(e, CloudError)
            error = str(e) if theirs else f"a file couldn't be read: {_reason(e)}" if isinstance(e, OSError) else str(e) or type(e).__name__
            signed_out = theirs and expired(error)  # (a file's "[Errno 403]" says nothing of the sign-in)
            if copy.archive != archive or not _is_file(archive):  # (its server was moved to another folder meanwhile: it's
                with self._copying:                               # made again from there; or it's gone: see _is_there)
                    if copy in self._copies:
                        self.status[copy.key] = {"state": "waiting"}
                return
            # (a sign-in that stopped working, in words: rclone's own says "couldn't fetch token: invalid_grant", #513)
            if not self._failed_copy(copy, SIGNED_OUT if signed_out else error):
                return
            log.warning("couldn't copy the backup %s to the cloud: %s", archive.name, e, exc_info=not theirs)
            if theirs:
                self._failed(error)

    def _failed_copy(self, copy: Copy, error: str) -> bool:
        """Note why it failed. False when that's nothing to say: Craft Conductor closes (it waits: it's made again),
        or the cloud was disconnected."""
        with self._copying:
            if copy not in self._copies:
                return False
            if self._closing.is_set():
                self.status[copy.key] = {"state": "waiting"}
                return False
            copy.error = error
            self.status[copy.key] = {"state": "failed", "error": error}
            self._save_copies()
            return True

    def _send_note(self, rc: Rclone, archive: Path, folder: str, name: str) -> None:
        """The backup's details (snapshots.note_path: its settings and mod list, its passwords locked to this
        computer) go with it, so a backup brought back from the cloud restores whole (#405)."""
        from . import snapshots
        note = snapshots.note_path(archive)
        if not note.is_file():
            return  # (an older backup: none was made)
        snapshots.secure_notes_once(archive.parent)  # (an older note's passwords locked before it leaves)
        rc.run("copyto", str(note), f"{folder}/{name}.json", timeout=300)

    def _prune(self, rc: Rclone, folders: list[str], keep: int, root: Path, made: set[str]) -> None:
        """Delete the oldest of the copies there that this server ``made`` (backup.note_copy), all but the newest ``keep``."""
        there = {folder: {b["name"] for b in self._ls(rc, folder, notes=True)} for folder in folders}
        names = sorted({name for listed in there.values() for name in listed if BACKUP_NAME.fullmatch(name) and name in made})
        for name in names[:-keep] if keep > 0 else []:
            for folder, listed in there.items():
                for file in (name, name + ".json"):
                    if file in listed:
                        rc.run("deletefile", f"{folder}/{file}", timeout=120)
            with self._copying:  # (#404: its copy there is gone, to keep the number of copies)
                copy = self._find(str(root), name)
                if copy is not None and copy.error is not None:
                    self._copies.remove(copy)
                    self._save_copies()
                self.status[(str(root), name)] = {"state": "pruned"}

    def _ls(self, rc: Rclone, folder: str, notes: bool = False) -> list[dict]:
        try:
            items = json.loads(rc.run("lsjson", "--files-only", folder, timeout=120) or "[]")
        except CloudError as e:
            if re.search(r"directory not found|not found|doesn't exist", str(e), re.I):
                return []
            raise
        except ValueError:
            raise CloudError("the cloud's list of backups didn't look right") from None
        return [{"name": i["Name"], "size": int(i.get("Size") or 0), "time": str(i.get("ModTime") or "")}
                for i in items if isinstance(i, dict) and (BACKUP_NAME.fullmatch(str(i.get("Name") or ""))
                                                           or notes and NOTE_NAME.fullmatch(str(i.get("Name") or "")))]

    def backups(self, root: Path, fresh: bool = False) -> list[dict]:
        """This server's backups in the cloud, newest first (reused for LIST_FRESH seconds). ``own``: whether this server
        made it, and not one in the same place on another computer (#781)."""
        from .backup import copies_made
        key, lists = str(root), self._lists  # (these ones: _forget_places)
        hit = lists.get(key)
        if hit and not fresh and time.time() - hit[0] < self.LIST_FRESH:
            return hit[1]
        rc = self._rc()
        try:
            listed = {b["name"]: b for name in self._folders_there(rc, root) for b in self._ls(rc, f"{self._root()}/{name}")}
            found = sorted(listed.values(), key=lambda b: b["name"], reverse=True)
        except CloudError as e:
            self._failed(str(e))
            raise
        made = copies_made(root, "cloud")
        for b in found:
            b["own"] = made is None or b["name"] in made
        lists[key] = (time.time(), found)
        return found

    def statuses(self, root: Path) -> dict[str, dict]:
        """How each of the server's backups' copies is going, by backup name: the ones that wait or failed, and
        the ones made since Craft Conductor was opened."""
        return {name: dict(st) for (r, name), st in list(self.status.items()) if r == str(root)}

    def fetch(self, root: Path, name: str, backups_dir: Path, progress=None) -> Path:
        """Download one of the server's backups from the cloud into its backups folder (then it's a
        backup like the others: Restore…). Kept only once it's all there."""
        if not BACKUP_NAME.fullmatch(name or ""):
            raise CloudError("that isn't a backup's name")
        backups_dir = Path(backups_dir)
        dest = backups_dir / name
        if dest.exists():
            return dest
        rc = self._rc()
        folder, listed = "", {}
        for its in reversed(self._folders_there(rc, root)):
            folder = f"{self._root()}/{its}"
            listed = {b["name"]: b for b in self._ls(rc, folder)}
            if name in listed:
                break
        if name not in listed:
            raise CloudError("that backup isn't in the cloud any more")
        import shutil
        from . import backup
        backups_dir.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(backups_dir).free < listed[name]["size"] + (256 << 20):
            raise CloudError("there isn't enough free disk space for it")
        part = backups_dir / (name + ".part")
        try:
            self._run_copy(rc, f"{folder}/{name}", str(part), progress or (lambda pct: None), there=False)
            if part.stat().st_size != listed[name]["size"]:
                raise CloudError("the download was cut short")
            self._fetch_note(rc, folder, name, dest)
            backup.note_downloaded(dest)
            os.replace(part, dest)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        log.info("downloaded the backup %s from %s", name, self.label())
        return dest


    NOTE_LIMIT = 50 << 20  # (a backup's details are a few kilobytes to a few megabytes)

    def _fetch_note(self, rc: Rclone, folder: str, name: str, dest: Path) -> None:
        """The backup's details, when they went to the cloud with it (#405): an older copy has none, and is
        restored as an older backup (its files)."""
        from . import private, snapshots
        listed = {b["name"]: b for b in self._ls(rc, folder, notes=True)}
        note = listed.get(name + ".json")
        if not note or note["size"] > self.NOTE_LIMIT:
            return
        part = dest.with_name(dest.name + ".json.part")
        try:
            rc.run("copyto", f"{folder}/{name}.json", str(part), timeout=300)
            data = json.loads(part.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                private.write_text(snapshots.note_path(dest), json.dumps(data))
        except (CloudError, OSError, ValueError) as e:  # (the backup still comes back: as its files)
            log.warning("the details of the backup %s didn't come back from the cloud: %s", name, e)
        finally:
            part.unlink(missing_ok=True)


def _config(root: Path):
    """The server's settings as they are now (None: it isn't there, or they can't be read)."""
    from . import config
    try:
        return config.load(root)
    except Exception:  # (a server that's away, half copied, or with a mistake in its file)
        return None


def _reason(e: Exception) -> str:
    """What Windows (or Linux, or the Mac) said of a file: with its name, but not where it is on this computer (it's on the
    Backups page, for everybody who may see that)."""
    if not isinstance(e, OSError) or not e.strerror:
        return str(e)
    return f"{e.strerror} ({Path(os.fsdecode(e.filename)).name})" if isinstance(e.filename, (str, bytes)) else e.strerror


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:  # (a drive that doesn't answer)
        return False


def _progress(line: str) -> int | None:
    """The percentage in one of rclone's progress lines (--use-json-log --stats), else None."""
    try:
        stats = json.loads(line).get("stats")
    except (ValueError, AttributeError):
        stats = None
    if isinstance(stats, dict) and stats.get("totalBytes"):
        return max(0, min(100, int(100 * int(stats.get("bytes") or 0) / int(stats["totalBytes"]))))
    m = re.search(r"Transferred:.*?,\s*(\d{1,3})%", line)
    return int(m.group(1)) if m else None
