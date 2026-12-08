"""The control panel's code, for tests that look through it (CL-003 of the Dec 2026 audit).

Tests read the panel's scripts through here, never ``app.js`` by name: when app.js is split into
more files (app-*.js, loaded by index.html before it), a test that read only app.js would go on
passing while checking a fraction of the code (``no confirm(``), or fail to find what moved.

- ``panel_scripts()``: the scripts index.html loads, in its order (app.js last);
- ``panel_js()``: their text, as one;
- ``webui_sources()``: every page and script in webui/ (the panel, the invite page and the scripts
  they share), name -> text.
"""
from __future__ import annotations

import re
from pathlib import Path

WEBUI = Path(__file__).resolve().parents[1] / "src" / "craft_conductor" / "webui"
_SCRIPT = re.compile(r'<script src="/?([\w.-]+\.js)"></script>')


def panel_scripts(webui: Path = WEBUI) -> list[Path]:
    """The control panel's own scripts, as index.html loads them."""
    names = _SCRIPT.findall((webui / "index.html").read_text(encoding="utf-8"))
    assert names and names[-1] == "app.js", f"index.html's scripts aren't where expected: {names!r}"
    return [webui / n for n in names]


def panel_js(webui: Path = WEBUI) -> str:
    """The control panel's code: all its scripts, in the order the page loads them."""
    return "\n".join(p.read_text(encoding="utf-8") for p in panel_scripts(webui))


def webui_sources(webui: Path = WEBUI) -> dict[str, str]:
    """Every page and script in webui/: name -> text."""
    return {p.name: p.read_text(encoding="utf-8") for p in sorted([*webui.glob("*.js"), *webui.glob("*.html")])}
