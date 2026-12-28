"""The one script that's in a page itself (index.html, join.html): it opens the page again when one of its files got lost (#811, #818)."""

from __future__ import annotations

import base64
import hashlib
from importlib import resources


def own_script(page: str) -> str:
    """``page``'s script, as its rules (Content-Security-Policy) name it: by what's in it, so no other one runs."""
    text = resources.files("craft_conductor").joinpath("webui", page).read_text(encoding="utf-8").replace("\r\n", "\n")
    script = text.split("<script>", 1)[1].split("</script>", 1)[0]
    return f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'"
