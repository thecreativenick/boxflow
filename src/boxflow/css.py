"""CSS parsing and selector matching.

Supported selectors: type, universal, #id, .class, [attr], [attr=value], [attr~=value],
compound selectors and the descendant (space) and child (>) combinators. Unsupported
selectors make the whole rule invalid, as the spec requires, instead of matching wrongly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .dom import Element


class SelectorError(ValueError):
    pass


@dataclass(frozen=True)
class Compound:
    tag: str | None = None  # None means "*"
    ids: tuple[str, ...] = ()
    classes: tuple[str, ...] = ()
    attrs: tuple[tuple[str, str, str | None], ...] = ()  # (name, op, value)

    def matches(self, el: Element) -> bool:
        if self.tag is not None and self.tag != el.tag:
            return False
        if any(el.id != i for i in self.ids):
            return False
        cls = el.classes
        if any(c not in cls for c in self.classes):
            return False
        for name, op, value in self.attrs:
            if name not in el.attrs:
                return False
            v = el.attrs[name]
            if op == "=" and v != value:
                return False
            if op == "~=" and value not in v.split():
                return False
        return True


@dataclass(frozen=True)
class Selector:
    # parts[0] is the leftmost compound; combinators[i] joins parts[i] and parts[i + 1].
    parts: tuple[Compound, ...]
    combinators: tuple[str, ...]
    text: str = field(default="", compare=False)

    @property
    def specificity(self) -> tuple[int, int, int]:
        a = sum(len(p.ids) for p in self.parts)
        b = sum(len(p.classes) + len(p.attrs) for p in self.parts)
        c = sum(1 for p in self.parts if p.tag is not None)
        return (a, b, c)

    def matches(self, el: Element) -> bool:
        return _match_from(self.parts, self.combinators, len(self.parts) - 1, el)


def _match_from(parts, combs, i, el) -> bool:
    if not parts[i].matches(el):
        return False
    if i == 0:
        return True
    comb = combs[i - 1]
    anc = el.parent
    if comb == ">":
        return anc is not None and _match_from(parts, combs, i - 1, anc)
    while anc is not None:  # descendant: try every ancestor (backtracking)
        if _match_from(parts, combs, i - 1, anc):
            return True
        anc = anc.parent
    return False


_IDENT = r"-?[_a-zA-Z][_a-zA-Z0-9-]*"
_TOKEN = re.compile(
    rf"(?P<ws>\s+)|(?P<comb>\s*>\s*)|(?P<tag>{_IDENT}|\*)|#(?P<id>[_a-zA-Z0-9-]+)"
    rf"|\.(?P<cls>{_IDENT})"
    rf"|\[\s*(?P<attr>{_IDENT})\s*(?:(?P<op>~?=)\s*(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'"
    rf"|(?P<bare>{_IDENT})))?\s*\]"
)


def parse_selector(text: str) -> Selector:
    s = text.strip()
    if not s:
        raise SelectorError("empty selector")
    parts: list[Compound] = []
    combs: list[str] = []
    cur: dict | None = None
    pending = None
    pos = 0
    while pos < len(s):
        m = _TOKEN.match(s, pos)
        if not m:
            raise SelectorError(f"unsupported selector syntax at {s[pos:]!r}")
        pos = m.end()
        kind = m.lastgroup if m.lastgroup in ("ws", "comb") else None
        if kind in ("ws", "comb"):
            if cur is None:
                raise SelectorError(f"combinator without a left side in {s!r}")
            if pending == " " or pending is None:
                pending = ">" if kind == "comb" else " "
            elif kind == "comb":
                raise SelectorError(f"two combinators in a row in {s!r}")
            continue
        if pending is not None:
            parts.append(_compound(cur))
            combs.append(pending)
            cur, pending = None, None
        if cur is None:
            cur = {"tag": None, "ids": [], "classes": [], "attrs": []}
        if m.group("tag") is not None:
            if cur["tag"] is not None or cur["ids"] or cur["classes"] or cur["attrs"]:
                raise SelectorError(f"type selector must come first in {s!r}")
            cur["tag"] = m.group("tag").lower()
            cur["star"] = m.group("tag") == "*"
        elif m.group("id") is not None:
            cur["ids"].append(m.group("id"))
        elif m.group("cls") is not None:
            cur["classes"].append(m.group("cls"))
        else:
            value = next((m.group(g) for g in ("dq", "sq", "bare") if m.group(g) is not None),
                         None)
            cur["attrs"].append((m.group("attr").lower(), m.group("op") or "", value))
    if pending == ">" or cur is None:
        raise SelectorError(f"selector ends with a combinator: {s!r}")
    parts.append(_compound(cur))
    return Selector(tuple(parts), tuple(combs), s)


def _compound(d: dict) -> Compound:
    tag = None if d.get("star") else d["tag"]
    return Compound(tag, tuple(d["ids"]), tuple(d["classes"]), tuple(d["attrs"]))


@dataclass
class Declaration:
    name: str
    value: str
    important: bool = False


@dataclass
class Rule:
    selectors: list[Selector]
    declarations: list[Declaration]


def parse_declarations(block: str) -> list[Declaration]:
    out = []
    for item in _split_top(block, ";"):
        if ":" not in item:
            continue
        name, value = item.split(":", 1)
        name, value = name.strip().lower(), value.strip()
        important = False
        m = re.search(r"!\s*important\s*$", value, re.I)
        if m:
            important, value = True, value[:m.start()].strip()
        if name and value:
            out.append(Declaration(name, value, important))
    return out


def parse_stylesheet(text: str) -> list[Rule]:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    rules = []
    pos = 0
    while True:
        open_ = text.find("{", pos)
        if open_ < 0:
            break
        close = _matching_brace(text, open_)
        prelude, body = text[pos:open_].strip(), text[open_ + 1:close]
        pos = close + 1
        if prelude.startswith("@"):
            continue  # at-rules (@media, @font-face) are skipped for now
        try:
            selectors = [parse_selector(p) for p in prelude.split(",")]
        except SelectorError:
            continue  # one bad selector drops the whole rule
        rules.append(Rule(selectors, parse_declarations(body)))
    return rules


def _matching_brace(text: str, open_: int) -> int:
    depth = 0
    for i in range(open_, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(text)


def _split_top(text: str, sep: str) -> list[str]:
    """Split on sep, but not inside parentheses or quotes (e.g. url(a;b), "x;y")."""
    parts, depth, quote, start = [], 0, None, 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts
