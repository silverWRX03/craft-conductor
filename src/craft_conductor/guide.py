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


def state(hub) -> dict:
    saved = hub._hub_file().get("guide")
    saved = saved if isinstance(saved, dict) else {}
    hints = saved.get("hints")
    return {"asked": bool(saved.get("asked")), "active": bool(saved.get("active")), "made": bool(saved.get("made")),
            "hints": [x for x in hints if isinstance(x, str) and x in HINTS] if isinstance(hints, list) else []}


def save(hub, **changes) -> dict:
    def change(data: dict) -> dict:
        g = data["guide"] = {**state(hub), **changes}
        return g
    return hub._update_hub_file(change)


def act(hub, action: str, hint: str = "") -> dict:
    """``start`` (from the beginning), ``skip`` or ``stop``, ``made`` (the guided server was created:
    the Friends page's hints next), ``hint`` (one hint seen; the guide ends after the last)."""
    g = state(hub)
    if action == "start":
        return save(hub, asked=True, active=True, made=False, hints=[])
    if action in ("skip", "stop"):
        return save(hub, asked=True, active=False)
    if action == "made":
        return save(hub, made=True)
    if action == "hint" and hint in HINTS:
        seen = sorted(set(g["hints"]) | {hint})
        return save(hub, hints=seen, active=g["active"] and not set(HINTS) <= set(seen))
    raise ValueError("start, skip, stop, made, or a hint seen")
