"""The page scripts' h("tag", {attrs}, ...children) calls, read well enough for tests: each call's tag, its attributes'
text and its children's texts (strings, template literals and nested brackets are skipped over as a whole)."""
from __future__ import annotations

import re
from typing import Iterator, NamedTuple


class Call(NamedTuple):
    line: int
    tag: str
    attrs: str
    children: list[str]


def _skip_string(src: str, i: int) -> int:
    """The index after the string, template literal or regex starting at src[i]."""
    q = src[i]
    i += 1
    while i < len(src):
        c = src[i]
        if c == "\\":
            i += 2
            continue
        if q == "`" and src.startswith("${", i):
            i = _close(src, i + 2, "}") + 1
            continue
        if c == q:
            return i + 1
        if c == "\n" and q in "\"'/":
            return i  # (not a string after all: a lone quote in a comment, a division)
        i += 1
    return i


def _close(src: str, i: int, end: str) -> int:
    """The index of the bracket that closes the one opened just before src[i]."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = [end]
    while i < len(src) and stack:
        c = src[i]
        if c in "\"'`":
            i = _skip_string(src, i)
            continue
        if c == "/" and src.startswith("//", i):
            i = src.find("\n", i)
            i = len(src) if i < 0 else i
            continue
        if c == "/" and re.search(r"[(,=:[!&|?{};]\s*$", src[max(0, i - 20):i]):
            i = _skip_string(src, i)  # a regex literal
            continue
        if c in pairs:
            stack.append(pairs[c])
        elif c == stack[-1]:
            stack.pop()
            if not stack:
                return i
        i += 1
    return i


def _split(args: str) -> list[str]:
    """Top-level comma-separated parts of an argument list."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(args):
        c = args[i]
        if c in "\"'`":
            i = _skip_string(args, i)
            continue
        if c == "/" and re.search(r"[(,=:[!&|?{};]\s*$", args[max(0, i - 20):i]):
            i = _skip_string(args, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append(args[start:i].strip())
            start = i + 1
        i += 1
    parts.append(args[start:].strip())
    return [p for p in parts if p]


H_CALL = re.compile(r'(?<![\w.$])h\(\s*"([\w.-]+)"\s*,')


def h_calls(src: str) -> Iterator[Call]:
    for m in H_CALL.finditer(src):
        end = _close(src, m.end(0) - len(m.group(0)) + m.group(0).index("(") + 1, ")")
        args = _split(src[m.start(0) + m.group(0).index("(") + 1:end])
        if len(args) < 2:
            continue
        yield Call(src.count("\n", 0, m.start()) + 1, m.group(1), args[1], args[2:])
