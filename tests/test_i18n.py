"""Languages: each page's translations are complete, well-formed, and served."""

import json
import re
import shutil
import subprocess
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


def blanked(text):
    """Text with its filled-in parts as {}: `${r.url}` in a page and "{url}" in a key both match (#491)."""
    text = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", "{}", text)
    return re.sub(r"\{[^{}\s]+\}", "{}", text)


def page_sources():
    """The pages' scripts and the Python that sends labels, with "a " + "b" joined into one text."""
    text = "".join(webui_sources().values())
    text += "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "craft_conductor").glob("*.py"))
    text = re.sub(r'"\s*\+\s*\n\s*"', "", text)  # "a " +\n "b"
    return re.sub(r'"\s*\n\s*"', "", text)  # Python's "a "\n "b"


def test_the_text_translated_is_on_the_pages():
    """Keys are text the pages actually show (a renamed button needs its translation renamed)."""
    sources = page_sources()
    blank = blanked(sources)

    def written(k):  # as a page script writes it, with \" and \n
        return {k, k.replace('"', '\\"'), json.dumps(k, ensure_ascii=False)[1:-1]}
    from job_messages import job_messages  # (and the messages a job ends with, put together from parts: #542)
    from server_texts import server_texts  # (and the server's notices, answers and errors: #549, #550)
    said = server_texts()
    jobs = {blanked(piece) for x in [*job_messages().texts, *said.notices, *said.replies, *said.errors, *said.shown, *said.phrases]
            for line in x.split("\n") for piece in [line, *SENTENCE.split(line)]}
    jobs.add(blanked("{range} or {ranges}"))  # (modcheck.py's wanted(), a need with choices: put together by " or ".join)
    daemon = (WEBUI.parent / "daemon.py").read_text(encoding="utf-8")  # (where a crash's report is, said below its message and in Activity: #836)
    for k, written_as in {"The details are in {path} (and Minecraft's own log, {log})": "The details are in {report} (and Minecraft's own log, {",
                          "the details are in {path}": '"the details are in %s"'}.items():
        assert written_as in daemon
        jobs.add(blanked(k))
    jobs.add("server did not finish starting.")  # (manager.py's: with the reason behind it, the page takes it as a sentence: #626)
    missing = [k for k in catalog("es") if not any(w in sources for w in written(k))
               and not any(blanked(w) in blank for w in written(k)) and blanked(k) not in jobs]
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
STR = r'("(?:[^"\\]|\\.)*")'
T_PICK = re.compile(rf'\bt\([^()"]{{1,80}}\?\s*{STR}\s*:\s*{STR}\s*\)')  # t(on ? "…" : "…")
TF_CALL = re.compile(rf'\btf\(\s*(?:[^()"]{{1,80}}\?\s*)?{STR}(?:\s*:\s*{STR})?\s*,')  # tf("…", {{…}}), tf(on ? "…" : "…", {{…}})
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


LITERAL = r'"(?:[^"\\\n]|\\.)*"'
PIECES = re.compile(rf"{LITERAL}(?:\s*\+\s*{LITERAL})+")  # "a " + "b": one text at run time


def pieces_text(chain: str) -> str | None:
    """The one text "a " + "b" is (None: a piece with an escape JSON hasn't got, such as \\')."""
    try:
        return "".join(json.loads(p) for p in re.findall(LITERAL, chain))
    except ValueError:
        return None


def joined(src: str) -> str:
    """Scripts with each "a " + "b" written as the one text it is: the page translates the whole, so the checks
    read the whole (h("p", {}, "Sign in there… " +\n "Keep that address…") was never checked, #504)."""
    def one(m):
        text = pieces_text(m.group(0))
        return m.group(0) if text is None else json.dumps(text, ensure_ascii=False)
    return PIECES.sub(one, src)


def page_texts(pattern):
    found = {json.loads(s) for m in pattern.finditer(joined("".join(webui_sources().values()))) for s in m.groups() if s}
    return {s for s in found if re.search("[A-Za-z]{2}", s) and s.strip() not in KEEP}


def untranslated(texts):
    langs = {code: translations(code) for code in web.LANGUAGES}
    return sorted(s for s in texts if any(s not in tr and s.strip() not in tr for tr in langs.values()))


def test_every_language_translates_every_message_the_pages_ask_for():
    """Text a page passes to t() is shown in English when a language hasn't got it: 55 messages
    (People, unsaved changes, invites) were English in all nine."""
    missing = untranslated(page_texts(T_CALL) | page_texts(T_PICK) | page_texts(TF_CALL))
    assert missing == [], f"{len(missing)} with no translation in some language: {missing[:10]}"


def test_tf_calls_are_seen():
    """The check above reads tf()'s text too, both sides of a pick (#502)."""
    found = {m.group(1) or "" for m in TF_CALL.finditer("".join(webui_sources().values()))}
    assert '"Delete {name}?"' in found
    picks = {m.group(2) for m in TF_CALL.finditer("".join(webui_sources().values())) if m.group(2)}
    assert '"Remove the Windows Firewall rules for {name}?"' in picks


def test_the_delete_window_has_no_english_built_into_it():
    """The delete-a-server window and its firewall question were English in every language: their text was
    put together with the server's name (`Delete ${s.name}?`), which no translation matches (#502)."""
    js = webui_sources()["app-servers.js"]
    flow = js[js.index("async function offerRemoveFirewallRules"):js.index("// Where to enter again each secret")]
    for lit in re.findall(r"`((?:[^`\\]|\\.)*)`", flow):
        words = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", "", lit)
        assert lit.startswith("/api/") or not re.search(r"[A-Za-z]{3}", words), lit


def test_text_on_the_pages_is_translated_or_listed():
    """Text written straight into h() was never checked. What isn't translated yet is listed in
    i18n_untranslated.json, and the list only gets shorter: new text needs its translations."""
    missing = set(untranslated(page_texts(H_TEXT)))
    known = set(json.loads(UNTRANSLATED.read_text(encoding="utf-8")))
    assert not sorted(missing - known), f"new text with no translation: {sorted(missing - known)[:10]}"
    assert not sorted(known - missing), f"translated (or gone): take off i18n_untranslated.json: {sorted(known - missing)[:10]}"


def test_text_written_in_pieces_is_translated():
    """A text written in pieces ("a " +\n "b": a warning kept in a constant, a question's paragraphs, a
    paragraph given to h()) is shown whole, so it needs a translation of the whole: 16 had none, the router's
    exposure warning and the EULA question among them (#504). A question's paragraphs are translated one by one."""
    texts = set()
    for src in webui_sources().values():
        for m in PIECES.finditer(src):
            text = pieces_text(m.group(0))
            assert text is not None, f"can't read {m.group(0)[:80]}: write ' instead of \\'"
            if re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", NAMES_ONLY.sub("", text)):
                texts |= {p for p in text.split("\n\n") if p.strip()}
    missing = untranslated(texts)
    assert texts and not missing, f"{len(missing)} written in pieces, with no translation: {missing[:6]}"


NAMES_ONLY = re.compile(r"Craft Conductor|Minecraft|Java|GB|https://|CurseForge|Modrinth|\b(?:TPS|ms|OP|MB)\b")  # (and units)
SHOWN_AS_CODE = {  # template text that's code to copy, not words to translate
    "minecraft://?addExternalServer=Server|<address>:{}",
    "tell {} {}",  # (a Minecraft command)
}


def test_text_built_with_values_in_h_is_translated():
    """Text built with values (`Java ${v} is already on this computer`) given straight to h(), or as the message
    of ask(), askText(), toast(), undoToast() or act(), matched no translation: it was English in every language, or
    a value with spaces was translated with it (#504). It's written with tf("… {v} …", { v }), whose text the checks
    above read. Left as a template: names and numbers only (`Minecraft ${v}`), with no English text in its ${…}
    either (`${g} GB${g === x ? " (suggested)" : ""}`)."""
    from js_templates import h_templates
    found = []
    for name, src in webui_sources().items():
        if not name.endswith(".js"):
            continue
        for line, body, where in h_templates(src):
            text = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", "{}", body)
            values = " ".join(re.findall(r"\$\{((?:[^{}]|\{[^{}]*\})*)\}", body))
            values = re.sub(r'\btf?\((?:[^()"]|"(?:[^"\\]|\\.)*")*\)', "", values)  # (already translated)
            # Text shown as it is: a string that's an expression's value (`x ? "a mod" : …`, `… || "none"`), not
            # one compared with (`=== "vanilla"`) or given to a function (`weekdayName(d, "long")`).
            english = [s for s in re.findall(r'(?:^|[?:+|&]\s*)"((?:[^"\\]|\\.)*)"', values) if re.search(r"[A-Za-z]{2}", s)]
            if (re.search(r"[A-Za-z]{2}", NAMES_ONLY.sub("", text)) and text not in SHOWN_AS_CODE) or english:
                found.append(f"{name}:{line} ({where}) `{body[:80]}`")
    assert not found, f"{len(found)} built with values, not translated: " + "; ".join(found[:8])


def _is_code(text: str, classes: set[str]) -> bool:
    """Template text (each ${…} as X) that's code, not words: an id, key, path or selector (no spaces), a CSS value,
    HTML tags, or a list of the stylesheets' classes ("btn small X")."""
    if not re.search(r"\s", text.strip()) or re.search(r"</?[a-z]+>|\[data-|\b(?:hsl|rgb|url)\(|\dpx\b|Xpx\b|sans-serif", text):
        return True
    def a_class(tok: str) -> bool:  # ("side-X", "lvlX": a class name ending in a value, as side-left or lvl3)
        if not tok.endswith("X"):
            return tok in classes
        stem = tok[:-1]
        return any(c.startswith(stem) and (stem.endswith("-") or c[len(stem):].isdigit()) for c in classes)
    return any(all(tok == "X" or re.fullmatch(r"[a-z][a-z0-9-]*X?", tok) and a_class(tok) for tok in x.split())
               for x in (text, text.replace("X", " X")))  # ("btn smallX": a value " danger" added)


CLASS_CONTEXT = re.compile(r"(?:\bclass(?:Name)?\s*[:=]|classList\.\w+\(|\"class\"\s*,|\bcls\s*=)\s*(?:[^,;]*\?\s*)?(?:[^,;]*:\s*)?$")


def test_no_template_has_english_words():
    """Text built with values reaches the page in many ways besides h() and the message boxes: kept in a variable or
    a list first, returned, put in a notification… Wherever it goes, words in a template stay English (#504). Text
    with values is tf("… {v} …", { v }), so a template has no words of its own: names and numbers only
    (`${name} (Minecraft ${v})`), or code (classes, selectors, paths)."""
    from js_templates import h_templates
    classes = {c for f in WEBUI.glob("*.css") for c in re.findall(r"\.([a-z][a-z0-9_-]*)", f.read_text(encoding="utf-8"))}
    found = []
    for name, src in webui_sources().items():
        if not name.endswith(".js"):
            continue
        for line, body, where, start, _ in h_templates(src, spans=True, every=True):
            text = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", "X", body)
            # (a word is a class only where classes are set: `${place} folder` for a label is words, #527)
            classy = CLASS_CONTEXT.search(src[max(0, start - 80):start]) or (" " not in text.strip())
            if _is_code(text, classes if classy else set()) or text.replace("X", "{}") in SHOWN_AS_CODE:
                continue
            if re.search(r"[A-Za-z]{2,}", NAMES_ONLY.sub("", text.replace("X", " "))):
                found.append(f"{name}:{line} `{body[:70]}`")
    assert not found, f"{len(found)} templates with English words: " + "; ".join(found[:10])


def _js_text(lit: str) -> str | None:
    """A "…" or '…' string's text (None: an escape JSON hasn't got)."""
    if lit[0] == "'":
        lit = '"' + lit[1:-1].replace("\\'", "'").replace('"', '\\"') + '"'
    try:
        return json.loads(lit)
    except ValueError:
        return None


def shown_strings(src: str) -> list[tuple[int, int, str]]:
    """Each string in a script, outside comments and regular expressions, as (start, end, text): "a " + "b" as one."""
    from js_templates import string_literals
    spans, out, k = string_literals(src), [], 0
    while k < len(spans):
        start, end = spans[k]
        parts = [src[start:end]]
        while k + 1 < len(spans) and re.fullmatch(r"\s*\+\s*", src[end:spans[k + 1][0]]):
            k += 1
            parts.append(src[spans[k][0]:spans[k][1]])
            end = spans[k][1]
        texts = [_js_text(p) for p in parts]
        if None not in texts:
            out.append((start, end, "".join(texts)))
        k += 1
    return out


# What's before a string that isn't shown: a comparison, a lookup, a selector, an error (shown as it is, like the
# server's own), a command to copy, a log line, or an attribute that's code.
_CODE_CALLS = (r"console\.\w+|includes|startsWith|endsWith|indexOf|lastIndexOf|test|match|matchAll|replace|replaceAll|"
               r"split|querySelector|querySelectorAll|closest|getElementById|matches|matchMedia|addEventListener|"
               r"removeEventListener|getItem|setItem|removeItem|getAttribute|hasAttribute|removeAttribute|"
               r"createElement|createElementNS|RegExp|copyLine|svg")
_CODE_KEYS = (r"rel|type|method|mode|autocomplete|inputmode|role|class|className|id|for|href|src|d|viewBox|fill|stroke|"
              r"accept|pattern|lang|dir|target|cache|credentials")
NOT_SHOWN_BEFORE = re.compile(rf"(?:[=!]==?|\bcase|\b(?:{_CODE_CALLS})\(|\bnew \w*Error\([^()]*|\bbody\s*[=:]\s*\{{[^{{}}]*|"
                              rf"[\s{{,](?:{_CODE_KEYS}|\"(?:{_CODE_KEYS})\")\s*:|\.(?:{_CODE_KEYS})\s*=)\s*$")
SHOWN_AS_IS = {  # words that are a command to copy
    'ssh minecraft@192.168.1.50 "curl -fsSL https://raw.githubusercontent.com/silverWRX03/craft-conductor/main/packaging/'
    'install.sh | sh"',
}
NOT_SHOWN_AFTER = re.compile(r"^\s*(?:[=!]==?|:(?!:))|^\s+in\s")  # "x" === …, { "x": … } (not the first text of a ? : pick), "x" in y
ONE_WORD = re.compile(r"(?:[A-Z][a-z]+|OK)[.!…:]?|[a-z]+[.!…]")  # a word shown alone: "Copied", "Installing…", " tab."
PRODUCTS = {"Cloudflare", "Discord", "Dynmap", "Fabric", "Forge", "Krypton", "Lithium", "Mac", "Paper", "Prism", "Purpur", "Quilt",
            "Terralith", "Vanilla"}  # (names: the same in every language)


def _not_words(text: str, classes: set[str]) -> bool:
    """Code, not words: a directive, markup, a media query, a selector, or what _is_code says."""
    return (text == "use strict" or text in SHOWN_AS_IS or bool(re.search(r"<[a-z]+[\s/>]|\w\[[\w-]+|:not\(", text))
            or bool(re.match(r"[#.][a-z][\w-]*(?:\s|$)", text))
            or bool(re.fullmatch(r"\([a-z-]+:\s*[\w-]+\)", text)) or _is_code(text, classes))


def test_every_text_in_the_scripts_is_translated():
    """The page translates what it shows (h(), the message boxes, ⓘ tips and labels), but only text written straight
    into h() or t() was checked: about 300 others were English in every language — notes (toast("Saved. Check for
    updates…")), one of two texts picked (x ? "Local invite code" : "Internet invite code"), tips, the Help page's
    captions, labels kept in objects, and single words ("Copied", "Installing…", the Yes and No buttons) (#527). Every
    string that reads as words has a translation now, unless it's code: a key, a comparison, a selector, a class list,
    markup, an error shown as it is, what's sent in a request."""
    classes = {c for f in WEBUI.glob("*.css") for c in re.findall(r"\.([a-z][a-z0-9_-]*)", f.read_text(encoding="utf-8"))}
    texts = {}
    for name, src in webui_sources().items():
        if not name.endswith(".js") or name == "i18n.js":
            continue
        for start, end, text in shown_strings(src):
            s = text.strip()
            if " " not in s:  # (one word: only a capital or a full stop tells it from code)
                # ... or spaces around it: a word between two parts of a sentence (" or " was English: #536)
                joins = text != s and text.startswith(" ") and text.endswith(" ") and re.fullmatch(r"[a-z]{2,}", s)
                if not (ONE_WORD.fullmatch(s) or joins) or s.rstrip(".!…:") in PRODUCTS or s in classes:
                    continue
            elif not re.search(r"[A-Za-z]{2,}", NAMES_ONLY.sub("", s)) or _not_words(s, classes):
                continue
            before, after = src[max(0, start - 80):start], src[end:end + 30]
            if NOT_SHOWN_BEFORE.search(before) or (NOT_SHOWN_AFTER.match(after) and not re.search(r"\?\s*$", before)):
                continue
            for p in text.split("\n\n"):  # (a question's paragraphs are translated one by one)
                if p.strip():
                    texts.setdefault(p, f"{name}:{src.count(chr(10), 0, start) + 1}")
    missing = untranslated(texts)
    assert len(texts) > 1500 and not missing, f"{len(missing)} with no translation: " + "; ".join(
        f"{texts[m]} {m[:60]!r}" for m in missing[:8])


def test_both_texts_of_a_choice_are_translated():
    """x ? "on" : "off" shows one of two texts: when one has a translation, the other needs one too ("Whitelist is on"
    was English while "off" was translated, #527). Code picks two names the same way (a command, a class, an attribute,
    a stored setting): those aren't shown."""
    pair = re.compile(r'\?\s*"([^"\\\n]{1,60})"\s*:\s*"([^"\\\n]{1,60})"')
    code = re.compile(rf"(?:{CLASS_CONTEXT.pattern})|\b(?:setAttribute|run|ccLabel|{_CODE_CALLS})\([^()]*$")
    choices = {}
    for name, src in webui_sources().items():
        if not name.endswith(".js") or name == "i18n.js":
            continue
        for m in pair.finditer(src):
            texts = tuple(x for x in m.groups() if re.search(r"[A-Za-z]{2}", x))
            if len(texts) == 2 and not code.search(src[max(0, m.start() - 80):m.start() + 1]):
                choices.setdefault(texts, f"{name}:{src.count(chr(10), 0, m.start()) + 1}")
    missing = set(untranslated({x for texts in choices for x in texts}))
    odd = [f"{where} {list(texts)}" for texts, where in choices.items() if len({x in missing for x in texts}) == 2]
    assert not odd, f"{len(odd)} choices with one text translated: " + "; ".join(odd[:8])


def test_words_put_into_a_sentence_are_translated_first():
    """tf() puts its values in as they are, so words that go into a translated sentence as a value are t()'d where
    they're made: "Checked {when}" with "just now", "held at {held}" with "a picked version", "also adds {names}"
    with the shader loader, "Back to {back}" with the page's name (#527)."""
    src = "".join(webui_sources().values())
    for text in ("just now", "a picked version", "a shader loader (Iris)"):
        assert src.count(f'"{text}"') == src.count(f't("{text}")') > 0, text
    assert re.search(r'const back = t\(\{ setup: "setup",[^;]*\|\| "the page"\);', src)


def test_no_english_is_joined_to_a_value():
    """English joined with + to something that isn't more of the same text (a value, a t() call, a choice) is never
    translated: the whole is looked up, and matches nothing ("The server stays on Minecraft 1.21. " + "You can wait
    longer…"). Each piece is t() or tf(), or the sentence is whole."""
    string = re.compile(r'"((?:[^"\\]|\\.)*)"')
    code = re.compile(r"^[\w./:#?&=%,;()\[\]'+-]*$|^\s*[a-z][a-z0-9-]*( [a-z][a-z0-9-]*)*\s*$|^data:")
    found = []
    for name, src in webui_sources().items():
        if not name.endswith(".js"):
            continue
        for m in string.finditer(src):
            text = m.group(1)
            if not re.search(r"[A-Za-z]{2,}", NAMES_ONLY.sub("", text)) or code.match(text):
                continue
            before, after = src[max(0, m.start() - 200):m.start()].rstrip(), src[m.end():m.end() + 200].lstrip()
            if before.endswith(("t(", "tf(", "? ", "?")) and re.search(r"\b(?:t|tf)\([^()\"]{0,80}\?\s*$", before):
                continue  # t(on ? "…" : "…"): a whole text picked, then translated
            joined = (after.startswith("+") and not after.startswith("++") and not after[1:].lstrip().startswith('"')) or \
                (before.endswith("+") and not before.endswith("++") and not before[:-1].rstrip().endswith('"')) or \
                bool(re.search(r"\+\s*\([^()\"]{0,120}\?\s*(?:\"(?:[^\"\\]|\\.)*\"\s*:\s*)?$", before))
            if joined:
                found.append(f"{name}:{src.count(chr(10), 0, m.start()) + 1} {text[:50]!r}")
    assert not found, f"{len(found)} English texts joined to a value: " + "; ".join(found[:8])


def _block_end(src: str, i: int, enclosing: bool = False) -> int:
    """Where the function body starting at i ends: its { block, or an arrow's expression (to a , ; or closing
    bracket at its own depth). enclosing: where the block that i is in ends."""
    while i < len(src) and src[i].isspace():
        i += 1
    block, depth, quote = src[i:i + 1] == "{" and not enclosing, 0, None
    while i < len(src):
        c = src[i]
        if quote:
            i += 2 if c == "\\" else 1
            quote = None if c == quote else quote
            continue
        if c in "\"'`":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth <= 0 and (block or depth < 0):
                return i
        elif c in ",;" and depth == 0 and not block and not enclosing:
            return i
        i += 1
    return i


def test_t_is_the_translator_where_it_is_called():
    """A function whose parameter is named t (a test run, a time), or a block with a const or let named t, can't call
    t() inside: it calls that value, and the page stops with "t is not a function". The tester's result did that once,
    while being translated (#504)."""
    fn = re.compile(r"function\s*[\w$]*\s*\(([^()]*)\)\s*(?=\{)|\(([^()]*)\)\s*=>|(?<![\w$.])([\w$]+)\s*=>")
    found = []
    for name, src in webui_sources().items():
        if not name.endswith(".js"):
            continue
        for m in fn.finditer(src):
            params = next(g for g in m.groups() if g is not None)
            if "t" not in {p.split("=")[0].strip().lstrip(".") for p in params.split(",")}:
                continue
            body = src[m.end():_block_end(src, m.end())]
            for c in re.finditer(r"(?<![\w$.])t\(", body):
                found.append(f"{name}:{src.count(chr(10), 0, m.end() + c.start()) + 1}")
        for m in re.finditer(r"\b(?:const|let|var)\s+t\s*=", src):  # (to the end of the block it's in)
            body = src[m.end():_block_end(src, m.end(), enclosing=True)]
            for c in re.finditer(r"(?<![\w$.])t\(", body):
                found.append(f"{name}:{src.count(chr(10), 0, m.end() + c.start()) + 1}")
    assert not found, "t() called where t is a parameter or a local: " + ", ".join(found)


def _top_level_keys(obj: str) -> set[str] | None:
    """The keys of an object literal's text ({ name, n: x.length } -> {"name", "n"}; None: one can't be read)."""
    keys, depth, quote, part = set(), 0, None, ""
    for c in obj + ",":
        if quote:
            quote = None if c == quote else quote
        elif c in "\"'`":
            quote = c
        elif c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
        if c == "," and depth == 0 and not quote:
            part = part.strip()
            m = re.match(r'"?([\w$]+)"?\s*(?::|$)', part)
            if part and not m:
                return None  # (...spread)
            if m:
                keys.add(m.group(1))
            part = ""
        else:
            part += c
    return keys


def test_tf_has_a_value_for_every_blank():
    """tf("Remove {name}?", { name }) leaves a blank with no value as it is: "Remove {name}?" on the page. Each
    tf() with its text written out (or picked: one ? "…" : "…") has a value for every blank, and none left over."""
    string = r'"((?:[^"\\]|\\.)*)"'
    call = re.compile(r"\btf\(\s*(?:[^\"(),]{1,80}\?\s*" + string + r"\s*:\s*)?" + string + r"\s*,\s*\{")
    found, checked = [], 0
    for name, src in webui_sources().items():
        for m in call.finditer(src):
            depth, j, quote = 0, m.end() - 1, None
            while j < len(src):  # (to the object's closing brace)
                c = src[j]
                if quote:
                    j += 2 if c == "\\" else 1
                    quote = None if c == quote else quote
                    continue
                quote = c if c in "\"'`" else None
                depth += c in "{([" and 1 or -(c in "})]")
                if depth == 0:
                    break
                j += 1
            keys = _top_level_keys(src[m.end():j])
            if keys is None:
                continue
            checked += 1
            texts = [x for x in m.groups() if x is not None]
            blanks = [set(re.findall(r"\{(\w+)\}", x)) for x in texts]
            if any(b - keys for b in blanks) or keys - set().union(*blanks):
                found.append(f"{name}:{src.count(chr(10), 0, m.start()) + 1} {texts[-1][:50]!r} has {sorted(keys)}")
    assert checked > 250, checked
    assert not found, f"{len(found)} tf() with blanks and values that differ: " + "; ".join(found[:8])


def test_text_built_with_values_is_found():
    """(the check above finds text as h() or a message box is given it, and leaves the rest)"""
    from js_templates import h_templates
    src = ('h("p", {}, `Java ${v} is on`); h("p", { title: `Stop ${x}` }, [`${n} mods`]);\n'
           'const a = `not ${h} in h`; h("a", { href: `/api/${id}` }, f(`inside ${x} f`));\n'
           'h("p", {}, x ? `a ${b ? `c ${d}` : "e"}` : null, 6 / 2 > 1 ? "x" : `y ${z} / 2`);\n'
           'toast(`Removed ${n}.`, true); ask(`Stop ${s}?` + "\\n\\nSure?", { ok: `no ${z}` });\n'
           'act(() => api(`/api/${id}`), `Starting ${s}…`); askText(`To ${p}:`); undoToast(x ? `Gone ${y}` : "z");\n'
           'note.textContent = `Port ${p} is free.`; el.title = `About ${y}`; b.setAttribute("aria-label", `${n}\'s folder`);\n'
           'b.setAttribute("data-fkey", `${id}:folder`); el.href = `/x/${id}`;')
    assert [(w, b) for _, b, w in h_templates(src)] == [
        ("text", "Java ${v} is on"), ("title", "Stop ${x}"), ("text", "${n} mods"),
        ("text", 'a ${b ? `c ${d}` : "e"}'), ("text", "y ${z} / 2"),
        ("toast", "Removed ${n}."), ("ask", "Stop ${s}?"), ("act", "Starting ${s}…"), ("askText", "To ${p}:"),
        ("undoToast", "Gone ${y}"), ("textContent", "Port ${p} is free."), ("title", "About ${y}"),
        ("aria-label", "${n}'s folder")]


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


FILLED = {  # text as the panel shows it, filled in -> what must survive into every translation
    "Sharing on port 8766.": "8766",
    "Server is up (Minecraft 26.1)": "26.1",
    "Server crashed (out of memory); restarting.": "out of memory",
    "Updated: Minecraft 26.1.1": "Minecraft 26.1.1",
    "The control panel is on the internet at https://ab-cd.trycloudflare.com": "https://ab-cd.trycloudflare.com",
    "Minecraft 1.21.1 with fabric 0.16.5, 4 GB of memory.": "fabric 0.16.5",
    "This code works once, for 4:59 more.": "59",
    "Removed Helper1179.": "Helper1179",
    "Same Wi-Fi or local network (192.168.1.20)": "192.168.1.20",
    "Mods on this server": "",
    "Show password": "",
    # The bell's messages from the server and from earlier pages (#497)
    "Minecraft 26.4 is out; waiting on: Terralith, FerriteCore": "Terralith, FerriteCore",
    "Server crashed (exit code 1); restarting.\n[09:31:34] [Server thread/INFO]: All chunks are saved": "[09:31:34] [Server thread/INFO]",
    "Modpack loaded: All the Mods 10 - ATM10": "All the Mods 10 - ATM10",
    "4 mod(s) must be downloaded from CurseForge by hand: see Manage Mods": "4",
    "26 of All the Mods 10 - ATM10's mods are only for players: they're in your friends' download": "All the Mods 10 - ATM10",
    "Starting point: New lands to explore.": "",
    # Messages made of parts, and the app's own words inside a blank (#500)
    "Removed Balm. The modpack stays selected, but leaving out one of its mods can change gameplay or break other "
    "pack mods. Craft Conductor still checks the final set before creating the server.": "Balm",
    "Found Structory in your Downloads folder. All the mods to download by hand are in.": "Structory",
    "Updated: Minecraft (new install) -> 1.21.1\nMinecraft (none) -> 1.21.1\nloader (none) -> 21.1.268\n+ Balm 1.0": "+ Balm 1.0",
    "Updated: mod updates for Minecraft 26.1": "26.1",
    "Server crashed (exit code 1); restarting.": "1",
    # The Java page's reasons, from java.py (#535), and a port, still translated by its loose entry (#534)
    "your own Java at C:\\Program Files\\Java\\jdk-21\\bin\\java.exe": "C:\\Program Files\\Java\\jdk-21\\bin\\java.exe",
    "this computer's java (Java 21)": "java",
    "Java 21 isn't on this computer ([java.versions] 21 = /opt/jdk is not there, or not Java), and downloads are off "
    "([java] auto_install = false)": "/opt/jdk",
    "TCP port 25565": "25565",
}
GONE = {  # ... and English words that must not be left in them
    "Removed Balm. The modpack stays selected, but leaving out one of its mods can change gameplay or break other "
    "pack mods. Craft Conductor still checks the final set before creating the server.": "modpack stays",
    "Found Structory in your Downloads folder. All the mods to download by hand are in.": "Downloads folder",
    "Updated: Minecraft (new install) -> 1.21.1\nMinecraft (none) -> 1.21.1\nloader (none) -> 21.1.268\n+ Balm 1.0": "none",
    "Updated: mod updates for Minecraft 26.1": "mod updates",
    "Server crashed (exit code 1); restarting.": "exit code",
    "Starting point: New lands to explore.": "New lands",
    "your own Java at C:\\Program Files\\Java\\jdk-21\\bin\\java.exe": "your own",
    "this computer's java (Java 21)": "this computer",
    "Java 21 isn't on this computer ([java.versions] 21 = /opt/jdk is not there, or not Java), and downloads are off "
    "([java] auto_install = false)": "not there",
}


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_filled_in_text_is_translated():
    """Text with a value in it ("Sharing on port 8766.") was English in every language: the entry
    with the blank ("Sharing on port {port}.") translates it, keeping the value (#491, #492)."""
    texts = [*FILLED, "Words no page has (42)"]
    r = subprocess.run(["node", str(Path(__file__).with_name("i18n_filled.cjs")), str(WEBUI), json.dumps(texts)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    for code, got in json.loads(r.stdout).items():
        for text, keep in FILLED.items():
            assert got[text] != text and keep in got[text], (code, text, got[text])
        for text, english in GONE.items():
            assert english not in got[text], (code, text, got[text])
        assert got["Words no page has (42)"] == "Words no page has (42)", code


def test_the_console_shows_lines_as_written():
    """h() translates text, and text with a value in it is translated now: a player's chat line
    like "5 players" would have been too. The console's lines go in as plain text."""
    js = (WEBUI / "app-cards.js").read_text(encoding="utf-8")
    line = js[js.index('h("div", { class: "cc-log-line "'):]
    line = line[:line.index("out.append(frag)")]
    assert "document.createTextNode(stamp ? l.text.slice(stamp[0].length) : l.text)" in line


def test_the_panel_translations_keep_their_placeholders():
    for code in web.LANGUAGES:
        for en, tr in translations(code).items():
            assert set(re.findall(r"\{\w+\}", en)) == set(re.findall(r"\{\w+\}", tr)), (code, en, tr)


def license_texts() -> list[str]:
    """The words About & updates shows from licenses.py: names, what each is for, licenses, services."""
    from craft_conductor import licenses
    d = licenses.as_dict()
    out = [x for k in ("runtime", "bundled", "development", "downloaded") for r in d[k] for x in (r["name"], r["use"], r["license"])]
    out += [x["name"] for x in d["services"]] + [x["url"] for x in d["services"] if not x["url"].startswith("http")]
    return list(dict.fromkeys(out))


def test_the_licenses_and_services_are_translated():
    """About & updates listed what each part is for and the services Craft Conductor talks to in English in every
    language: they come from licenses.py, and the page tests read only the scripts (#533). Words are translated;
    a name or a license's identifier alone (pytest, MIT, Apache-2.0) is the same in every language."""
    words = [x for x in license_texts() if " " in x and re.search(r"\b[a-z]{3,}\b", x)]
    assert len(words) > 40
    for code in web.LANGUAGES:
        tr = translations(code)
        missing = [x for x in words if x not in tr]
        assert not missing, (code, missing[:5])
    js = (WEBUI / "app-phone.js").read_text(encoding="utf-8")
    assert 'h("td", {}, t(x.name)), h("td", {}, x.license), h("td", { class: "muted" }, x.use)' in js
    assert 'h("span", { class: "grow" }, t(x.name))' in js


_RULES = {}


def i18n_rules() -> dict:
    """What tests/i18n_rules.cjs reports in each language (once)."""
    if not _RULES:
        texts = [*license_texts(), "Public IP lookups and the internet port test (ipify)",
                 "Allow flying (needed by some mods; or not)", "Turn on the port test of the router"]
        r = subprocess.run(["node", str(Path(__file__).with_name("i18n_rules.cjs")), str(WEBUI), json.dumps(texts)],
                           capture_output=True, text=True, encoding="utf-8", timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert r.returncode == 0, r.stderr
        _RULES.update(json.loads(r.stdout))
    return _RULES


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_blank_at_each_end_holds_values_not_sentences():
    """"{protocols} port {port}" ("TCP port 25565") has a blank at each end and one word between: it took in any
    sentence with " port " in it, and About & updates showed "puerto Public IP lookups and the internet test (…)"
    (#534). Such an entry fills its blanks with values (a number, a name, a list of names) or words that have
    their own translation: no whole text on the pages is taken apart by one ("TCP port 25565" still is translated:
    test_filled_in_text_is_translated)."""
    for code, got in i18n_rules().items():
        # ("{setting} must be between {min} and {max}" is filled with values; "the port must be between..." has its own,
        # as "that isn't a version of this modpack" does beside "{version} isn't a version of {pack}", and "this local file
        # has no verified build for the new Minecraft..." beside "{mod} has no {loader} build for {version}")
        loose = [x for x in got["loose"] if " must be between " not in x[0] and x[0] != "that isn't a version of this modpack"
                 and not x[0].startswith("this local file has no verified build for the new Minecraft; ")]
        assert loose == [], (code, loose[:5])


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_folder_in_a_sentence_is_put_in_its_place():
    """The Java page said "Tu propio Java a las C:\\…": " at " before a folder was translated alone, as a time of
    day (#535). The sentence is translated whole, and its elements (the bold name, the folder) go where the
    language puts them."""
    for code, got in i18n_rules().items():
        kinds = [k for k, _ in got["nodes"]]
        assert sorted(kinds) == ["code", "strong", "text"], (code, got["nodes"])
        between = "".join(x for k, x in got["nodes"] if k == "text")
        assert not re.search(r"\bat\b|a las", between), (code, between)
    js = (WEBUI / "app-backups.js").read_text(encoding="utf-8")
    assert '" at "' not in js and 'tfNodes("Java {major} is already on this computer at {path}"' in js


DATA_TEXT = r"[\w$]+(?:\.[\w$]+|\[[^\]]+\])*\.(?:name|summary|description|author)"
DATA_CHILD = re.compile(rf"^(?:{DATA_TEXT}|(?:listNames|names)\(.*\))$|^`.*\$\{{\s*{DATA_TEXT}\b")


def test_names_from_data_are_shown_as_they_are():
    """h() translates text, so a name that's also a text on the pages ("A Minecraft server") or that fits an entry
    with a blank ("Adds {names}.") came out translated: a server in Settings → Connections ("Un servidor de
    Minecraft"), the Java page's "also used by", Modrinth's description of a mod ("Añade a mod menu to view…")
    (#509, #538, #540). A name, description or author from data goes into an element marked translate: "no"; the
    app's own words sent as data (a role, a license row) are put through t() on purpose."""
    from webui_calls import h_calls
    found = []
    for name, src in webui_sources().items():
        if name.endswith(".js"):
            found += [f"{name}:{c.line} {c.tag} {ch[:60]}" for c in h_calls(src) if 'translate: "no"' not in c.attrs
                      for ch in c.children if DATA_CHILD.match(ch)]
    assert not found, found[:10]
    # (and the scan sees them: the mod browser's descriptions, the Servers card's name)
    calls = [c for c in h_calls((WEBUI / "app-world.js").read_text(encoding="utf-8")) if "m.summary" in c.children]
    assert calls and all('translate: "no"' in c.attrs for c in calls)
    site = (SITE / "join.js").read_text(encoding="utf-8")
    assert 'h("strong", {}, invite.name ? document.createTextNode(invite.name) : "Minecraft server")' in site


def test_every_job_is_shown_in_words():
    """A server's card said "Iniciando · start…": the job's own name, in English in every language, as were the
    top bar, the finished-job note, "{server}: {job} failed" and the server's "busy: … is running" (#537). Every
    name the server gives a job has its words in JOB_NAMES, and the pages show a job's name only through jobName()."""
    py = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "craft_conductor").glob("*.py"))
    names = set(re.findall(r'(?:\bsubmit|\b_job|\brun_job)\(\s*f?"([^"]+)"', py)) | set(re.findall(r'\.job = \{"name": "([^"]+)"', py))
    assert {"start", "backup", "update check", "moving its files", "scheduled backup", "install Java {major}"} <= names
    core = (WEBUI / "app-core.js").read_text(encoding="utf-8")
    table = dict(re.findall(r'"([^"]+)": "([^"]+)"', core[core.index("const JOB_NAMES"):core.index("function jobName")]))
    templated = {"install Java {major}": "Installing Java {major}", "update Craft Conductor to {version}": "Updating Craft Conductor to {version}",
                 "update Craft Conductor to {info['version']}": "Updating Craft Conductor to {version}"}
    assert not [n for n in names if n not in table and n not in templated], names
    for words in [*table.values(), *templated.values(), "Wait for this first: {job}…"]:
        assert words in core, words
        for code in web.LANGUAGES:
            assert words in translations(code), (code, words)
    assert "f\"busy: {self.d.job['name'] if self.d.job else 'another task'} is running\"" in py and '"another task"' in core
    shown = [line.strip() for name, src in webui_sources().items() if name.endswith(".js")
             for line in src.splitlines() if re.search(r"\b(?:job|last_job|j)\.name\b", line)
             and not re.search(r"jobName\((?:s\.)?(?:job|last_job|j)\.name\)|job\.name === |s\.job && s\.job\.name, ", line)]
    assert not shown, shown


# Lines of a job's message that are only values (the shared Java's "Java 21: 21.0.5+11"), shown as they are, or another
# job's message (why the update on the way up didn't go in), read where it's written; and the lines of the update that
# went in with Start, which are read where they're made (manager.py's Result.text).
JOB_VALUES = {"Java {v1}: {v2}", "started\n{v1}", "started\n{v1}\n{v2}", "updated and started\n{v1}",
              "it was up, then stop was used in its console or in the game, so it stays off\n{v1}"}
SENTENCE = re.compile(r"(?<=[.!?])(?<!e\.g\.) (?=[A-Z])")  # ("e.g. D:\\backups" is one sentence)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_every_message_a_job_ends_with_is_translated():
    """The note when a job was done read "Buscando actualizaciones: up to date (Minecraft 1.21.1)": the job in
    Spanish, its message in English, as were most of the messages a job ends with (#542). Every text a job can
    return (tests/job_messages.py reads them from the code) has an entry in every language, line by line and
    sentence by sentence as the page translates it, and the page's t() turns it, filled in, into that language."""
    from job_messages import job_messages
    found = job_messages()
    assert not found.unread, found.unread  # (a message the scan can't read: write it as a text, or lines of texts)
    assert {"up to date (Minecraft {v1})", "exported to {v1}", "kept your changes to {v1}"} <= set(found.texts)
    pages = "".join(webui_sources().values())  # (and the pages show it through t(): the note, and a failed job's notification)
    assert "t(s.last_job.message)" in pages and 't(j.message || "")' in pages
    skeleton = lambda s: re.sub(r"\{\w+\}", "{}", s)
    texts = [x for x in found.texts if x not in JOB_VALUES]
    for code in web.LANGUAGES:
        keys = {skeleton(k) for k in catalog(code)}
        missing = [(x, found.texts[x]) for x in texts for line in x.split("\n") for piece in SENTENCE.split(line)
                   if skeleton(piece) not in keys]
        assert not missing, (code, missing)
    samples = ["Alpha-1", "B-22", "C-333", "D-4444"]
    filled = {x: re.sub(r"\{v(\d)\}", lambda m: samples[int(m.group(1)) - 1], x) for x in texts}
    r = subprocess.run(["node", str(Path(__file__).with_name("i18n_filled.cjs")), str(WEBUI), json.dumps([*filled.values()])],
                       capture_output=True, text=True, encoding="utf-8", timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    for code, got in json.loads(r.stdout).items():
        for x, text in filled.items():
            out = got[text]
            assert out != text, (code, text)
            for v in samples[:x.count("{v")]:
                assert v in out, (code, text, out)  # (the values, as they are)
            # (none of the English around the values left: the entry for the whole text, not a shorter one's)
            assert not re.search(r"its files|copied to|look right|used from|passwords, keys|left out|be read", out), (code, text, out)


def _pieces(text):
    """What the page translates a message by: its lines, and each line's sentences (but not one that is only values)."""
    return [p for line in text.split("\n") for p in SENTENCE.split(line) if re.search(r"[A-Za-z]", re.sub(r"\{\w+\}", "", p))]


def _untranslated(texts, code):
    keys = {re.sub(r"\{\w+\}", "{}", k) for k in catalog(code)}
    has = lambda p: re.sub(r"\{\w+\}", "{}", p) in keys
    return [x for x in texts if not has(x) and not all(map(has, _pieces(x)))]


NAMES = {"craft", "conductor", "minecraft", "playit", "gg", "discord", "geyser", "bedrock", "tailscale", "cloudflare",
         "windows", "java", "eula", "tcp", "udp", "tps", "ip", "gb", "whitelist", "dashboard", "fabric", "quilt", "neoforge",
         "forge", "paper", "modrinth", "curseforge", "hangar", "mojang", "bluemap", "dynmap", "google", "drive", "dropbox",
         "onedrive", "apple", "mozilla", "microsoft", "github", "homebrew", "brew", "cloudflared", "sudo",
         "reset", "token"}  # (Reset Token: a button on Discord's own page)
SAMPLES = ["Alpha-1", "B-22", "C-333", "D-4444", "E-55555", "F-666666"]  # what the blanks are filled in with


def _english_left(text, out) -> str | None:
    """Three English words in a row of ``text`` that are still in ``out``, two of them not names (German says "in Craft
    Conductor" too); None when there are none. Commands, addresses, files, settings and the buttons of other programs
    ("Create Custom Profile → Import") stay as they are."""
    words = re.findall(r"[A-Za-z']+", re.sub(r"Create Custom Profile|Create an instance|\{[^{}]*\}|`[^`]*`|\[[^\]]*\]|\S*[._/\\=]\w\S*", " ", text))
    for i in range(len(words) - 2):
        three = words[i:i + 3]
        if sum(w.lower() not in NAMES for w in three) >= 2 and re.search(r"\b" + r"\W+".join(map(re.escape, three)) + r"\b", out):
            return " ".join(three)
    return None


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_every_notice_and_answer_from_the_server_is_translated():
    """With Español picked, the bell said "The whitelist of v0.31.4 test 1200 is now on, because it can be reached from
    the internet (...)" and the note after choosing playit.gg "Friends outside join through playit.gg": what the server
    writes itself had no entries (#549). Every notice a server sends to the bell, every answer's message the page shows,
    and what else the server says on a page (why it stopped, the computer's warnings, what makes it lag, how an update's
    or the mods' test went, a friend's setup: #550), as tests/server_texts.py reads them from the code, has an entry in
    every language, line by line and sentence by sentence as the page translates it, and the page's t() turns it, filled
    in, into that language."""
    from server_texts import server_texts
    found = server_texts()
    assert not found.unread, found.unread  # (one the scan can't read: write it as texts, or see server_texts.NOT_TEXTS)
    texts = {**found.notices, **found.replies, **found.shown}
    assert {"The whitelist of {v1} is now on, because it can be reached from the internet ({v2}). Add your friends on the Players page.",
            "Friends outside join through playit.gg", "{v1} asks to join: allow them on the Players page in Craft Conductor.",
            "whitelist enabled", "banned IP {v1}", "The server ran out of memory", "Only {v1} of disk space left",
            "The biggest cost: {v1}.", "It fell behind {v1} times.", "Setting up Minecraft {v1} for {v2}"} <= set(texts)
    pages = "".join(webui_sources().values())  # (shown through t(): a note, and the bell's items through h())
    assert 'h("span", {}, t(short))' in pages and "String(i.text)" in pages
    for code in web.LANGUAGES:
        missing = [(x, texts[x]) for x in _untranslated(texts, code)]
        assert not missing, (code, missing)
    worded = [x for x in texts if _pieces(x)]  # (not one that's only values: the folder move's error, made a sentence)
    filled = {x: re.sub(r"\{v(\d)\}", lambda m: SAMPLES[int(m.group(1)) - 1], x) for x in worded}
    for code, got in _in_each_language(filled.values()).items():
        for x, text in filled.items():
            out = got[text]
            if x in ("Desktop", "Documents", "Downloads"):  # (the folder has the same name in some languages)
                continue
            assert out != text, (code, text)
            for v in SAMPLES[:x.count("{v")]:
                assert v in out, (code, text, out)  # (the values, as they are)
            assert _english_left(x, out) is None, (code, text, out)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_check_my_setup_is_in_the_language_picked(monkeypatch):
    """Check my setup was in English in every language, but for a few words (#602): the lines it really makes, a port's
    server name and a mod's name kept, and each function of doctor.py that makes one is read by the scan above."""
    import ast
    from craft_conductor import doctor, modcheck
    from server_texts import SHOWN
    source = ast.parse(Path(doctor.__file__).read_text(encoding="utf-8"))
    makes = {f.name for f in source.body if isinstance(f, ast.FunctionDef)
             for n in ast.walk(f) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Check"}
    assert makes == set(SHOWN["doctor.py"])

    game = {"port": 25565, "label": "A Minecraft server (Minecraft)", "allowed": True, "blocked": False, "by": "program"}
    downloads = {"port": 8766, "label": "friends' downloads", "allowed": True, "blocked": False, "by": "port"}
    checks = [doctor.firewall_check({"on": on, "network": network, "ports": ports}) for on, network, ports in (
        (False, "Public", []), (True, "Private", [game, downloads]),
        (True, "Domain", [{**game, "allowed": False}, {**downloads, "allowed": False}]),
        (True, "Public", [{**game, "allowed": False, "blocked": True}]))]

    class Site:
        def get_json(self, *a, **k):
            return {"reachable": False}
    checks += [doctor.internet_check(Site(), 25565, True), doctor.playit_internet_check("name.gl.joinmc.link", 25565)]
    mod = lambda name, *needs: modcheck.ModInfo(name.lower(), "1.0", name, file="x.jar", depends=list(needs))  # noqa: E731
    dep = modcheck.Dep
    problems = modcheck.check([mod("Balm", dep("nothere", [">=2.0"])), mod("Create Deco", dep("balm", ["<1.0"])),
                               mod("Iris", dep("minecraft", ["~1.21"])), mod("Xaero", dep("balm", ["*"], kind="breaks")),
                               mod("Lithium", dep("java", [">=99"])), mod("Sodium", dep("fabricloader", [">=9 <10"]))],
                              loader="fabric", minecraft="26.1", loader_version="0.17.0", java_major=25, side="server")
    assert len(problems) == 6, problems
    texts = {x for c in checks for x in (c.title, *c.detail.split("\n"), c.fix, c.action_label) if x} | {p.text for p in problems}
    texts.remove("Windows Firewall")  # (its name, also in Hindi)
    keep = ["A Minecraft server", "Create Deco", "name.gl.joinmc.link", "25565", "8766"]
    for code, got in _in_each_language(texts).items():
        for text in texts:
            assert got[text] != text and _english_left(text.replace("A Minecraft server", ""), got[text]) is None, (code, text, got[text])
            assert "friends' downloads" not in got[text] and "calls it" not in got[text] and " or later" not in got[text], (code, got[text])
            for name in keep:
                assert (name in text) == (name in got[text]), (code, text, got[text])
    assert 'c.detail.split("\\n")' in (WEBUI / "app-cards.js").read_text(encoding="utf-8")  # (each line translated by itself)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_mods_name_of_several_words_is_kept_and_what_is_needed_of_it_translated():
    """"Waystones 1.0 braucht Cloth Config older than 1.0" and "Cloth nur Config 1.21": where the name ends was taken for
    its first space (#602). Each way modcheck.py says a range, beside names of several words, also ones that have such a
    word in them, and two choices ("2.0 or later or older than 1.0"), which stayed partly English."""
    from craft_conductor import modcheck
    names = ["Balm", "Cloth Config", "Only Hammers", "Any Craft", "Truth or Dare", "Newer Than Life", "Exactly Right 2"]
    needs = [("fabric", x) for x in (["<1.0"], ["<=1.0"], [">2.0"], [">=2.0"], ["2.0"], ["2.x"], ["~2.1"], [">=2.0", "<1.0"],
                                     ["<1.0", "~3.1", "7.x"], [">=1 <1.4", ">=5"], [">=9 <10"])]
    needs += [("neoforge", [x]) for x in ("[1.21,1.21.1)", "[2.0,)", "[2.0]", "[2.0,3.0)", "(,1.0],[2.0,)")]
    texts, ranges = {}, set()
    for loader, need in needs:
        said = modcheck.wanted(loader, need)
        each = [modcheck.wanted(loader, [x]) for x in need]
        assert said == " or ".join(each)
        ranges.update(each)
        for name in names:
            dep = modcheck.Dep("needed", need)
            mod = modcheck.ModInfo("waystones", "1.0", "Waystones", file="w.jar", depends=[dep])
            for there, key in (([], "{mod} needs {other} ({ranges}), which is missing."),
                               ([modcheck.ModInfo("needed", "1.5", name, file="n.jar")],
                                "{mod} needs {other} {ranges}, but {found} {have} is the one there.")):
                found = modcheck.check([mod, *there], loader=loader, minecraft="26.1", loader_version="1.0", side="server")
                assert len(found) == 1 and said in found[0].text, (loader, need, found)
                texts[found[0].text] = (key, name if there else "needed", each)
            texts[f"Waystones 1.0 needs {name} {said}, not 1.5."] = ("{mod} needs {other} {ranges}, not {have}.", name, each)
    got = _in_each_language({*texts, *ranges})
    for code in got:
        cat = catalog(code)
        for text, (key, name, each) in texts.items():
            for x in each:
                assert got[code][x] != x or re.match(r"[<>=(\[]", x), (code, x)  # (a range people say in no other way stays: ">=9 <10")
            wanted = got[code][each[-1]]
            for x in reversed(each[:-1]):
                wanted = cat["{range} or {ranges}"].format(range=got[code][x], ranges=wanted)
            assert got[code][text] == cat[key].format(mod="Waystones 1.0", other=name, ranges=wanted, have="1.5", found=name), (code, text)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_what_the_uninstaller_says_is_in_every_language():
    """The uninstaller's plan, its steps and its report, also the file it saves, were in English (#602). The server says
    them in the page's language: every text in uninstall.py is a phrase, each has its entry in every language, and the
    page's t() leaves one that's said already as it is."""
    from craft_conductor import uninstall
    from server_texts import server_texts
    found = server_texts()
    assert not found.unread, found.unread
    assert not found.unsaid, found.unsaid  # (write it as phrase("... {name} ...", name=...), or see server_texts.NOT_SAID)
    assert len(found.phrases) > 150 and "Craft Conductor uninstall report" in found.phrases
    # (the page tells a part it can't remove by "listed", in every language, and takes the word off)
    stays = {"listed: {what}", "listed for you: {what}", "{label}: {what}"}
    texts = {x for x in found.phrases if x and x not in stays}
    # Commands to type, and Windows' own names for its pages (German's Task Manager is Windows: Task-Manager).
    as_is = (r"docker (rm|rmi|volume rm)\b( -f)?( craft-conductor)?|Remove-NetFirewallRule -Group 'Craft Conductor'"
             r"|Windows: Settings > Apps|Windows: Task Manager|Windows Security, Firewall & network protection, Advanced settings, Inbound Rules")
    said = {}
    for code in web.LANGUAGES:
        cat = catalog(code)
        for x in texts:
            blanks = re.findall(r"\{(\w+)\}", x)
            assert x in cat, (code, x, found.phrases[x])
            assert sorted(blanks) == sorted(re.findall(r"\{(\w+)\}", cat[x])), (code, x, cat[x])
            text = uninstall.phrase(x, **dict(zip(dict.fromkeys(blanks), SAMPLES)))
            out = text.said(cat)
            assert out != text or x == "Tailscale Serve" or " " not in x, (code, x)  # ("Backups", in Portuguese too)
            assert _english_left(re.sub(as_is, "", x), out) is None, (code, x, out)
            assert all(v in out for v in SAMPLES[:len(set(blanks))]), (code, x, out)
            said.setdefault(code, set()).add(out)
    got = _in_each_language({x for texts in said.values() for x in texts})
    for code, texts in said.items():
        changed = [(x, got[code][x]) for x in texts if got[code][x] != x]
        assert not changed, (code, changed[:3])


def test_an_error_with_hardly_a_word_never_costs_the_uninstallers_report():
    """The uninstaller looks for an error's text among the translations' texts with blanks, and an entry with numbered
    blanks ("{0} of {1}") stopped it, after everything had been deleted (#602)."""
    from craft_conductor import uninstall
    for code in web.LANGUAGES:
        cat = catalog(code)
        for e in (OSError(), TimeoutError(), RuntimeError("no"), KeyError("x"), RuntimeError("1 of 2")):
            assert uninstall.phrase("{path} couldn't be deleted ({why})", path="C:\\x", why=uninstall.why(e)).said(cat), (code, e)


def _in_each_language(texts, fn="t"):
    """What the page's t() (or another function of i18n.js) makes of each text, in each language."""
    texts, out = list(texts), {}
    for i in range(0, len(texts), 150):  # (a command line on Windows holds 32,000 characters)
        r = subprocess.run(["node", str(Path(__file__).with_name("i18n_filled.cjs")), str(WEBUI),
                            json.dumps(texts[i:i + 150]), fn],
                           capture_output=True, text=True, encoding="utf-8", timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert r.returncode == 0, r.stderr
        for code, got in json.loads(r.stdout).items():
            out.setdefault(code, {}).update(got)
    return out


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_labels_the_server_sends_are_translated():
    """Remote access & phones listed "Tailscale, secure (...): for the phone app" and "Your address (...)" in English in
    every language: web.py puts them in an answer's "label", which no test read (#563). Each label with words of its own
    has an entry in every language, and the page's t() turns it, filled in, into that language with its value as it is."""
    import ast
    labels = set()
    for node in ast.walk(ast.parse((ROOT / "src" / "craft_conductor" / "web.py").read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and key.value == "label" and isinstance(value, ast.JoinedStr):
                text = "".join(v.value if isinstance(v, ast.Constant) else "Alpha-1" for v in value.values)
                if re.search(r"[A-Za-z]{3,}", NAMES_ONLY.sub("", text.replace("Alpha-1", ""))):
                    labels.add(text)
    assert {"Home network (Alpha-1)", "Tailscale, secure (Alpha-1): for the phone app", "Your address (Alpha-1)"} <= labels
    for code, got in _in_each_language(labels).items():
        for text in labels:
            assert got[text] != text and "Alpha-1" in got[text], (code, text, got[text])


def test_the_choices_of_a_server_setting_are_translated():
    """A server's Settings called a world type "Single biome surface" in every language, made from Minecraft's own word for
    it, while the New server page has it translated as "Single biome" (#563). The page shows a world type by its name in
    WORLD_TYPES, and every other choice by its word; each has an entry in every language."""
    from craft_conductor import serverprops
    js = (WEBUI / "app-world.js").read_text(encoding="utf-8")
    table = js[js.index("const WORLD_TYPES"):js.index("// A project's links")]
    types = dict(re.findall(r'\["(minecraft:\w+)", "([^"]+)"', table))
    assert "p.choices.map((c) => h(\"option\", { value: c }, choice(c)))" in js and "WORLD_TYPES.find(([v]) => v === c)" in js
    choices = {p.key: p.choices for p in serverprops.PROPS if p.choices}
    assert set(choices["level-type"]) == set(types)
    shown = {types.get(c) or c.replace("_", " ").capitalize() for each in choices.values() for c in each}
    assert "Single biome" in shown and not any("surface" in x for x in shown)
    for code in web.LANGUAGES:
        missing = [x for x in shown if x not in translations(code)]
        assert not missing, (code, missing)


# The mod sites' categories, as their lists had them on 2026-12-21 ...
SITE_CATEGORIES = {
    "modrinth": "adventure cursed decoration economy equipment food game-mechanics library magic management minigame mobs "
                "optimization social storage technology transportation utility worldgen challenging combat kitchen-sink "
                "lightweight multiplayer quests modded realistic simplistic themed tweaks vanilla-like cartoon fantasy "
                "semi-realistic".split(),
    "curseforge": ["API and Library", "Addons", "Adventure and RPG", "Armor, Tools, and Weapons", "Automation", "Biomes",
                   "Bug Fixes", "Cosmetic", "CreativeMode", "Dimensions", "Education", "Energy",
                   "Energy, Fluid, and Item Transport", "Farming", "Food", "Genetics", "Horror", "Magic",
                   "Map and Information", "Miscellaneous", "Mobs", "Ores and Resources", "Performance", "Player Transport",
                   "Processing", "Redstone", "Server Utility", "Storage", "Structures", "Technology", "Twitch Integration",
                   "Utility & QoL", "World Gen", "Combat / PvP", "Expert", "Exploration", "Extra Large", "Hardcore",
                   "Map Based", "Mini Game", "Multiplayer", "Quests", "Sci-Fi", "Small / Light", "Tech"],
}
# ... and those that are names (of mods, mostly): the same in every language.
CATEGORY_NAMES = ["Applied Energistics 2", "Blood Magic", "Buildcraft", "CraftTweaker", "Create", "Farmer's Delight", "Forestry",
                  "FTB Official Pack", "Galacticraft", "Industrial Craft", "Integrated Dynamics", "KubeJS", "MCreator",
                  "ModJam 2025", "Refined Storage", "RLCraft", "Skyblock", "Thaumcraft", "Thermal Expansion",
                  "Tinker's Construct", "Twilight Forest", "Vanilla+"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_mod_categories_are_translated_and_names_kept():
    """The mod browser's categories were English in every language: they come from Modrinth, CurseForge and Hangar, and were
    marked as names (#563). The words are translated, a project's own ("game-mechanics") like the list's; a category named
    after a mod is kept: "Create" is one, and also the word on a button."""
    from craft_conductor.browse import Browser
    words = [*SITE_CATEGORIES["modrinth"], *SITE_CATEGORIES["curseforge"], *Browser.HANGAR_CATEGORIES]
    js = (WEBUI / "i18n.js").read_text(encoding="utf-8")
    table = js[js.index("const CATEGORY_WORDS"):js.index("function categoryText")]
    listed = json.loads("[" + table[table.index("[") + 1:table.index("]")].rstrip().rstrip(",") + "]")
    as_listed = {w if w in listed else re.sub("[_-]", " ", w).capitalize() for w in words}
    assert as_listed == set(listed) and len(listed) == len(set(listed)), as_listed ^ set(listed)
    for code in web.LANGUAGES:
        missing = [w for w in listed if w not in translations(code)]
        assert not missing, (code, missing)
    for code, got in _in_each_language([*words, *CATEGORY_NAMES], "categoryText").items():
        for w in words:
            assert got[w] == translations(code)[w if w in listed else re.sub("[_-]", " ", w).capitalize()], (code, w, got[w])
        for name in CATEGORY_NAMES:
            assert got[name] == name, (code, name, got[name])
    for name in ("app-world.js", "join.js"):  # (both mod browsers: the list, and a project's own)
        src = (WEBUI / name).read_text(encoding="utf-8")
        assert src.count("categoryText(c.name)") == 1 and src.count("categoryText(c))") == 1, name


def test_a_name_in_a_message_is_kept():
    """A server called "A Minecraft server" was translated inside a message the page put together ("La lista blanca de
    Un servidor de Minecraft..."): a value with spaces is translated, which is right for a reason in the message but not
    for a name (#551). A blank for a name ({server}, {player}, {mod}...) is filled in as it is."""
    text = ("The whitelist of A Minecraft server is now on, because it can be reached from the internet "
            "(playit.gg is chosen for friends outside).")
    r = subprocess.run(["node", str(Path(__file__).with_name("i18n_filled.cjs")), str(WEBUI), json.dumps([text])],
                       capture_output=True, text=True, encoding="utf-8", timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["es"][text] == ("La lista blanca de A Minecraft server está activada ahora, porque se puede acceder a él "
                               "desde internet (se eligió playit.gg para los amigos de fuera)."), got["es"][text]
    for code, outs in got.items():
        assert "A Minecraft server" in outs[text] and "chosen for friends" not in outs[text], (code, outs[text])


UNTRANSLATED_ERRORS = Path(__file__).with_name("i18n_untranslated_errors.json")


def test_error_messages_are_translated_or_listed():
    """The server's error messages, and those of the errors it passes on, are in every language (#550): the ones a
    language hasn't got yet are listed in tests/i18n_untranslated_errors.json (#549), and the list may only get
    shorter. A new error message needs its entries in every language; one translated, changed or gone comes off it."""
    from server_texts import server_texts
    errors = server_texts().errors
    assert "you don't have permission to do that on this server" in errors and len(errors) > 300
    left = sorted({x for code in web.LANGUAGES for x in _untranslated(errors, code)})
    listed = json.loads(UNTRANSLATED_ERRORS.read_text(encoding="utf-8"))
    new = [(x, errors[x]) for x in left if x not in listed]
    assert not new, ("translate these, in every language", new[:10])
    done = [x for x in listed if x not in left]
    assert not done, ("translated, changed or gone: take them off tests/i18n_untranslated_errors.json", done[:10])


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_error_messages_are_shown_in_the_language():
    """With Español picked, a red message still said "you don't have permission to do that on this server" (#550). Each
    error message that isn't on the list of those left, filled in as the server sends it, comes out of the page's t() in
    the language, with its values as they are."""
    from server_texts import server_texts
    listed = json.loads(UNTRANSLATED_ERRORS.read_text(encoding="utf-8"))
    # (a setting's name and another error's words, "tunnel.address: {v1}", is the same in most languages)
    texts = [x for x in server_texts().errors if x not in listed and _pieces(x) and not re.fullmatch(r"\w+\.[\w{}]+(: \{v\d\})?", x)]
    assert "you don't have permission to do that on this server" in texts and len(texts) > 150
    filled = {x: re.sub(r"\{v(\d)\}", lambda m: SAMPLES[int(m.group(1)) - 1], x) for x in texts}
    for code, got in _in_each_language(filled.values()).items():
        for x, text in filled.items():
            out = got[text]
            assert out != text and _english_left(x, out) is None, (code, text, out, _english_left(x, out))
            for v in SAMPLES[:x.count("{v")]:
                assert v in out, (code, text, out)  # (the values, as they are)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_reason_inside_an_error_is_translated():
    """An error often ends with another's words, or starts with a warning ("couldn't look up X: Mojang is busy right
    now..."): those are in the language too, not half of the message (#550)."""
    from craft_conductor import http, players, reach, upnp, webauth
    busy = http.HttpError("https://api.modrinth.com/v2/project/x", 503, "HTTP 503").friendly
    texts = [f"couldn't look up 'Alpha_1': {players.MOJANG_BUSY}", f"couldn't reach Modrinth or Mojang: {busy}",
             f"couldn't check Alpha-1's required mods: {busy}", f"confirm first: {upnp.EXPOSURE_WARNING}",
             reach.WHITELIST_OFF_WARNING + " Turn the whitelist back on, or confirm that you want it off.",
             f"first set a strong password ({webauth.STRONG_RULES}): anyone on the internet can reach the sign-in page"]
    for code, got in _in_each_language(texts).items():
        for text in texts:
            assert _english_left(text, got[text]) is None, (code, text, got[text], _english_left(text, got[text]))


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_every_line_of_a_message_is_translated():
    """The page translated a message's later lines only by entries that start with words: one that started with a folder,
    a web address (#550) or a mod's name (#760) stayed in English. As did why an update that failed before isn't tried
    again by itself, and two things put right in one go."""
    from craft_conductor import http, manager, packupdate, planner
    from server_texts import server_texts
    busy = http.HttpError("https://cdn.modrinth.com/x.jar", None, "timed out").friendly
    errors = server_texts().errors
    later = [x for x, where in errors.items() if where.startswith("java.py")]
    assert len(later) > 10 and "delete it, or install Java {v2} yourself" in " ".join(later)
    texts = ["started\n" + re.sub(r"\{v(\d)\}", lambda m: SAMPLES[int(m.group(1)) - 1], x)
             for x in [*later, f"a mod's file couldn't be put back: {busy}"]]
    blamed = '. It looks like this mod is the problem: Alpha One (it failed to load: "at one.Alpha(A.java:12)")'
    for error in (":\n[main/ERROR]: Beta", ":\n", f"{blamed}:\n[main/ERROR]: {'Beta' * 90}"):
        why = manager.failure_reason(manager.UpgradeError("server did not finish starting" + error))
        texts.append(f"it failed ({why}); update manually to try again")
    # A reason with a list of mods, inside a longer message: the sentence before it stayed in English (#626).
    texts += [f"{said}: server did not finish starting. {why}:"
              for said in ("Update failed and was rolled back (mod updates for Minecraft 1.21.1)",
                           "The previous version also failed to start", "The server also failed to start again")
              for why in ("These mods look to blame: Alpha, Beta", "Needed mods aren't installed: Alpha, Beta",
                          "Alpha stopped the server")]
    texts += [f"it failed ({manager.INTERRUPTED}); update manually to try again",
              "Craft Conductor was stopped in the middle of something: the world was put back (replacing it had been interrupted).\n"
              "also: the update (mod updates for Minecraft 1.21.1) was interrupted, so the backup a-1.zip was put back. "
              "The world had changed since: as it was, it's in the backup b-2.zip",
              "could not prepare update (mod updates for Minecraft 1.21.1): the mods wouldn't start together: spark 1.10 needs "
              "Balm 2.0 or later, but Balm 1.0 is the one there.\nalso: owo 1.0 needs lithostitched (any version), which is missing.\n"
              "(and 2 more)\nChange the version of a mod, or remove it, in Manage Mods."]
    # Lines that start with a name, a number or a web address (#760).
    sets = packupdate._settings_said({"max-players": "12", "motd": "", "difficulty": "hard", "view-distance": "8"}, {})
    lib = planner.Blocker("lib", "Lib", "no build", True)
    lib.chain, lib.cause = ["Alpha", "Lib"], "Lib has no fabric build for 1.21.1"
    slow = http.HttpError("https://api.adoptium.net/x", None, "timed out").friendly
    named = [manager.still_there(["Alpha"]), manager.still_there(["Alpha", "Beta"]), *sets, slow, "Alpha stopped the server",
             lib.explain("1.21.1", "fabric"), "1 mod(s) added, 2 removed, 3 moved to the pack's new file"]
    later_lines = [(x, f"started\n{x}") for x in named]
    texts += [x for _, x in later_lines]
    refused = [x for x, where in errors.items() if where.startswith("web.py") and "wouldn't start" in x]
    assert len(refused) == 4 and all(": {v1}\n" in x for x in refused)  # (in brackets, without its full stop, the reason had no entry)
    texts += [x.replace("{v1}", "spark 1.10 needs lithostitched (1.4 or later), which is missing.") for x in refused]
    for code, got in _in_each_language(texts).items():
        for text in texts:
            assert got[text] != text and _english_left(text, got[text]) is None, (code, text, got[text])
        for line, text in later_lines:
            assert not got[text].endswith("\n" + line), (code, line)
        assert "Difficulty" not in got["started\nDifficulty: the modpack sets hard."], code


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_lines_about_a_modpacks_own_settings():
    """"Kick {name}" took in the whole line of a setting whose name begins with Kick, and a value ("Hard", "On") stayed in
    English; the server's own name isn't one of the app's words, whatever it is (#832)."""
    from craft_conductor import serverprops, setup
    labels = [*(p.label for p in serverprops.BY_KEY.values()), *setup.BASICS.values()]
    assert sum(x.startswith("Kick ") for x in labels) == 2
    own, sets, both = ("{setting}: the modpack has its own.", "{setting}: the modpack sets {now}.",
                       "{setting}: the setup page had {chosen}, the modpack sets {now}.")
    cases = [(own, {"setting": x}) for x in labels] + [(sets, {"setting": x, "now": "12"}) for x in labels] + [
        (sets, {"setting": "Difficulty", "now": "Hard"}), (sets, {"setting": "Enable command blocks", "now": "On"}),
        (sets, {"setting": "World type", "now": "Large biomes"}), (both, {"setting": "Game mode", "chosen": "Survival", "now": "Creative"}),
        (both, {"setting": "Enable command blocks", "chosen": "On", "now": "Off"}), (sets, {"setting": "Server name", "now": "Hard"}),
        (both, {"setting": "Server name", "chosen": "Survival", "now": "Large biomes"})]
    lines = [re.sub(r"\{(\w+)\}", lambda m: v[m[1]], x) for x, v in cases]
    for code, got in _in_each_language([*lines, *("started\n" + x for x in lines)]).items():
        words = catalog(code)
        for (entry, v), line in zip(cases, lines):
            app = {k: words.get(x, x) if k == "setting" or v["setting"] != "Server name" else x for k, x in v.items()}
            want = re.sub(r"\{(\w+)\}", lambda m: app[m[1]], words[entry])
            assert got[line] == want and got["started\n" + line].split("\n")[1] == want, (code, line)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_short_entry_doesnt_take_in_a_sentence():
    """"added {x}", "removed {name} ({why})" or "{x} folder" took in any line of Activity that begins or ends with their words, and
    left the rest of it in English; and where a crash's details are was English in every language (#836)."""
    whole = ["added Balm to the players' mods too (they run on both sides)", "added My Mod.jar as a local mod (Craft Conductor won't update it)",
             "Updated the pack to A Pack 4.4.5 (0 mod(s) added, 0 removed, 5 moved to the pack's new file)", "moved backups to each server folder",
             "removed Riley from the control panel (signed out everywhere)", "nobody has a grant for the earlier old-club any more",
             "moved x.jar from the server's mods to players' mods",
             "the install worked, so the copy made before it (1.tar.gz) was removed: it was only there to put them back if the install failed"]
    done = ["Updated the pack to A Pack 4.4.5 (v4.4.5)", "Updated the pack to The Best Of The Rest", "added sodium", "added a-mod-of-mine.jar",
            "0 mod(s) added, 0 removed, 5 moved to the pack's new file", "the details are in C:\\logs\\1.txt",
            "The details are in C:\\logs\\1.txt (and Minecraft's own log, C:\\my server\\logs\\latest.log)"]
    for code, got in _in_each_language([*whole, *done, "started\n" + done[-1]]).items():
        assert [x for x in whole if got[x] != x] == [] and [x for x in done if got[x] == x] == [], code
        assert "C:\\my server\\logs\\latest.log" in got[done[-1]] and got["started\n" + done[-1]].split("\n")[1] == got[done[-1]], code


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_games_own_log_lines_stay_as_they_are():
    """Below a crash's message come the last lines of the game's log: an entry that starts with a name could take in
    any of them, so only one that says enough does, and none on a line that's plainly a log's (#760)."""
    lines = ["[12:00:00] [Server thread/INFO]: Alpha One joined.", "Alpha One joined.", "Alpha One left.",
             "[main/ERROR]: Alpha One stopped the server", "java.lang.IllegalStateException: Alpha One stopped the server",
             "Caused by: java.io.IOException: api.example.org took too long to answer; check your internet connection and try again",
             "at one.Alpha.main(Alpha.java:12) ~[?:?]", "Loading 3 mods", "All 12 chunks are saved", "Alpha: 12 changes",
             "Preparing spawn area: 84%", "Alpha One port 25565", "Alpha One removed", "Alpha One modpack", "12 players"]
    text = "started\n" + "\n".join(lines)
    for code, got in _in_each_language([text]).items():
        assert got[text] != text and got[text].split("\n")[1:] == lines, code


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_what_the_server_puts_together_is_translated():
    """A server's pages said "The biggest cost: mobs, animals... (cows 35.6%)" and "It worked, but 2 error(s) from mods" in
    English in every language: sentences put together from parts, some with our own words in a blank (#550). What the
    lag finder, a crash's explanation, an update's test and the update check really say comes out of the page's t() in
    the language, whole, and a mod's name in it stays as it is."""
    from craft_conductor import explain, lagfinder, planner, rehearsal
    texts, names = [], ["Just Enough Items (JEI)", "Cobblemon: Mega Showdown", "Dungeons and Taverns", "A Good Place"]

    def said(d):  # (each of an answer's sentences)
        texts.extend(d[k] for k in ("summary", "title", "why", "detail", "tip", "fix", "place", "label") if d.get(k))

    places = {"entities": [{"x": 120, "z": -8, "dimension": d, "count": 90, "types": [("minecraft:cow", 70), ("create:belt", 20)]}
                           for d in ("the Overworld", "the Nether", "the End")]}
    looks = [({kind: {"share": 35.6, "words": words, "types": [("minecraft:cow", 20.5), ("create:belt", 9.0)]}}, places)
             for kind, words in {k: w for k, w in lagfinder.KINDS.values()}.items()]
    for profile, found in [*looks, ({}, places), ({}, {})]:
        for tps, lag, paused in ((20.0, 0, False), (12.5, 3, False), (None, 0, True)):
            r = lagfinder.report(profile, found, tps, lag, paused=paused)
            said(r)
            for f in r["findings"]:
                said(f)
                texts.extend(f["places"])
    calm = {"started": True, "complaints": {"mods": [], "lag": {"count": 0}}, "tps_avg": 20.0}
    for result in ({"error": "the server stopped (see the last lines)"}, {}, calm, {**calm, "crashed": True}, {**calm, "tps_avg": 14.5},
                   {**calm, "complaints": {"mods": [{"errors": 2}], "lag": {"count": 3}}},
                   {**calm, "crashed": True, "error": "Minecraft used all the memory it was given and stopped."}):
        texts.append(rehearsal.verdict(result)[1])
    for lines in (["java.lang.OutOfMemoryError: Java heap space"], ["**** FAILED TO BIND TO PORT!"],
                  ["[Server thread/WARN]: Failed to load level.dat"], ["You need to agree to the EULA in order to run the server."]):
        said(explain.explain(lines))
    for name in names:
        chain = lambda *rest, **kw: planner.Blocker("modrinth:x", name, f"{[name, *rest][-1]} has no NeoForge build for Minecraft 1.21.1",
                                                    True, chain=[name, *rest], **kw)
        if ": " not in name:  # (after "Can't use Cobblemon: Mega Showdown" the reason starts at the first colon: French has a space there)
            texts.append(chain().explain("1.21.1", "neoforge"))
            texts.append(f"can't use {name}: {name} has no NeoForge build for Minecraft 1.21.1")
        texts.append(chain("Balm", "Flywheel", checked=["CurseForge", "Modrinth"]).explain("1.21.1", "neoforge"))
        texts.append(chain("Balm", checked=["Modrinth"], unchecked=["CurseForge couldn't be checked: no CurseForge API key "
                     "(Craft Conductor settings → CurseForge)"]).explain("1.21.1", "neoforge"))
        texts.append(f"can't use Balm: Balm has no NeoForge build for Minecraft 1.21.1\n"
                     f"can't use {name}: needs Balm: Balm has no NeoForge build for Minecraft 1.21.1")
    for code, got in _in_each_language(texts).items():
        for text in texts:
            said, out = text, got[text]
            for name in names:
                assert out.count(name) == said.count(name), (code, name, text, got[text])
                said, out = said.replace(name, "Alpha-1"), out.replace(name, "Alpha-1")
            assert out != said and _english_left(said, out) is None, (code, text, got[text], _english_left(said, out))


# A message put on the page as it is, on purpose: (script, message) -> why ...
AS_IT_IS = {
    ("app-people.js", "e.message"): "what the browser says is wrong in the file, in its own words",
    ("app-servers.js", "st.warning"): "made into a sentence, which h() translates",
}


def test_a_message_put_on_the_page_is_translated():
    """With Español picked, a wrong password's message was in English although it had its Spanish text: the page put
    err.message on the page itself, and only what goes through t() is translated (#550). Every place in the pages'
    scripts that sets an error's or an answer's message as an element's text, joins it to other text, or fills it into
    a sentence calls t() on it (h(), toast() and ask() do it themselves)."""
    from js_templates import untranslated_messages
    found = {}
    for name, src in webui_sources().items():
        for line, what in untranslated_messages(src) if name.endswith(".js") else []:
            found.setdefault((name, what), f"{name}:{line} {what}")
    new = [where for key, where in found.items() if key not in AS_IT_IS]
    assert not new, "put t() around: " + ", ".join(new)
    done = [key for key in AS_IT_IS if key not in found]
    assert not done, ("translated or gone: take them off the list", done)


def test_a_word_shown_by_itself_is_translated():
    """On a friend's page each launcher said "ready" or "failed", and the buttons "Resource packs" and "More mods", in every
    language (#550). A lower-case word h() shows by itself has an entry: the check of every text in the scripts
    takes such a word for code."""
    from js_templates import single_words
    assert single_words('h("b", {}, ok ? "ready" : "failed"); h("b", { class: "tag" }, x === "on" ? "yes" : null, f("code"));') == [
        (1, "ready"), (1, "failed"), (1, "yes")]
    shown = {(name, word): line for name, src in webui_sources().items() if name.endswith(".js") for line, word in single_words(src)}
    assert ("join.js", "ready") in shown and "`${icon} ${label}`" not in (WEBUI / "join.js").read_text(encoding="utf-8")
    for code in web.LANGUAGES:
        missing = [(*key, line) for key, line in shown.items() if key[1] not in translations(code)]
        assert not missing, (code, missing)


def test_messages_without_t_are_found():
    """(the check above finds a message where nothing translates it, and leaves the rest)"""
    from js_templates import untranslated_messages
    src = ('note.textContent = e.message; note.textContent = t(e.message); box.title = x ? err.message : "";\n'
           'toast(e.message, true); toast(`${m.name}: ${e.message}`, true); toast(`${m.name}: ${t(e.message)}`, true);\n'
           'h("p", {}, r.reason); h("p", {}, "✓ " + p.fixed); h("p", {}, "✓ " + t(p.fixed)); ask((e.message) + "\\n");\n'
           'tf("Failed: {a}", { a: job.error.message }); tf("Failed: {a}", { a: t(job.error.message || "") });\n'
           'list.map((x) => x.reason).join("; "); list.map((x) => t(x.reason)).join("; "); list.map((x) => x.reason);\n'
           'if (e.message === "x") go(); e.message = "x"; `${d.error ? "bad" : "ok"}`; api({ error: e.message });')
    assert untranslated_messages(src) == [(1, "e.message"), (1, "err.message"), (2, "e.message"), (3, "p.fixed"), (3, "e.message"),
                                          (4, "job.error.message"), (5, "x.reason")]


HELP_BUTTONS = ("Post to Discord", "Connect with SSH", "Check Minecraft")


def test_the_help_page_names_buttons_in_the_language():
    """The Help page's sentences kept three buttons' English names in every language ("Con Geyser activado, Post to
    Discord también ofrece…"), and its " or " between two names was English (#536)."""
    for code in web.LANGUAGES:
        tr = translations(code)
        left = [(en[:50], b) for en, x in tr.items() for b in HELP_BUTTONS if b in x]
        assert not left, (code, left[:3])
        assert tr.get("or") and tr["or"] != "or", code


def test_the_pages_own_labels_are_in_every_language():
    """The menu button on phones was "Toggle App Navigation" to a screen reader in every language (#566): what
    index.html itself says in a label, a title or an empty field has a translation."""
    html = (Path(web.__file__).with_name("webui") / "index.html").read_text(encoding="utf-8")
    words = set(re.findall(r'\b(?:aria-label|title|placeholder)="([^"]+)"', html)) - KEEP
    assert "Menu" in words and len(words) >= 5
    for code in web.LANGUAGES:
        missing = sorted(w for w in words if w not in translations(code))
        assert not missing, (code, missing)
