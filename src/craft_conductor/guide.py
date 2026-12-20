"""The first-time guide (roadmap 43): someone running a Minecraft server for the first time is walked
through the normal pages, not a separate wizard. The New server page shows one section at a time
(Next, Back, Edit; Show all options turns the guide off), and once the server is made, its Friends
page points out how friends outside get in, where the invite is, and Help (or F1) for the page on show
(each hint until Got it).

It shows by itself the first time Craft Conductor is used (dismissing it is fine), and starts again
from Help or the Servers page. Its state is kept in the hub's file under ``"guide"``:
``{"asked", "active", "made", "hints": [...]}``.
"""

from __future__ import annotations

HINTS = ("network", "invite", "help")  # the Friends page's hints: how friends outside join, the invite link, Help (F1)


def _state(saved) -> dict:
    saved = saved if isinstance(saved, dict) else {}
    hints = saved.get("hints")
    return {"asked": bool(saved.get("asked")), "active": bool(saved.get("active")), "made": bool(saved.get("made")),
            "hints": [x for x in hints if isinstance(x, str) and x in HINTS] if isinstance(hints, list) else []}


def state(hub) -> dict:
    return _state(hub._hub_file().get("guide"))


def save(hub, change) -> dict:
    """Change the guide's state (a dict of changes, or a function of the state giving them), read and written
    as one step: two Got it's at once each keep their hint, not the later one's list without the other (#544)."""
    def edit(data: dict) -> dict:
        g = _state(data.get("guide"))
        g.update(change(g) if callable(change) else change)
        data["guide"] = g
        return g
    return hub._update_hub_file(edit)


def act(hub, action: str, hint: str = "") -> dict:
    """``start`` (from the beginning), ``skip`` or ``stop``, ``made`` (the guided server was created:
    the Friends page's hints next), ``hint`` (one hint seen; the guide ends after the last)."""
    if action == "start":
        return save(hub, {"asked": True, "active": True, "made": False, "hints": []})
    if action in ("skip", "stop"):
        return save(hub, {"asked": True, "active": False})
    if action == "made":
        return save(hub, {"made": True})
    if action == "hint" and hint in HINTS:
        def seen(g: dict) -> dict:
            hints = sorted(set(g["hints"]) | {hint})
            return {"hints": hints, "active": g["active"] and not set(HINTS) <= set(hints)}
        return save(hub, seen)
    raise ValueError("start, skip, stop, made, or a hint seen")
