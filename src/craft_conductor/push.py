"""Phone notifications (the installed app): Web Push to the phones and computers that asked for it.

A device turns notifications on in the app; its browser gives an address at its push service (Google,
Apple, Mozilla or Microsoft) and two keys. Every message Craft Conductor would post to Discord (a
crash, a friend asking to join, an update held back, lag...) is then encrypted for each device and
handed to its push service, which delivers it even when the app is closed.

Kept in ``<hub state>/push.json`` (readable by its owner only): this computer's VAPID key, the
subscriptions, and a short list of devices that aren't on any more (``past``, their addresses as hashes): what each had
chosen, whether its push service said the address is gone for good (a browser can hand such an address in again, and
must make a new one, #581), and whether it was turned off or removed (it doesn't come back by itself, #605). Only the
push services' own addresses are accepted, so a subscription can't make Craft Conductor send requests anywhere else.
"""

from __future__ import annotations

import hashlib
import json
import logging
import queue
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from . import __version__, private, webpush

log = logging.getLogger(__name__)

FILE = "push.json"
MAX_SUBSCRIPTIONS = 20         # the owner's devices
PERSON_SUBSCRIPTIONS = 5       # each invited person's (their own: they can't fill the owner's)
PAST_KEPT = 20                 # devices that aren't on any more, remembered for each person
SUBJECT = "https://github.com/silverWRX03/craft-conductor"
BODY_CHARS = 300         # of a message, on the phone
NEW_ADDRESS = 30         # seconds in which an address is new, and its push service may not know it yet (#867)
NEW_WAITS = (1, 2, 3)    # ... seconds until it's asked again (Google's knew each one after 4)
TTL = 24 * 3600          # a phone that's off gets it when it's back on, within a day
PUSH_HOSTS = re.compile(
    r"(fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|"
    r"push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9-]+\.push\.apple\.com|"
    r"[a-z0-9-]+\.notify\.windows\.com)")


# What each device can choose to hear about (Craft Conductor settings → Phone app); all but
# "status" (the server started or stopped) are on for a new device.
KINDS = {
    "crash": "A server crashed, stopped unexpectedly or wouldn't start",
    "join": "A friend asks to join, or was let in",
    "updates": "Updates: available, installed, held back or waiting on mods",
    "lag": "The server keeps lagging",
    "backups": "A backup doesn't look right",
    "tunnel": "A tunnel stopped or works again (playit.gg, or Cloudflare's for the control panel)",
    "computer": "This computer: low disk space, a busy CPU, low memory",
    "status": "A server started",
    "other": "Everything else",
}
DEFAULT_KINDS = [k for k in KINDS if k != "status"]
_KIND_WORDS = [  # (the first that matches; checked against the message in lower case)
    ("crash", ("crashed", "stopped unexpectedly", "didn't start", "did not finish starting", "failed")),
    ("join", ("asks to join", "was let in")),
    ("lag", ("falling behind", "lagging", "lag")),
    ("backups", ("backup",)),
    ("tunnel", ("tunnel",)),
    ("updates", ("update", "is out", "held back", "is available", "rolled back")),
    ("status", ("server is up",)),
]


def kind_of(message: str) -> str:
    """Which kind of notification a server's message is (see KINDS)."""
    text = message.lower()
    for kind, words in _KIND_WORDS:
        if any(w in text for w in words):
            return kind
    return "other"


class PushError(ValueError):
    pass


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # (a push service answers; it never sends the message anywhere else)


_OPENER = urllib.request.build_opener(_NoRedirects)


def allowed_endpoint(endpoint: str) -> bool:
    if len(endpoint) > 1000:
        return False
    try:
        u = urlparse(endpoint)
        port = u.port
    except ValueError:  # (no address at all, like "https://[")
        return False
    return u.scheme == "https" and port in (None, 443) and bool(u.hostname) and bool(PUSH_HOSTS.fullmatch(u.hostname.lower()))


def _hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8", "replace")).hexdigest()


class Push:
    def __init__(self, state_dir: Path):
        self.path = state_dir / FILE
        self.lock = threading.Lock()
        self.queue: queue.Queue = queue.Queue(maxsize=200)
        self.thread: threading.Thread | None = None
        self.sent = 0
        self.last_error = ""
        # Whether someone ("user:<id>") may hear about a server (set by the web UI from their grants).
        # The owner hears about everything; notifications that aren't about one server are the owner's.
        self.audience: Callable[[str, str], bool] | None = None
        # What someone other than the owner reads of a server's message (None: it isn't sent to them).
        self.words: Callable[[str, str, str], str | None] | None = None
        # The paired phones (their ids) that are still signed in (set by the web UI).
        self.phones: Callable[[], list[str]] | None = None
        # Signs out whoever is still to be signed out (set by the web UI): before each message is sent.
        self.catch_up: Callable[[], None] | None = None

    # --------------------------------------------------------------- the file
    def _load(self) -> dict:
        try:  # (no file: none yet; one that can't be read just now is an error, never "none": a new key and
            data = private.read_json(self.path)  # no devices would be written over it, see users.py)
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            return {}
        subs = data.get("subscriptions")  # (a list of devices, unless damaged)
        if "subscriptions" in data:
            subs = subs if isinstance(subs, list) else []
            data["subscriptions"] = [x for x in subs if isinstance(x, dict)
                                     and all(isinstance(x.get(k), str) for k in ("id", "endpoint", "name"))]
        if "past" in data:
            past = data["past"] if isinstance(data["past"], list) else []
            data["past"] = [p for p in past if isinstance(p, dict) and isinstance(p.get("kinds"), list)
                            and all(isinstance(p.get(k), str) for k in ("hash", "who"))]
        return data

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        private.write_text(self.path, json.dumps(data, indent=1))  # (the private key)

    def _key(self, data: dict) -> int:
        if not data.get("vapid"):
            data["vapid"] = hex(webpush.new_private())
            self._save(data)
        return int(data["vapid"], 16)

    def public_key(self) -> str:
        """What a browser subscribes with (applicationServerKey)."""
        with self.lock:
            data = self._load()
            return webpush.b64u(webpush.public_bytes(webpush.public_of(self._key(data))))

    # -------------------------------------------------------- subscriptions
    def subscriptions(self, who: str | None = None) -> list[dict]:
        """The devices getting notifications: everyone's, or one person's ("owner", "user:<id>").
        Ones turned on before notifications belonged to someone have ``who`` None and get nothing."""
        with self.lock:
            return [{**{k: s[k] for k in ("id", "name", "created", "service")}, "kinds": s.get("kinds", DEFAULT_KINDS),
                     "who": s.get("who")}
                    for s in self._load().get("subscriptions", []) if who is None or s.get("who") == who]

    @staticmethod
    def _mine(s: dict, endpoint: str, who: str | None) -> bool:
        return s["endpoint"] == endpoint and (who is None or s.get("who") == who)

    def kinds_for(self, endpoint: str, who: str | None = None) -> list[str] | None:
        with self.lock:
            sub = next((s for s in self._load().get("subscriptions", []) if self._mine(s, endpoint, who)), None)
        return sub.get("kinds", DEFAULT_KINDS) if sub else None

    def who_of(self, endpoint: str) -> str | None:
        """Whose device this push address is ("owner", "user:<id>"; None when it isn't one here)."""
        with self.lock:
            sub = next((s for s in self._load().get("subscriptions", []) if s["endpoint"] == endpoint), None)
        return sub.get("who") if sub else None

    def on_phone(self, endpoint: str, who: str, device: str) -> None:
        """Remember which paired phone this person's device is now ("": none, they signed in with a password)."""
        with self.lock:
            data = self._load()
            sub = next((s for s in data.get("subscriptions", []) if self._mine(s, endpoint, who)), None)
            if sub is not None and sub.get("device") != device:
                sub["device"] = device
                self._save(data)

    def set_kinds(self, endpoint: str, kinds: list, who: str | None = None) -> list[str]:
        """What this device wants to hear about (its own push address names it)."""
        chosen = [k for k in KINDS if k in {str(x) for x in kinds or []}]
        with self.lock:
            data = self._load()
            sub = next((s for s in data.get("subscriptions", []) if self._mine(s, endpoint, who)), None)
            if sub is None:
                raise PushError("this device doesn't have notifications on")
            sub["kinds"] = chosen
            self._save(data)
        return chosen

    @staticmethod
    def _remember(data: dict, digest: str, who: str | None, kinds: list, gone: bool = False, off: bool = False) -> None:
        """A device that isn't on any more (its address as a hash): what this person had chosen on it, and why it isn't."""
        who = who or "owner"
        past = [p for p in data.get("past", []) if (p["hash"], p["who"]) != (digest, who)]
        if gone or off or kinds != DEFAULT_KINDS:
            theirs = [p for p in past if p["who"] == who]
            if len(theirs) >= PAST_KEPT:
                past.remove(theirs[0])  # (the oldest)
            past.append({"hash": digest, "who": who, "kinds": kinds, **({"gone": True} if gone else {}), **({"off": True} if off else {})})
        data["past"] = past

    def subscribe(self, endpoint: str, p256dh: str, auth: str, name: str, who: str = "owner", auto: bool = False,
                  was: object = None, device: str = "") -> dict:
        """Turn notifications on for a device, with what this person had chosen there before. ``auto``: the page
        does it by itself, nobody pressed the button. ``was``: the address this device had before this one.
        ``device``: the paired phone it is (its id), so that signing that phone out ends its notifications too.
        ``{"gone": True}``: its push service said this address is gone for good, so the page makes a new one (#581).
        ``{"off": True}``: it was turned off or removed, and only comes back when someone asks for it (#605)."""
        if not isinstance(endpoint, str) or not allowed_endpoint(endpoint):
            raise PushError("that isn't a push service Craft Conductor knows (Google, Apple, Mozilla or Microsoft)")
        try:
            webpush.point_from(webpush.unb64u(str(p256dh)))
            if len(webpush.unb64u(str(auth))) != 16:
                raise ValueError
        except (ValueError, TypeError):
            raise PushError("the browser's notification keys aren't right; try turning notifications on again") from None
        name = re.sub(r"[^\w .,'()-]", "", str(name or ""))[:40].strip() or "A device"
        was = was if isinstance(was, str) and was != endpoint and allowed_endpoint(was) else None
        digest, old = _hash(endpoint), _hash(was) if was else None
        with self.lock:
            data = self._load()
            past, subs = data.get("past", []), data.get("subscriptions", [])
            if any(p["hash"] == digest and p.get("gone") for p in past):
                log.info("the push address of %s is gone for good; its browser has to make a new one", name)
                return {"gone": True}
            # What's remembered about this device goes along to its new address, one thing for each person: what this
            # address says itself (it's the newer), else what the one before it says (that one stays on the list when it's
            # gone for good). Once someone turns notifications on there, it isn't off any more for anyone.
            known = {p["who"]: p for p in past if p["hash"] == old} | {p["who"]: p for p in past if p["hash"] == digest}
            data["past"] = [p for p in past if p["hash"] not in (digest, old) or p.get("gone")]
            for person, p in known.items():
                self._remember(data, digest, person, p["kinds"], off=auto and p.get("off") is True)
            before = next((s for s in subs if s["endpoint"] == endpoint), None)
            if before and (before.get("who") or who) != who:  # (someone else's until now: their choices stay theirs)
                self._remember(data, digest, before["who"], before.get("kinds", DEFAULT_KINDS))
            # For this person: the device as it's on now; else what's remembered; else the address before, still on here
            # (turning it off there didn't reach Craft Conductor): this one takes its place.
            left = next((s for s in subs if s["endpoint"] == was and s.get("who") == who), None) if was else None
            subs = [s for s in subs if s["endpoint"] != endpoint and s is not left]
            mine = before if before and (before.get("who") or who) == who else \
                next((p for p in data["past"] if (p["hash"], p["who"]) == (digest, who)), None) or left or {}
            if mine.get("off"):
                if before or old:
                    data["subscriptions"] = subs
                    self._save(data)
                return {"off": True}
            self._key(data)
            limit = MAX_SUBSCRIPTIONS if who == "owner" else PERSON_SUBSCRIPTIONS
            if sum((s.get("who") or "owner") == who for s in subs) >= limit:
                raise PushError(f"up to {limit} devices can get notifications; turn one off first")
            sub = {"id": secrets.token_hex(6), "endpoint": endpoint, "p256dh": p256dh, "auth": auth, "name": name,
                   "created": time.time(), "service": urlparse(endpoint).hostname,
                   "kinds": mine.get("kinds", DEFAULT_KINDS), "who": who, "device": device}
            data["subscriptions"] = subs + [sub]
            data["past"] = [p for p in data["past"] if (p["hash"], p["who"]) != (digest, who)]
            self._save(data)
        log.info("phone notifications turned on for %s", name)
        return {k: sub[k] for k in ("id", "name", "created", "service", "kinds")}

    def unsubscribe(self, endpoint: str | None = None, sub_id: str | None = None, who: str | None = None,
                    off: bool = False, device: str = "") -> int:
        """Stop notifications for a device (by its push address or id), all of one person's (only ``who``), or a
        paired phone's (only ``device``, its id); with ``who`` and an address or id, only if it's theirs. ``off``:
        turned off or removed, so it doesn't come back by itself (#605); not when someone signs out there."""
        if device:
            return self._end(lambda s: s.get("device") == device)
        if endpoint is None and sub_id is None:
            return self._end(lambda s: who is not None and s.get("who") == who, off)
        return self._end(lambda s: (s["endpoint"] == endpoint or s["id"] == sub_id) and (who is None or s.get("who") == who), off)

    def _end(self, which: Callable[[dict], bool], off: bool = False) -> int:
        with self.lock:
            data = self._load()
            subs = data.get("subscriptions", [])
            ended = [s for s in subs if which(s)]
            if ended:
                for s in ended:
                    self._remember(data, _hash(s["endpoint"]), s.get("who"), s.get("kinds", DEFAULT_KINDS), off=off)
                data["subscriptions"] = [s for s in subs if s not in ended]
                self._save(data)
            return len(ended)

    def phones_signed_out(self, phones: list[dict]) -> int:
        """These paired phones were signed out: their notifications end. So does an older entry of the same person that
        doesn't say whether it's on a phone; a device that's still signed in turns itself on again when it's opened."""
        ids, people = [d["id"] for d in phones], [f"user:{d['user_id']}" for d in phones]
        return self._end(lambda s: s["device"] in ids if "device" in s else s.get("who") in people)

    def everyone_signed_out(self) -> int:
        """Everyone was signed out: no device is on until its person signs in there again."""
        return self._end(lambda s: True)

    def forget_person(self, who: str) -> None:
        """Someone was removed from Craft Conductor: nothing about their devices is kept."""
        with self.lock:
            data = self._load()
            data["past"] = [p for p in data.get("past", []) if p["who"] != who]
            data["subscriptions"] = [s for s in data.get("subscriptions", []) if s.get("who") != who]
            self._save(data)

    def _forget_gone(self, devices: list[dict]) -> None:
        """Their push service said these addresses are gone for good: forget the devices, and remember that."""
        with self.lock:
            data = self._load()
            subs = data.get("subscriptions", [])
            for device in devices:
                s = next((s for s in subs if s["endpoint"] == device["endpoint"]), device)  # (as it is now)
                who, digest = s.get("who") or "owner", _hash(s["endpoint"])
                off = any(p.get("off") for p in data.get("past", []) if (p["hash"], p["who"]) == (digest, who))  # (removed meanwhile)
                self._remember(data, digest, who, s.get("kinds", DEFAULT_KINDS), gone=True, off=off)
            dead = {d["endpoint"] for d in devices}
            data["subscriptions"] = [s for s in subs if s["endpoint"] not in dead]
            self._save(data)

    # ---------------------------------------------------------------- sending
    def notify(self, title: str, body: str, url: str = "/", tag: str = "", kind: str | None = None,
               sid: str | None = None) -> None:
        """Queue a notification for every device that wants this kind and may hear about server
        ``sid`` (sent in the background: never slows anything)."""
        if not self.path.exists():
            return  # nobody asked for notifications yet
        try:
            self.queue.put_nowait({"title": title[:80], "body": body, "url": url, "tag": tag[:60],
                                   "kind": kind if kind in KINDS else kind_of(body), "sid": sid})
        except queue.Full:
            log.warning("too many phone notifications waiting; dropping one")
            return
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._worker, daemon=True, name="push")
            self.thread.start()

    def _worker(self) -> None:
        while True:
            try:
                message = self.queue.get(timeout=30)
            except queue.Empty:
                return
            try:
                self.send_now(message)
            except OSError as e:  # (the file couldn't be read just now: this one isn't sent)
                log.warning("couldn't send a phone notification: %s", e)

    def send_now(self, message: dict, only: str | None = None) -> list[dict]:
        """Send to every device (or the one with id ``only``); forget devices whose push service says
        they're gone. The results, for the test button."""
        if self.catch_up is not None:
            self.catch_up()
        with self.lock:
            data = self._load()
            key = self._key(data) if data.get("subscriptions") else None
            subs = [s for s in data.get("subscriptions", []) if only is None or s["id"] == only]
        # (a paired phone's sign-in also ends by itself, after webauth.DEVICE_DAYS)
        on_phones = [s for s in subs if s.get("device")] if only is None and self.phones is not None else []
        if on_phones:
            try:
                paired = self.phones()
            except OSError as e:  # (can't tell just now: those phones miss this one message)
                log.warning("couldn't read the list of paired phones, so they don't get this notification: %s", e)
                subs = [s for s in subs if s not in on_phones]
            else:
                ended = [s for s in on_phones if s["device"] not in paired]
                if ended:
                    self._end(lambda s: s in ended)
                    subs = [s for s in subs if s not in ended]
        kind, sid = message.get("kind"), message.get("sid")
        if only is None and kind:  # (a test goes to its device whatever it chose)
            subs = [s for s in subs if kind in s.get("kinds", DEFAULT_KINDS)]
        if only is None:  # (whose device: the owner hears everything, others only about their servers)
            subs = [s for s in subs if s.get("who") == "owner" or (
                s.get("who") and sid and self.audience is not None and self.audience(s["who"], sid))]
        message = {k: v for k, v in message.items() if k not in ("kind", "sid")}
        body = str(message.get("body", ""))
        if sid:
            message["sid"] = sid  # (the page's bell shows which server it was about)
        results, gone = [], []
        for s in subs:
            # Whose device it is: the page keeps a push for its bell only when that person is signed in there
            # (someone else signing in on the same browser doesn't see it). Encrypted for this device alone.
            text = body if only or s.get("who") == "owner" or self.words is None else self.words(s["who"], sid, body)
            if text is None:
                continue
            # (cut only now: a piece of an address or folder wouldn't be known as one)
            payload = json.dumps({**message, "body": text[:BODY_CHARS], "who": s.get("who") or ""}, separators=(",", ":")).encode()
            try:
                status = self._post(key, s, payload, message.get("tag") or "")
                for wait in NEW_WAITS if time.time() - s["created"] < NEW_ADDRESS else ():
                    if status not in (404, 410) or not self._still_on(s):
                        break
                    time.sleep(wait)
                    status = self._post(key, s, payload, message.get("tag") or "")
            except (OSError, ValueError) as e:
                status, err = None, str(e)
            else:
                err = ""
            if status in (404, 410):
                gone.append(s)
            ok = status is not None and 200 <= status < 300
            if ok:
                self.sent += 1
            else:
                self.last_error = err or f"HTTP {status}"
                log.warning("phone notification to %s failed: %s", s["name"], self.last_error)
            results.append({"id": s["id"], "name": s["name"], "ok": ok, "status": status, "error": err})
        if gone:
            self._forget_gone(gone)
        return results

    def _still_on(self, sub: dict) -> bool:
        with self.lock:
            return any(s["endpoint"] == sub["endpoint"] for s in self._load().get("subscriptions", []))

    def _post(self, key: int, sub: dict, payload: bytes, tag: str) -> int:
        if not allowed_endpoint(sub["endpoint"]):
            raise ValueError("not a push service")
        body = webpush.encrypt(payload, webpush.unb64u(sub["p256dh"]), webpush.unb64u(sub["auth"]))
        headers = {"TTL": str(TTL), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                   "Urgency": "normal", "Authorization": webpush.vapid_header(key, sub["endpoint"], SUBJECT),
                   "User-Agent": f"CraftConductor/{__version__}"}
        if tag and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", tag):
            headers["Topic"] = tag  # (a newer one replaces an older one still waiting)
        req = urllib.request.Request(sub["endpoint"], data=body, headers=headers, method="POST")
        try:
            with _OPENER.open(req, timeout=15) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
