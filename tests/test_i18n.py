"""Languages: each page's translations are complete, well-formed, and served."""

import json
import re
from pathlib import Path

import pytest

from craft_conductor import joinui, web
from test_web import running  # noqa: F401  (the fixture)
from webui_sources import webui_sources

ROOT = Path(__file__).resolve().parents[1]
WEBUI = ROOT / "src" / "craft_conductor" / "webui"
SITE = ROOT / "site" / "join"


def catalog(code):
    return json.loads((WEBUI / "i18n" / f"{code}.json").read_text(encoding="utf-8"))


def site_catalogs():
    text = (SITE / "i18n.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


@pytest.mark.parametrize("code", web.LANGUAGES)
def test_every_language_has_a_catalog(code):
    cat = catalog(code)
    assert len(cat) > 400
    assert all(isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in cat.items())
    # the everyday words are all there
    for word in ("Save", "Start", "Stop", "Settings", "Servers", "Language", "Sign in"):
        assert word in cat, (code, word)
    # the page lists the same languages as the server serves
    js = (WEBUI / "i18n.js").read_text(encoding="utf-8")
    assert re.search(rf"\b{code}: \"", js)


def test_translations_keep_their_symbols():
    """A leading ✓ / emoji, an ellipsis and {placeholders} survive translation."""
    for code in web.LANGUAGES:
        for en, tr in catalog(code).items():
            if en[:1] in "✓🌐🎮💬📁📦🔎🔐🩺":
                assert tr.startswith(en[:1]), (code, en, tr)
            if en.endswith("…"):
                assert "…" in tr, (code, en, tr)
    for code, cat in site_catalogs().items():
        for en, tr in cat.items():
            assert set(re.findall(r"\{\w+\}", en)) == set(re.findall(r"\{\w+\}", tr)), (code, en, tr)


def test_the_text_translated_is_on_the_pages():
    """Keys are text the pages actually show (a renamed button needs its translation renamed)."""
    sources = "".join(webui_sources().values())
    # (and labels the server sends, like the server settings' names)
    sources += "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "craft_conductor").glob("*.py"))
    missing = [k for k in catalog("es") if k not in sources and k.replace('"', '\\"') not in sources]
    assert not missing, missing[:10]
    site = (SITE / "join.js").read_text(encoding="utf-8")
    for code, cat in site_catalogs().items():
        assert code in web.LANGUAGES
        missing = [k for k in cat if k not in site and k.replace('"', '\\"') not in site]
        assert not missing, (code, missing[:5])


def test_reviewed_translation_layers_are_loaded():
    """Human-reviewed fixes survive machine regeneration and load after the generated catalogs."""
    web_js = (WEBUI / "i18n.js").read_text(encoding="utf-8")
    assert "const REVIEWED_I18N" in web_js
    assert "Object.assign(I18N, REVIEWED_I18N[LANG] || {})" in web_js

    reviewed = (SITE / "i18n-reviewed.js").read_text(encoding="utf-8")
    assert "const SITE_I18N_REVIEWED" in reviewed
    assert "Object.assign(SITE_I18N[code], fixes)" in reviewed


def test_the_invite_page_loads_its_translations_without_requests():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "connect-src 'none'" in html
    assert html.index('src="i18n.js"') < html.index('src="i18n-reviewed.js"') < html.index('src="join.js"')


def test_catalogs_are_served(running):
    _, c, _ = running
    for code in web.LANGUAGES:
        status, body, headers = c.get(f"/i18n/{code}.json")
        assert status == 200 and headers["Content-Type"].startswith("application/json")
        assert (body if isinstance(body, dict) else json.loads(body))["Save"]
    status, body, _ = c.get("/i18n.js")
    assert status == 200 and "loadLanguage" in body
    assert c.get("/i18n/xx.json")[0] == 404
    assert all(f"i18n/{code}.json" in joinui.STATIC for code in web.LANGUAGES)


# --- Words with no translation (CC-030 of the Dec 2026 audit) ---------------------------------------

KEEP = {"Craft Conductor"}  # names that are the same in every language
T_CALL = re.compile(r'\bt\(\s*("(?:[^"\\]|\\.)*")\s*\)')  # t("…")
H_TEXT = re.compile(r'\bh\(\s*"[\w.-]+"\s*,\s*(?:\{[^{}]*\}|null)\s*,\s*("(?:[^"\\]|\\.)*")\s*[,)]')  # h("p", {…}, "…")
UNTRANSLATED = Path(__file__).with_name("i18n_untranslated.json")


def reviewed():
    """REVIEWED_I18N in i18n.js: language -> {English: translation}."""
    js = (WEBUI / "i18n.js").read_text(encoding="utf-8")
    block, out, code = js[js.index("const REVIEWED_I18N"):js.index("function savedLanguage")], {}, None
    for line in block.splitlines():
        if m := re.match(r"  (\w\w): \{", line):
            code = m.group(1)
        elif (m := re.match(r'    ("(?:[^"\\]|\\.)*"): ("(?:[^"\\]|\\.)*"),', line)) and code:
            out.setdefault(code, {})[json.loads(m.group(1))] = json.loads(m.group(2))
    return out


def translations(code):
    """What the panel translates in a language: its catalog, then the reviewed fixes."""
    return {**catalog(code), **reviewed().get(code, {})}


def page_texts(pattern):
    found = {json.loads(m.group(1)) for m in pattern.finditer("".join(webui_sources().values()))}
    return {s for s in found if re.search("[A-Za-z]{2}", s) and s.strip() not in KEEP}


def untranslated(texts):
    langs = {code: translations(code) for code in web.LANGUAGES}
    return sorted(s for s in texts if any(s not in tr and s.strip() not in tr for tr in langs.values()))


def test_every_language_translates_every_message_the_pages_ask_for():
    """Text a page passes to t() is shown in English when a language hasn't got it: 55 messages
    (People, unsaved changes, invites) were English in all nine."""
    missing = untranslated(page_texts(T_CALL))
    assert missing == [], f"{len(missing)} with no translation in some language: {missing[:10]}"


def test_text_on_the_pages_is_translated_or_listed():
    """Text written straight into h() was never checked. What isn't translated yet is listed in
    i18n_untranslated.json, and the list only gets shorter: new text needs its translations."""
    missing = set(untranslated(page_texts(H_TEXT)))
    known = set(json.loads(UNTRANSLATED.read_text(encoding="utf-8")))
    assert not sorted(missing - known), f"new text with no translation: {sorted(missing - known)[:10]}"
    assert not sorted(known - missing), f"translated (or gone): take off i18n_untranslated.json: {sorted(known - missing)[:10]}"


def test_the_languages_have_the_same_words():
    """A word one language has and another hasn't is English in that one."""
    keys = {code: set(catalog(code)) for code in web.LANGUAGES}
    every = set().union(*keys.values())
    gaps = {code: sorted(every - k)[:5] for code, k in keys.items() if every - k}
    assert not gaps, gaps


def test_reviewed_fixes_are_for_text_on_the_pages():
    sources = "".join(webui_sources().values())
    sources += "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "craft_conductor").glob("*.py"))
    fixes = reviewed()
    assert set(fixes) <= set(web.LANGUAGES) and sum(map(len, fixes.values())) > 50
    stale = [(code, k) for code, cat in fixes.items() for k in cat if k not in sources and k.replace('"', '\\"') not in sources]
    assert not stale, stale[:10]


def test_the_panel_translations_keep_their_placeholders():
    for code in web.LANGUAGES:
        for en, tr in translations(code).items():
            assert set(re.findall(r"\{\w+\}", en)) == set(re.findall(r"\{\w+\}", tr)), (code, en, tr)
