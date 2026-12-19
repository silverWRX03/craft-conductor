"""Template literals (`text ${value}`) given straight to h(), or to a message box, in the panel's scripts (#504).

h() translates the text it's given (t() in i18n.js), and so do ask(), askText(), toast() and undoToast() with their
message, but text built with values matches no translation: it was English in every language, or a value got
translated with the words around it ("A Minecraft server"). Such text is written with tf("text {value}", { value })
instead. This finds the template literals that are an argument of h() (its text: where = "text"), the value of a
title, aria-label or placeholder in its attributes (which h() translates too: where = that name), or the message
of one of those boxes (where = its name). Text set straight on an element is found too, as nothing translates it:
el.textContent, el.title or el.placeholder = `…`, or el.setAttribute("aria-label", `…`) (where = that name).

A small reader of JavaScript, enough for these scripts: it knows strings, comments, regular expressions and
templates (with templates inside their ${…}), and which call or bracket each template sits in.
"""
from __future__ import annotations

import re

TRANSLATED = ("title", "aria-label", "placeholder")  # (the attributes h() translates)
# (they translate their message: which argument it is)
MESSAGES = {"ask": 0, "askText": 0, "toast": 0, "undoToast": 0, "act": 1}
_BEFORE_A_REGEX = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "yield", "await"}


def _skip_string(src: str, i: int) -> int:
    q, j = src[i], i + 1
    while j < len(src) and src[j] != q:
        j += 2 if src[j] == "\\" else 1
    return j + 1


def _skip_regex(src: str, i: int) -> int:
    j, in_class = i + 1, False
    while j < len(src) and src[j] != "\n":
        c = src[j]
        if c == "\\":
            j += 2
            continue
        if c == "[":
            in_class = True
        elif c == "]":
            in_class = False
        elif c == "/" and not in_class:
            break
        j += 1
    j += 1
    while j < len(src) and src[j].isalpha():  # (its flags)
        j += 1
    return j


def string_literals(src: str) -> list[tuple[int, int]]:
    """Where each "…" and '…' string is in src, as (start, end): not in a comment or a regular expression (#527)."""
    found: list[tuple[int, int]] = []
    h_templates(src, every=True, literals=found)
    return found


def h_templates(src: str, spans: bool = False, every: bool = False, literals: list | None = None) -> list[tuple]:
    """[(line, the template's text, where)] for each template literal with a ${…} given straight to h() or a message
    box (with spans: and where it starts and ends in src; with every: the others too, where = ""). literals: a list
    to put where each string is (see string_literals)."""
    out: list[tuple[int, str, str]] = []
    stack: list[list] = []  # [kind ( [ { ${ `, the called name before a "(", commas so far, start]
    last, word = "", ""  # (the last thing in the code: a regex can follow an operator, not a value)
    i, n, in_template = 0, len(src), False
    while i < n:
        c = src[i]
        if in_template:
            if c == "\\":
                i += 2
            elif c == "`":
                start = stack.pop()[3]
                body = src[start + 1:i]
                where = _where(src, stack, start) or ("" if every else None)
                if where is not None and "${" in body:
                    out.append((src.count("\n", 0, start) + 1, body, where) + ((start, i + 1) if spans else ()))
                in_template = bool(stack) and stack[-1][0] == "`"
                last, word, i = "x", "", i + 1
            elif src.startswith("${", i):
                stack.append(["${", "", 0, i])
                in_template, last, word, i = False, "{", "", i + 2
            else:
                i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif c in "\"'":
            j = _skip_string(src, i)
            if literals is not None:
                literals.append((i, j))
            i, last, word = j, "x", ""
        elif c == "/" and (last == "" or last in "(,=:[!&|?{};+-*%<>~^" or word in _BEFORE_A_REGEX):
            i, last, word = _skip_regex(src, i), "x", ""
        elif c == "`":
            stack.append(["`", "", 0, i])
            in_template, i = True, i + 1
        elif c.isalnum() or c in "_$":
            m = re.match(r"[\w$]+", src[i:])
            word, last, i = m.group(0), "x", i + len(m.group(0))
        else:
            if c in "([{":
                m = re.search(r"([\w$.]+)\s*$", src[max(0, i - 60):i]) if c == "(" else None
                stack.append([c, m.group(1) if m else "", 0, i])
            elif c == "}" and stack and stack[-1][0] == "${":
                stack.pop()
                in_template = True
            elif c in ")]}" and stack and stack[-1][0] in "([{":
                stack.pop()
            elif c == "," and stack and stack[-1][0] in "([{":
                stack[-1][2] += 1
            if not c.isspace():
                last, word = c, ""
            i += 1
    return out


def _where(src: str, stack: list[list], start: int) -> str | None:
    """Where a template that starts at `start`, inside `stack`, goes in an h() call (None: not straight in one)."""
    # el.textContent = `…`, el.title = `…`, el.setAttribute("aria-label", `…`): shown as they are, nothing translates them
    m = re.search(r'(?:\.(textContent|title|placeholder)\s*=|setAttribute\(\s*"(aria-label|title|placeholder)"\s*,)\s*$',
                  src[max(0, start - 50):start])
    if m:
        return m.group(1) or m.group(2)
    if not stack:
        return None
    inner = stack[-1]
    outer = stack[-2] if len(stack) > 1 else None
    if inner[0] == "(" and inner[1] == "h" and inner[2] >= 2:
        return "text"  # h("p", {…}, …, `…`)
    if inner[0] == "(" and MESSAGES.get(inner[1]) == inner[2]:
        return inner[1]  # toast(`…`), ask(`…` + "…", {…}), act(() => …, `…`)
    if inner[0] == "[" and outer and outer[0] == "(" and outer[1] == "h" and outer[2] >= 2:
        return "text"  # h("p", {…}, [`…`, …])
    if inner[0] == "{" and outer and outer[0] == "(" and outer[1] == "h" and outer[2] == 1:
        m = re.search(r'(?:^|[{,\s])"?([\w-]+)"?\s*:\s*[^,:{}]*$', src[inner[3]:start])
        if m and m.group(1) in TRANSLATED:
            return m.group(1)  # h("button", { title: `…` })
    return None
