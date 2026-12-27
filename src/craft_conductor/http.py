"""Minimal HTTP client built on urllib (no third-party dependencies)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from http.client import HTTPException
from pathlib import Path
from typing import Any

from . import __version__

log = logging.getLogger(__name__)

USER_AGENT = f"silverWRX03/craft-conductor/{__version__} (+https://github.com/silverWRX03/craft-conductor)"


class HttpError(Exception):
    """A site that didn't give what was asked. Wherever it's shown it reads as :attr:`friendly`; the whole address and
    the cause (``full``) are in tracebacks, so in the failure reports, and in the log file (cli.LogFormat, #790)."""

    def __init__(self, url: str, status: int | None, message: str):
        super().__init__(message)
        self.url = url
        self.status = status
        self.reason = message
        self.full = f"{message} ({url})"
        self.add_note(self.full)

    def __str__(self) -> str:
        return self.friendly

    @property
    def friendly(self) -> str:
        """For people: which site, and what went wrong, without the full URL."""
        host = urllib.parse.urlsplit(self.url).hostname or "the internet"
        if self.reason.startswith(("the server's security certificate", "that server must be reached")):
            return self.reason  # a security refusal: say exactly why
        if isinstance(self, CutOff):
            return f"the download from {host} was cut off before it was complete, so it wasn't used; try again"
        if self.status == 404:
            return f"{host} doesn't have that (not found)"
        if self.status == 429:
            return f"{host} is busy (too many requests); try again in a minute"
        if self.status is not None and self.status >= 500:
            return f"{host} is having trouble (HTTP {self.status}); try again in a few minutes"
        if "timed out" in self.reason.lower():
            return f"{host} took too long to answer; check your internet connection and try again"
        if self.status is None:
            return f"couldn't reach {host}; check your internet connection and try again"
        return f"{host} refused the request (HTTP {self.status})"


class CutOff(HttpError):
    """A download that ended too soon (or isn't as long as the site said), at every try (#752)."""


def site_error(error: BaseException | None) -> HttpError | None:
    """The site's error that ``error`` is, or was raised over."""
    while error is not None and not isinstance(error, HttpError):
        error = error.__cause__ or error.__context__
    return error


def _cut_off(url: str, error: Exception) -> HttpError:
    """An answer that stopped part way, or that isn't one (cut off, or a sign-in page of the network's own), in the words
    for a site that can't be reached: never the error's own (#790)."""
    return HttpError(url, None, f"request failed: {error or type(error).__name__}")


class HashMismatch(Exception):
    pass


class TooBig(HashMismatch):
    """A download went past the size it was allowed (so it isn't the file that was expected)."""


class PinMismatch(ConnectionError):
    """A pinned server presented a different certificate: someone may be in the middle."""


def _pinned_opener(fp: str) -> urllib.request.OpenerDirector:
    """HTTPS that trusts exactly one certificate: the one whose fingerprint is ``fp``."""
    import http.client
    from .tlscert import fingerprint

    class Connection(http.client.HTTPSConnection):
        def __init__(self, *args, **kwargs):
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.check_hostname = False     # self-signed: the fingerprint below is the check
            ctx.verify_mode = ssl.CERT_NONE
            kwargs["context"] = ctx
            super().__init__(*args, **kwargs)

        def connect(self):
            super().connect()
            der = self.sock.getpeercert(binary_form=True)
            if not der or not hmac.compare_digest(fingerprint(der), fp):
                self.sock.close()
                raise PinMismatch("the server's certificate doesn't match the invite")

    class Handler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Connection, req)

    class NoRedirects(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):  # (never on elsewhere: an answer to go to plain HTTP is an error)
            return None

    # Nothing but the pinned HTTPS (no plain HTTP, FTP or files, for anything it's sent on to).
    opener = urllib.request.OpenerDirector()
    for h in (urllib.request.ProxyHandler(), Handler(), NoRedirects(), urllib.request.HTTPDefaultErrorHandler(),
              urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
        opener.add_handler(h)
    return opener


_WINDOWS = sys.platform == "win32"
_asked_windows: set[tuple[str, int]] = set()  # sites Windows was asked about (once each)


def _windows_check_chain(der: bytes) -> bool:
    """Have Windows check a certificate's chain itself. A new Windows has only some of the root
    certificates it trusts; its own check fetches a missing one from Windows Update into its
    store, where Python's next connection finds it. (Python only reads the store.)"""
    import ctypes
    from ctypes import wintypes

    class EnhkeyUsage(ctypes.Structure):  # CERT_ENHKEY_USAGE (none listed: any usage)
        _fields_ = [("cUsageIdentifier", wintypes.DWORD), ("rgpszUsageIdentifier", ctypes.c_void_p)]

    class UsageMatch(ctypes.Structure):  # CERT_USAGE_MATCH
        _fields_ = [("dwType", wintypes.DWORD), ("Usage", EnhkeyUsage)]

    class ChainPara(ctypes.Structure):  # CERT_CHAIN_PARA
        _fields_ = [("cbSize", wintypes.DWORD), ("RequestedUsage", UsageMatch)]

    crypt32 = ctypes.WinDLL("crypt32")
    crypt32.CertCreateCertificateContext.restype = ctypes.c_void_p
    crypt32.CertCreateCertificateContext.argtypes = [wintypes.DWORD, ctypes.c_char_p, wintypes.DWORD]
    crypt32.CertGetCertificateChain.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ChainPara),
        wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    crypt32.CertFreeCertificateChain.argtypes = [ctypes.c_void_p]
    crypt32.CertFreeCertificateContext.argtypes = [ctypes.c_void_p]
    cert = crypt32.CertCreateCertificateContext(0x10001, der, len(der))  # X.509 + PKCS #7 encoding
    if not cert:
        return False
    try:
        para, chain = ChainPara(cbSize=ctypes.sizeof(ChainPara)), ctypes.c_void_p()
        if not crypt32.CertGetCertificateChain(None, cert, None, None, ctypes.byref(para), 0, None,
                                               ctypes.byref(chain)):
            return False
        crypt32.CertFreeCertificateChain(chain)
        return True
    finally:
        crypt32.CertFreeCertificateContext(cert)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    """HTTPS that, on Windows, asks Windows for a root certificate it hasn't fetched yet (#64)."""

    def https_open(self, req):
        try:
            return super().https_open(req)
        except urllib.error.URLError as e:
            if not (_WINDOWS and isinstance(e.reason, ssl.SSLCertVerificationError)):
                raise
            u = urllib.parse.urlsplit(req.full_url)  # (each redirect comes here with its own URL)
            site = (u.hostname or "", u.port or 443)
            if site in _asked_windows or req.host.lower() != u.netloc.lower():  # (or through a proxy)
                raise
            _asked_windows.add(site)
            try:  # the site's certificate, unchecked: only Windows' own check decides what's trusted
                der = ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate(site, timeout=req.timeout or 30))
                fetched = _windows_check_chain(der)
            except (OSError, ValueError) as why:
                log.info("couldn't have Windows check %s's certificate: %s", site[0], why)
                raise e from None
            if not fetched:
                raise
            log.info("asked Windows about %s's certificate; trying again", site[0])
            # Read Windows' store again (Python 3.13 keeps one context from the start; older ones
            # make one per connection, and from here on reuse this one).
            self._context = ssl._create_default_https_context()
            return super().https_open(req)


_OPENER = urllib.request.build_opener(_HTTPSHandler)


def with_query(url: str, params: dict[str, Any] | None) -> str:
    if not params:
        return url
    return f"{url}?{urllib.parse.urlencode(params)}"


RATE_LIMIT_DELAYS = (5, 10, 20, 30)
RATE_LIMIT_RETRIES = len(RATE_LIMIT_DELAYS)
MAX_RATE_LIMIT_DELAY = 60


def _retry_after(e: urllib.error.HTTPError) -> float | None:
    try:
        value = float((e.headers or {}).get("Retry-After", ""))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


class HttpClient:
    """GET/POST JSON and verified downloads, with retries and a short-lived GET cache.

    The cache lets one update check ask about many Minecraft versions without
    re-fetching the same data; it expires so a long-running daemon sees new releases.
    """

    def __init__(self, retries: int = 3, timeout: float = 30.0, cache_ttl: float = 300.0,
                 rate_limit_retries: int = RATE_LIMIT_RETRIES):
        self.retries = retries
        self.rate_limit_retries = rate_limit_retries
        self.timeout = timeout
        self.cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, Any]] = {}
        self._pins: dict[str, urllib.request.OpenerDirector] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    def pin(self, netloc: str, fp: str) -> None:
        """Only talk to ``netloc`` (host:port) over HTTPS, and only if it presents the certificate
        with this fingerprint (a friend's craft-conductor and the server it was invited to)."""
        self._pins[netloc.lower()] = _pinned_opener(fp)

    def _open(self, req: urllib.request.Request):
        last: Exception | None = None
        attempt = limited = 0
        while attempt < self.retries:
            try:
                u = urllib.parse.urlsplit(req.full_url)
                pinned = self._pins.get(u.netloc.lower())
                if pinned is None:
                    return _OPENER.open(req, timeout=self.timeout)
                if u.scheme != "https":
                    raise HttpError(req.full_url, None, "that server must be reached over HTTPS")
                return pinned.open(req, timeout=self.timeout)
            except urllib.error.HTTPError as e:
                # 4xx (other than rate limiting and timeouts) will not succeed on retry.
                if e.code not in (408, 429) and e.code < 500:
                    raise HttpError(req.full_url, e.code, f"HTTP {e.code}") from e
                last = e
                if e.code == 429 and limited < self.rate_limit_retries:
                    # Rate limited (Mojang's lookup API does this readily): wait as asked, or long
                    # enough for the limit to reset, without using up the normal retries.
                    delay = min(_retry_after(e) or RATE_LIMIT_DELAYS[limited], MAX_RATE_LIMIT_DELAY)
                    limited += 1
                    log.info("%s is busy (rate limited); trying again in %ss", req.host, delay)
                    time.sleep(delay)
                    continue
            except (urllib.error.URLError, TimeoutError, ConnectionError, HTTPException) as e:  # (the last: no web answer at all)
                if isinstance(getattr(e, "reason", e), PinMismatch):  # never retried or ignored
                    raise HttpError(req.full_url, None, "the server's security certificate doesn't match the "
                                                        "invite, so Craft Conductor didn't connect. Ask for a new invite; if "
                                                        "you get the same error, someone may be interfering") from e
                last = e
            delay = 2**attempt
            attempt += 1
            if attempt < self.retries:
                log.debug("request to %s failed (%s); retrying in %ss", req.full_url, last, delay)
                time.sleep(delay)
        status = last.code if isinstance(last, urllib.error.HTTPError) else None
        raise HttpError(req.full_url, status, f"request failed: {last}")

    def get_json(self, url: str, params: dict[str, Any] | None = None,
                 headers: dict[str, str] | None = None, cache: bool = True) -> Any:
        """GET JSON. Answers are reused for a few minutes unless ``cache`` is False (use that
        when the answer depends on who asks, e.g. a token in ``headers``)."""
        full = with_query(url, params)
        hit = self._cache.get(full) if cache else None
        if hit and time.monotonic() - hit[0] < self.cache_ttl:
            return hit[1]
        req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                                    **(headers or {})})
        for attempt in range(self.retries):
            try:
                with self._open(req) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except (HTTPException, OSError, ValueError) as e:  # the answer stopped part way
                if attempt + 1 >= self.retries:
                    raise _cut_off(full, e) from e
                time.sleep(2**attempt)
        if cache:
            self._cache[full] = (time.monotonic(), data)
        return data

    def get_text(self, url: str, headers: dict[str, str] | None = None, limit: int = 1 << 20) -> str:
        """GET a text page (at most ``limit`` bytes), e.g. a plugin's description."""
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        try:
            with self._open(req) as resp:
                return resp.read(limit).decode("utf-8", "replace")
        except (HTTPException, OSError) as e:
            raise _cut_off(url, e) from e

    def post_json(self, url: str, body: Any, headers: dict[str, str] | None = None) -> Any:
        return self.send_json("POST", url, body, headers)

    def patch_json(self, url: str, body: Any, headers: dict[str, str] | None = None) -> Any:
        return self.send_json("PATCH", url, body, headers)

    def send_json(self, method: str, url: str, body: Any, headers: dict[str, str] | None = None) -> Any:
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), method=method,
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/json",
                     "Accept": "application/json", **(headers or {})})
        try:
            with self._open(req) as resp:
                data = resp.read()
                return json.loads(data.decode("utf-8")) if data.strip() else None  # (204 No Content)
        except (HTTPException, OSError, ValueError) as e:  # (not asked again: what was sent may have been done)
            raise _cut_off(url, e) from e

    def get_range(self, url: str, start: int, length: int, headers: dict[str, str] | None = None) -> tuple[bytes, int]:
        """``length`` bytes of a file from ``start`` (a negative ``start``: the last ``length`` bytes),
        and the file's whole size. Raises HttpError when the server sends the whole file instead."""
        spec = f"-{length}" if start < 0 else f"{start}-{start + length - 1}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": f"bytes={spec}", **(headers or {})})
        with self._open(req) as resp:
            total = re.fullmatch(r"bytes \d+-\d+/(\d+)", str((getattr(resp, "headers", None) or {}).get("Content-Range") or ""))
            if getattr(resp, "status", 206) != 206 or not total:
                raise HttpError(url, None, "that server doesn't give parts of a file")
            return resp.read(length), int(total.group(1))

    def final_url(self, url: str, headers: dict[str, str] | None = None) -> str:
        """Where ``url`` ends up after its redirects (asked with HEAD: nothing is downloaded)."""
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT, **(headers or {})})
        with self._open(req) as resp:
            return resp.geturl() or url

    def download(self, url: str, dest: Path, sha1: str | None = None, sha512: str | None = None,
                 headers: dict[str, str] | None = None, sha256: str | None = None,
                 max_bytes: int | None = None, progress=None) -> Path:
        """Download to ``dest`` atomically, verifying hashes when given. With ``max_bytes``, a
        bigger download is refused as it arrives (it can't fill the disk before the hash is checked).
        ``progress(bytes so far, bytes announced or None)`` is called as it arrives."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".part-")
        out = os.fdopen(fd, "wb")  # owned from here, so it's always closed (Windows can't delete an open file)
        try:
            with out:
                tries = max(1, self.retries)
                for attempt in range(tries):
                    try:
                        self._receive(req, out, sha1, sha256, sha512, max_bytes, progress)
                        break
                    except CutOff as e:
                        if attempt + 1 >= tries:
                            raise
                        log.info("a download from %s was cut off (%s); trying again", req.host, e.reason)
                        time.sleep(2**attempt)
                        out.seek(0)
                        out.truncate()
                    except HashMismatch as e:
                        e.add_note(url)  # (the message has the file's name; as for HttpError.full)
                        raise
            _replace(tmp, dest)
        except BaseException:
            out.close()
            try:
                Path(tmp).unlink(missing_ok=True)
            except OSError:
                pass  # tidying up mustn't hide why the download failed
            raise
        return dest

    def _receive(self, req: urllib.request.Request, out, sha1: str | None, sha256: str | None, sha512: str | None,
                 max_bytes: int | None, progress) -> None:
        """One try of a download, into ``out``. Raises CutOff when less (or more) came than the site announced:
        a loader's installer has no checksum that would tell (#752)."""
        url = req.full_url
        name = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]) or req.host
        h1, h256, h512 = hashlib.sha1(), hashlib.sha256(), hashlib.sha512()
        with self._open(req) as resp:
            got, announced = 0, _announced(resp)
            if max_bytes is not None and announced > max_bytes:
                raise TooBig(f"{name} is bigger than expected ({announced} bytes)")
            while True:
                try:
                    chunk = resp.read(1 << 16)
                except (HTTPException, OSError) as e:
                    raise CutOff(url, None, f"{got} bytes came, then: {e or type(e).__name__}") from e
                if not chunk:
                    break
                got += len(chunk)
                if progress is not None:
                    progress(got, announced or None)
                if max_bytes is not None and got > max_bytes:
                    raise TooBig(f"{name} is bigger than expected")
                h1.update(chunk)
                h256.update(chunk)
                h512.update(chunk)
                out.write(chunk)
        given = [(h.hexdigest(), sha.lower()) for h, sha in ((h1, sha1), (h256, sha256), (h512, sha512)) if sha]
        if given and all(has == sha for has, sha in given):
            return  # (the file it should be, whatever length the site gave)
        if announced and got != announced:
            raise CutOff(url, None, f"{got} of {announced} bytes")
        if sha1 and h1.hexdigest() != sha1.lower():
            raise HashMismatch(f"sha1 mismatch for {name}: expected {sha1}, got {h1.hexdigest()}")
        if sha256 and h256.hexdigest() != sha256.lower():
            raise HashMismatch(f"sha256 mismatch for {name}")
        if sha512 and h512.hexdigest() != sha512.lower():
            raise HashMismatch(f"sha512 mismatch for {name}")


def _announced(resp) -> int:
    """How many bytes the site said it sends (0: it didn't)."""
    headers = getattr(resp, "headers", None) or {}
    if headers.get("Transfer-Encoding"):  # (sent in pieces, whose end is marked: a length beside it means nothing)
        return 0
    try:
        return int(headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        return 0


def _replace(src: str, dest: Path, tries: int = 8) -> None:
    """Move a finished download into place. On Windows, antivirus often holds a new file
    open for a moment to scan it ("used by another process"), so wait a little and retry."""
    for attempt in range(tries):
        try:
            os.replace(src, dest)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.25 * (attempt + 1))


def sha1_file(path: Path) -> str:
    return _hash_file(path, hashlib.sha1())


def sha256_file(path: Path) -> str:
    return _hash_file(path, hashlib.sha256())


def _hash_file(path: Path, h) -> str:
    with open(path, "rb") as f:
        while chunk := f.read(1 << 16):
            h.update(chunk)
    return h.hexdigest()
