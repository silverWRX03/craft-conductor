"""Classic and Modern: the switch, Modern's rules kept to Modern, the font served from Craft Conductor itself, and
the colours that must stay readable. (How they look is checked in a real browser: tests/ui_styles.cjs.)"""

import re
from pathlib import Path

from craft_conductor import joinui
from craft_conductor.web import FONTS, SECURITY_HEADERS, STATIC, static_file
from test_web import running, login  # noqa: F401  (the fixture)
from webui_sources import panel_js, webui_sources

ROOT = Path(__file__).resolve().parents[1]
WEBUI = ROOT / "src" / "craft_conductor" / "webui"
MODERN = '[data-style="modern"]'


def css_rules(text):
    """(selector list, body) of each rule, at-rules opened (their own line isn't a selector)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out, depth, start, selector = [], 0, 0, None
    for i, ch in enumerate(text):
        if ch == "{":
            head = text[start:i].strip()
            if head.startswith("@") and "font-face" not in head:
                start = i + 1
                continue
            selector, start, depth = head, i + 1, depth + 1
        elif ch == "}":
            if selector is not None:
                out.append((selector, text[start:i]))
                selector = None
            start = i + 1
    return out


def split_selectors(selector):
    parts, depth, cur = [], 0, ""
    for ch in selector:
        depth += ch in "(["
        depth -= ch in ")]"
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [*parts, cur.strip()]


def luminance(hex_colour):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_every_colour_the_shared_rules_use_is_there_in_classic():
    """A colour only the Modern style defines, used without a fallback, is no colour at all in Classic: the
    Schedule's timeline and its backup marks were invisible there."""
    shared = (WEBUI / "style.css").read_text(encoding="utf-8") + (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    defined = set(re.findall(r"(--[\w-]+)\s*:", shared))
    missing = sorted(set(re.findall(r"var\((--[\w-]+)\s*\)", shared)) - defined)
    assert missing == [], f"used without a fallback, and not defined for Classic: {missing}"
    # and the styles the pages set themselves (style="…" in a script, or in index.html): Classic too
    pages = "".join(webui_sources().values())
    defined |= set(re.findall(r"""setProperty\(\s*["'](--[\w-]+)""", pages)) | set(re.findall(r"""["'{;\s](--[\w-]+)\s*:""", pages))
    missing = sorted(set(re.findall(r"var\((--[\w-]+)\s*\)", pages)) - defined)
    assert missing == [], f"the pages use these without a fallback, and Classic doesn't define them: {missing}"


def test_every_modern_rule_is_only_for_modern():
    """Nothing in craft-conductor-modern.css can change Classic."""
    rules = css_rules((WEBUI / "craft-conductor-modern.css").read_text(encoding="utf-8"))
    assert len(rules) > 40
    for selector, _ in rules:
        for one in split_selectors(selector):
            assert one.startswith(":root" + MODERN), one


def test_classic_keeps_its_square_corners_and_modern_does_not_get_them():
    theme = (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    assert "*, *::before, *::after { border-radius:0 !important; }" not in theme
    assert ':root:not([data-style="modern"]) * ' in theme or ':root:not([data-style="modern"]) *,' in theme


def test_the_switch_is_two_labelled_choices_and_modern_is_the_default():
    page = (WEBUI / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en" data-style="modern">' in page
    # the top bar keeps to the server, Start / Restart / Stop and the bell; the switches are in Settings → Appearance → Look
    topbar = re.search(r'<header class="topbar">.*?</header>', page, re.S).group(0)
    assert "data-theme-toggle" not in topbar and "data-style-choice" not in topbar and 'id="bell"' in topbar
    assert "data-style-choice" not in page and "cc-theme-mobile" not in page
    assert page.count("data-theme-toggle") == 1 and "cc-login-theme" in page  # (the sign-in page keeps its Light / Dark)
    app = panel_js()
    look = app.split("function lookCard() {", 1)[1].split("\n}\n", 1)[0]
    assert 'h("legend", { class: "sr-only" }, "Interface style")' in look
    assert 'STYLES.map((v) => h("label", {}, h("input", { type: "radio", name: "cc-style", value: v, "data-style-choice": true' in look
    assert '"data-theme-toggle": true, role: "switch"' in look
    assert app.count("lookCard(), languageCard(), displayCard()") == 2  # (the owner's settings and an invited person's)
    assert 'const STYLE_KEY = "craft-conductor-style", STYLES = ["classic", "modern"];' in app
    # applied in <head>, before the page is drawn, after the stylesheets
    head = page.split("</head>")[0]
    assert head.index("craft-conductor-modern.css") < head.index('<script src="/appearance.js"></script>')
    # the friend's invite page is Modern, without a switch
    join = (WEBUI / "join.html").read_text(encoding="utf-8")
    assert 'data-style="modern"' in join and "craft-conductor-modern.css" in join and "cc-style" not in join


def test_the_style_is_kept_per_person_apart_from_day_and_night():
    app = panel_js()
    boot = (WEBUI / "appearance.js").read_text(encoding="utf-8")
    assert 'const STYLE_KEY = "craft-conductor-style"' in app and '"craft-conductor-style"' in boot
    assert "`${STYLE_KEY}:${who}`" in app            # each person's own
    assert '|| "modern"' in app                      # Modern until they pick
    assert app.count("styleSignedIn(") >= 3          # defined, and with each look at /api/hub
    assert "styleSignedOut();" in app
    assert "craft-conductor-theme" in boot and "THEME_KEY" in app  # day / night stays its own setting
    # only the two known values are ever applied
    assert 'STYLES.includes(v) ? v : null' in app and '(style === "classic" || style === "modern")' in boot


def test_the_font_is_bundled_with_its_license_and_served_locally():
    assert "roboto-latin.woff2" in FONTS and len(FONTS) >= 6
    assert (WEBUI / "fonts" / "OFL.txt").read_text(encoding="utf-8").count("SIL Open Font License") >= 1
    for name in FONTS:
        assert STATIC[f"/fonts/{name}"] == (f"fonts/{name}", "font/woff2")
        assert joinui.STATIC[f"fonts/{name}"] == (f"fonts/{name}", "font/woff2")
        assert static_file(f"fonts/{name}")[0][:4] == b"wOF2"
    css = (WEBUI / "style.css").read_text(encoding="utf-8")
    faces = re.findall(r"@font-face \{(.*?)\}", css, re.S)
    assert len(faces) == len(FONTS)
    for face in faces:
        assert "font-display: swap" in face and re.search(r"url\(fonts/roboto-[\w-]+\.woff2\)", face) and "http" not in face
    assert re.search(r"--sans: Roboto, .*sans-serif;", css)
    # no font service: the Content-Security-Policy still allows only this server's own files
    assert "default-src 'self'" in SECURITY_HEADERS["Content-Security-Policy"] and "font-src" not in SECURITY_HEADERS["Content-Security-Policy"]


def test_text_is_at_least_16px_and_the_console_and_editor_stay_monospace():
    css = (WEBUI / "style.css").read_text(encoding="utf-8")
    theme = (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    assert "font: 16px/1.5 var(--sans)" in css and "font:16px/1.5 var(--sans)" in theme
    assert re.search(r"\.console \{[^}]*font: 13px/1\.5 var\(--mono\)", css)
    assert re.search(r"\.code-editor \{[^}]*monospace", css)


def test_the_keyboard_ring_is_one_rule_for_everything():
    css = (WEBUI / "style.css").read_text(encoding="utf-8")
    assert "*:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }" in css
    rules = css_rules(css) + css_rules((WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8"))
    for selector, body in rules:
        if ":focus" in selector and "outline" in body and "outline-offset" not in body:
            assert "outline: none" in body or "outline:none" in body, selector  # (only where the ring is drawn elsewhere)
        assert not re.search(r"outline:\s*2px solid var\(--(info|focus)\)", body) or "contrast" in selector, selector


def test_touch_targets_are_at_least_44px():
    theme = (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    coarse = theme.split("@media (pointer: coarse) {", 1)[1]
    for what in (".btn,", ".sidebar nav a, .sidebar nav .nav-group { min-height:44px; }", ".bell, .cc-menu-trigger { width:44px; height:44px; }",
                 ".cc-style-switch label { min-height:44px; min-width:44px; }", ".cc-theme-switch::after"):
        assert what in coarse, what


def tokens(css, selector_start):
    block = re.search(re.escape(selector_start) + r"[^{]*\{([^}]*)\}", css).group(1)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})\b", block))


def test_colours_stay_readable():
    theme = (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    modern = (WEBUI / "craft-conductor-modern.css").read_text(encoding="utf-8")
    sets = {
        "classic day": tokens(theme, ':root[data-theme="day"], :root[data-theme="light"]'),
        "classic night": tokens(theme, ':root, :root[data-theme="night"]'),
        "modern night": tokens(modern, ':root[data-style="modern"]:not([data-contrast="high"]):not('),
        "modern day": tokens(modern, ':root[data-style="modern"]:not([data-contrast="high"]):is('),
    }
    assert sets["classic day"]["accent"].upper() == "#C53000" and contrast("#C53000", "#F4F4F4") >= 4.5
    for name, c in sets.items():
        bg, panel = c.get("bg", sets["classic night"]["bg"]), c.get("panel", sets["classic night"]["panel"])
        for fg in ("text", "muted", "accent"):
            if fg in c:
                for surface in (bg, panel):
                    assert contrast(c[fg], surface) >= 4.5, (name, fg, c[fg], surface)
        assert contrast(c["on-accent"], c["accent"]) >= 4.5, (name, "button text")
        if "warn" in c:
            assert contrast(c["warn"], panel) >= 4.5, (name, "warn")
    assert sets["modern day"]["accent"].upper() == "#005364" and sets["modern night"]["accent"].upper() == "#5CE7F7"
    assert [sets["modern night"][k].upper() for k in ("bg", "nav", "panel", "panel-2", "track")] == [
        "#0B0E11", "#10151A", "#151B22", "#1F2731", "#293340"]
    assert [sets["modern day"][k].upper() for k in ("bg", "nav", "panel", "panel-2", "track", "text", "muted", "selected-bg")] == [
        "#EDF2F5", "#E4ECF1", "#FFFFFF", "#E8F0F4", "#D5E1E8", "#13222C", "#344A58", "#D5EFF5"]
    # Modern: every word at least 7:1 (WCAG AAA), on every surface it's shown on
    for name in ("modern day", "modern night"):
        c = sets[name]
        for fg in ("text", "muted", "accent", "info", "danger", "warn", "ok-fg", "warn-fg", "bad-fg"):
            for surface in ("bg", "nav", "panel", "panel-2", "hover-bg", "tonal-btn-bg"):
                assert contrast(c[fg], c[surface]) >= 7, (name, fg, surface)
        for fg in ("ping-good", "ping-fair", "ping-poor"):  # (the ping word on the Connected Players card, #472)
            for surface in ("bg", "panel", "panel-2", "hover-bg"):
                assert contrast(c[fg], c[surface]) >= 7, (name, fg, c[fg], surface)
        for fg, surface in (("ok-strong", "ok-bg"), ("warn-strong", "warn-bg"), ("bad-strong", "bad-bg"), ("bad-fg", "bad-bg"),
                            ("selected-fg", "selected-bg"), ("accent", "selected-bg"), ("text", "selected-bg"), ("muted", "selected-bg"),
                            ("tonal-btn-fg", "tonal-btn-bg"), ("metric-text", "panel"), ("metric-muted", "panel"),
                            ("on-accent", "accent"), ("on-accent", "accent-hover"), ("console-fg", "console-bg")):
            assert contrast(c[fg], c[surface]) >= 7, (name, fg, surface)
        for edge in ("field-border", "accent", "accent-bar"):  # a field's edge, the keyboard ring
            for surface in ("bg", "panel", "panel-2"):
                assert contrast(c[edge], c[surface]) >= 3, (name, edge, surface)
        assert contrast(c["metric-bar"], c["track"]) >= 3, (name, "metric bar on track")
        assert luminance(c["console-bg"]) < 0.05, (name, "the console stays dark")
    # what's inside the console and the config editor (dark in both themes)
    inside = tokens(modern, ':root[data-style="modern"]:not([data-contrast="high"]) :is(.console')
    for fg in ("text", "muted", "accent", "silver-basalt", "ok-fg", "warn-fg", "bad-fg", "info-fg"):
        assert contrast(inside[fg], inside["bg"]) >= 7 and contrast(inside[fg], inside["panel-2"]) >= 7, fg
    assert contrast(inside["on-accent"], inside["accent"]) >= 7
    for colour in re.findall(r'\.tk-\w \{ color:(#[0-9A-F]{6})', modern):
        assert contrast(colour, inside["bg"]) >= 7, colour


def test_modern_targets_light_and_motion():
    """Modern: 44-pixel targets with a mouse too, flat (no glow, shadows only on what floats), hover changes only the
    background, and forced colours keep edges."""
    modern = (WEBUI / "craft-conductor-modern.css").read_text(encoding="utf-8")
    flat = re.sub(r"@media[^{]*\{", "", modern)  # (not only for fingers: outside any media query)
    for what in ('.btn { min-height:44px;', '.btn.small { min-width:44px;', '.sidebar nav a { min-height:46px;',
                 '.bell { width:44px; height:44px;', '.cc-style-switch label { min-height:44px; min-width:44px;',
                 '.cc-theme-switch::after { content:""; position:absolute; inset:-9px -2px; }', '.help-toc a {'):
        assert what in flat, what
    assert re.search(r'input:not\(\[type=checkbox\], \[type=radio\], \[type=range\], \[type=file\]\), select, textarea:not\(\.code-input\)\) \{\s*min-height:44px', modern)
    # under a mouse only the background and edge change: nothing lifts, and nothing fades with less motion
    assert "translateY(-2px)" not in modern and "@media (hover: hover)" not in modern
    assert ':root[data-style="modern"] .server-card:not(a):hover { transform:none;' in modern
    reduced = modern.split("@media (prefers-reduced-motion: reduce) {", 1)[1].split("\n}", 1)[0]
    assert "transition:none" in reduced
    # flat: no glow and no reflection anywhere; only what floats above the page casts a shadow
    for token in ("--cc-glow", "--cc-reflection", "--cc-ambient", "0 0 22px", "0 0 20px"):
        assert token not in modern, token
    base = re.search(r':root\[data-style="modern"\] \{([^}]*)\}', modern).group(1)
    assert "--cc-low-shadow:transparent" in base and "--cc-hairline:transparent" in base
    for selector, body in css_rules(modern):
        if "box-shadow:" in body and "shadow-pop" not in body:
            shadow = body.split("box-shadow:", 1)[1].split(";", 1)[0].strip()
            assert shadow == "none" or shadow.startswith(("inset 0 0 0 1px", "inset 3px 0")) \
                or shadow == "0 0 0 2px var(--panel)", (selector, shadow)
    forced = modern.split("@media (forced-colors: active) {", 1)[1]
    assert "CanvasText" in forced and "Highlight" in forced
    # the grid paper is Classic's: Modern's background is plain
    assert ':root[data-style="modern"] body { background-image:none; }' in modern


def test_modern_high_contrast_is_aaa_too():
    """High contrast in Modern: its own cyan (not Classic's orange), every word 7:1 on high contrast's black or white."""
    modern = (WEBUI / "craft-conductor-modern.css").read_text(encoding="utf-8")
    night = tokens(modern, ':root[data-style="modern"][data-contrast="high"]:not(')
    day = tokens(modern, ':root[data-style="modern"][data-contrast="high"]:is(')
    for c, surfaces in ((night, ("#000000", "#0A0A0A", "#141414", "#1C1C1C", "#070707")), (day, ("#FFFFFF", "#F0F0F0", "#EAEAEA", "#FAFAFA"))):
        for fg in ("accent", "info", "silver-basalt", "ping-good", "ping-fair", "ping-poor"):
            for surface in surfaces:
                assert contrast(c[fg], surface) >= 7, (fg, c[fg], surface)
        assert contrast(c["on-accent"], c["accent"]) >= 7


def test_page_titles_are_the_one_h1():
    """The page's title is its main heading (h1), in both styles; cards and dialogs keep theirs below it."""
    app = panel_js()
    page = (WEBUI / "index.html").read_text(encoding="utf-8")
    assert '<h1 id="page-title" class="page-title hidden"></h1>' in page
    assert 'h("h2", { class: "view-title' not in app and app.count('h("h1", { class: "view-title') >= 14
    # not drawn (the sidebar and the top bar say where you are), still there for screen readers; the two that say
    # something new ("isn't set up yet", "Creating…") stay on screen
    theme = (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    assert "h1.view-title:not(.says) { position:absolute; width:1px; height:1px;" in theme and "display:none" not in theme.split("h1.view-title:not(.says)", 1)[1].split("}", 1)[0]
    assert app.count('class: "view-title says"') == 2
    # (and the top bar's copy of the title is a heading only on Your servers, which has no title of its own)
    assert 'if (currentName === "servers") $("#page-title").removeAttribute("role");' in app


def test_the_new_files_are_served(running):  # noqa: F811
    daemon, client, config = running
    login(client)
    for path, kind in (("/craft-conductor-modern.css", "text/css"), ("/appearance.js", "text/javascript"),
                       ("/icon.png", "image/png"), ("/icon-192.png", "image/png"), ("/icon-512.png", "image/png"),
                       ("/fonts/roboto-latin.woff2", "font/woff2"), ("/fonts/OFL.txt", "text/plain")):
        status, _, headers = client.get(path)
        assert status == 200 and headers["Content-Type"].startswith(kind), path
    assert client.get("/fonts/../web.py")[0] == 404


def test_the_phone_menu_fits_above_the_browsers_own_bars():
    """On an iPhone the menu ran behind Safari's address bar at the bottom: 100vh is the screen with the bar
    hidden, so Sign out was hidden (#345). The menu takes the height that's visible (dvh) where the browser
    knows it, and leaves room above the home bar."""
    text = re.sub(r"/\*.*?\*/", "", (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8"), flags=re.S)
    phone = text[text.index("@media(max-width:1023px)"):]
    assert re.search(r"@supports\s*\(height:\s*100dvh\)\s*\{\s*\.sidebar\s*\{[^}]*height:\s*calc\(100dvh", phone)
    assert re.search(r"\.sidebar\s*\{[^}]*padding-bottom:\s*calc\(16px \+ env\(safe-area-inset-bottom", phone)


def test_only_cta_buttons_keep_the_filled_accent():
    """Ordinary primary buttons (Save, Copy, Back up now…) use the standard button style;
    only Start and Create my server carry .cta for the accent fill (not a dialog's answer either, #392)."""
    theme = (WEBUI / "craft-conductor-theme.css").read_text(encoding="utf-8")
    modern = (WEBUI / "craft-conductor-modern.css").read_text(encoding="utf-8")
    assert ".btn.primary:not(.cta)" in theme
    assert ':root[data-style="modern"] .btn.primary:not(.cta)' in modern
    index = (WEBUI / "index.html").read_text(encoding="utf-8")
    assert 'id="btn-start" class="btn primary cta"' in index
    app = panel_js()
    assert '"btn primary big cta"' in app and app.count('primary cta') == 0 and app.count(' cta"') == 1


def test_edge_shows_only_our_eye_on_password_fields():
    """#387: Edge put its own reveal button next to the page's eye."""
    from pathlib import Path
    css = (Path(__file__).parents[1] / "src" / "craft_conductor" / "webui" / "style.css").read_text(encoding="utf-8")
    assert ".pw-field input::-ms-reveal" in css and "display: none" in css.split(".pw-field input::-ms-reveal", 1)[1].split("}", 1)[0]
