"""The help drawer (roadmap 33): Help, or F1, shows the manual's section for the page on show beside
it. The browser part drives it (ui_help_drawer.cjs); the checks here keep its page-to-section map and
its contents in step with manual.md."""

import os
import re
import subprocess
from pathlib import Path

import pytest
from webui_sources import panel_js, panel_scripts

WEBUI = Path(__file__).resolve().parent.parent / "src" / "craft_conductor" / "webui"


def manual_sections() -> list[str]:
    return re.findall(r"^## (.+)$", (WEBUI / "manual.md").read_text(encoding="utf-8"), flags=re.M)


def test_every_page_opens_a_section_the_manual_has():
    app = panel_js()
    pages = re.search(r"const HELP_PAGE_SECTIONS = \{(.*?)\};", app, flags=re.S).group(1)
    named = re.findall(r':\s*"([^"]+)"', pages)
    assert named and set(named) <= set(manual_sections())
    for view in re.findall(r'\["(\w+)", "[^"]+"\]', re.search(r"const SERVER_VIEWS = \[(.*?)\];", app, flags=re.S).group(1)):
        assert re.search(rf'\b{view}: "', pages), f"the {view} page has no help section"
    # The contents' groups name sections the manual has (a renamed heading would drop out of them).
    groups = re.search(r"const MANUAL_GROUPS = \[(.*?)\]\]\];", app, flags=re.S).group(1)
    assert set(re.findall(r'"([^"]+)"', groups)) - {"Start here", "Server pages", "Friends and phones",
                                                    "Craft Conductor and troubleshooting"} <= set(manual_sections())


def test_the_manual_names_buttons_the_app_has():
    """What the manual tells you to press, tick or choose is named as the app shows it: a renamed button
    leaves the manual pointing at nothing. (Bold text that isn't after one of these verbs is emphasis.)"""
    root = WEBUI.parent.parent.parent
    sources = [*panel_scripts(), WEBUI / "join.js", WEBUI / "pager.js", root / "site" / "join" / "join.js",
               root / "site" / "join" / "index.html", *sorted((WEBUI.parent).glob("*.py"))]
    app = "".join(f.read_text(encoding="utf-8") for f in sources).replace('\\"', '"')
    verbs = r"(?:press|click|tick|untick|choose|pick|switch on|switch off|select|open|turn on|turn off)"
    missing = []
    for name in re.findall(rf"\b{verbs} \*\*([^*]+)\*\*", (WEBUI / "manual.md").read_text(encoding="utf-8"), flags=re.I):
        for part in re.split(r"\s*→\s*", name):  # (a path: Craft Conductor settings → Folders)
            # "Use Minecraft …" is a button with a version in it: each piece around the … is there.
            pieces = [p.strip(" :.,") for p in part.split("…")]
            pieces = [p for p in pieces if len(p) >= 3]
            if not all(p in app or p.split(" (")[0] in app for p in pieces):
                missing.append(part)
    assert not missing, f"the manual names buttons the app doesn't have: {missing}"


def test_help_drawer_browser(hub_env):
    """Optional, like test_ui_browser.py: CRAFT_UI_NODE and CRAFT_UI_PLAYWRIGHT."""
    if not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")):
        pytest.skip("optional browser verification")
    hub, c = hub_env
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_help_drawer.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
