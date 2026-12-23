"""The friends' invite page on the website (site/join/): the app's Modern look, in a style file of its own.
How it looks in a real browser is checked in tests/ui_website.cjs."""

import re
from pathlib import Path

import pytest

from test_styles import contrast, css_rules

ROOT = Path(__file__).resolve().parents[1]
JOIN = ROOT / "site" / "join"
MODERN = ROOT / "src" / "craft_conductor" / "webui" / "craft-conductor-modern.css"
# (text, what it's on)
PAIRS = [("text", "bg"), ("text", "panel"), ("text", "panel-2"), ("text", "field-bg"), ("text", "hover-bg"), ("bright", "panel"),
         ("muted", "bg"), ("muted", "panel"), ("accent", "bg"), ("accent", "panel"), ("on-accent", "accent"),
         ("tonal-btn-fg", "tonal-btn-bg"), ("danger", "panel"), ("console-fg", "console-bg")]


def colours(body):
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})\s*;", body))


def themes():
    """(dark, light) of the page: light only changes what it names."""
    roots = [colours(body) for selector, body in css_rules((JOIN / "join.css").read_text(encoding="utf-8")) if selector == ":root"]
    dark, light = [c for c in roots if c]
    return dark, {**dark, **light}


def app_themes():
    rules = [(s, colours(b)) for s, b in css_rules(MODERN.read_text(encoding="utf-8")) if 'data-contrast="high"' in s and "--bg:" in b]
    dark = next(c for s, c in rules if ':not([data-theme="day"]' in s)
    light = next(c for s, c in rules if ':is([data-theme="day"]' in s)
    return dark, light


@pytest.mark.parametrize("which", [0, 1], ids=["dark", "light"])
def test_the_invite_page_has_the_apps_modern_colours(which):
    page, app = themes()[which], app_themes()[which]
    assert len(page) >= 15
    assert {k: v.upper() for k, v in page.items()} == {k: app[k].upper() for k in page}


@pytest.mark.parametrize("which", [0, 1], ids=["dark", "light"])
def test_the_invite_page_stays_readable(which):
    c = themes()[which]
    low = {f"{a} on {b}": round(contrast(c[a], c[b]), 2) for a, b in PAIRS if contrast(c[a], c[b]) < 7}
    assert not low, low
    assert contrast(c["field-border"], c["panel"]) >= 3 and contrast(c["accent-bar"], c["bg"]) >= 3


def test_the_invite_page_loads_only_its_own_files():
    html = (JOIN / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'rel="stylesheet" href="([^"]+)"', html) == ["join.css"]
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', html).group(1)
    assert "default-src 'none'" in csp and "font-src 'self'" in csp and "connect-src 'none'" in csp and "unsafe" not in csp
    css = (JOIN / "join.css").read_text(encoding="utf-8")
    fonts = re.findall(r'url\("\.\./fonts/([\w-]+\.woff2)"\)', css)
    assert len(fonts) == css.count("url(") == css.count("@font-face") and "http" not in css
    build = (ROOT / "tools" / "build_website.py").read_text(encoding="utf-8")
    assert all(build.count(f'"{name}"') and f'"fonts/{name}"' in build for name in fonts), "the build publishes each of them"
