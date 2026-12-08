"""Tests look through the control panel's code via webui_sources.py, never app.js by name (CL-003):
after app.js is split into more files, a test reading app.js alone would check only part of it."""
import re
import sys
from pathlib import Path

from webui_sources import WEBUI, panel_js, panel_scripts, webui_sources

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_demo_contract as contract  # noqa: E402
sys.path.pop(0)


def split_panel(tmp_path: Path) -> Path:
    """A panel split the agreed way: classic scripts, app.js last."""
    (tmp_path / "index.html").write_text('<script src="/i18n.js"></script>\n<script src="/app-mods.js"></script>\n'
                                         '<script src="/app.js"></script>\n', encoding="utf-8")
    (tmp_path / "i18n.js").write_text('"use strict";\n', encoding="utf-8")
    (tmp_path / "app-mods.js").write_text('"use strict";\nconst MODS = api("/api/mods/moved");\n', encoding="utf-8")
    (tmp_path / "app.js").write_text('"use strict";\nboot();\n', encoding="utf-8")
    return tmp_path


def test_a_split_panel_is_read_whole(tmp_path):
    webui = split_panel(tmp_path)
    assert [p.name for p in panel_scripts(webui)] == ["i18n.js", "app-mods.js", "app.js"]
    assert "/api/mods/moved" in panel_js(webui) and "boot();" in panel_js(webui)
    assert set(webui_sources(webui)) == {"index.html", "i18n.js", "app-mods.js", "app.js"}
    # (the demo's check reads what index.html loads, and app.js alone for a release without it)
    assert "/api/mods/moved" in contract.app_paths(contract.panel_text(webui / "app.js"))
    (webui / "index.html").unlink()
    assert contract.panel_text(webui / "app.js") == '"use strict";\nboot();\n'


def test_the_panel_loads_every_script_of_its_own():
    """A script of the panel's own (app-*.js) that index.html doesn't load would be code no test reads."""
    loaded = {p.name for p in panel_scripts()}
    assert "app.js" in loaded
    others = {"join.js", "sw.js"}  # (the invite page's, and the installed app's service worker)
    assert {p.name for p in WEBUI.glob("*.js")} - loaded <= others


def test_no_test_reads_app_js_by_name():
    # ((WEBUI / "app.js").read_text, a path ending /app.js", or "app.js" in a list of files read)
    reads = re.compile(r'/ "app\.js"|/app\.js"\)\.read_text|[(\[]"app\.js", ')
    found = [f"{p.name}:{n}" for p in sorted(ROOT.joinpath("tests").glob("*.py")) if p.name != Path(__file__).name
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if reads.search(line)]
    assert not found, "read the panel's code with webui_sources.panel_js(), not app.js alone: " + ", ".join(found)


def test_every_panel_script_is_served_and_strict():
    """Each of the panel's scripts is one the control panel serves (a missing one: a blank page), and
    each says "use strict" (the release smoke tests check app.js for it; the others are the same code)."""
    from craft_conductor import web
    for p in panel_scripts():
        assert web.STATIC.get(f"/{p.name}", (None,))[0] == p.name, f"{p.name} isn't served"
        assert p.read_text(encoding="utf-8").startswith('"use strict";'), p.name
