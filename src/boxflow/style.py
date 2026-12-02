"""The cascade: user-agent sheet + author sheets + inline styles -> computed values.

Order of precedence (CSS Cascade 4, without layers): important author declarations beat
normal ones; inside each group higher specificity wins, then later source order. Inline
`style` attributes act as specificity (1,0,0,0). After the cascade, inherited properties
take the parent's computed value when not set, and lengths in em/rem/% of font-size are
turned into px. Box lengths with % stay unresolved until layout knows the containing block.
"""

from __future__ import annotations

import re

from .css import Declaration, parse_declarations, parse_stylesheet
from .dom import Element, parse_html

UA_SHEET = """
html, address, blockquote, body, dd, div, dl, dt, fieldset, form, h1, h2, h3, h4, h5, h6,
header, footer, main, nav, section, article, aside, hr, ol, p, pre, ul { display: block }
head, style, script, title, meta, link { display: none }
li { display: list-item }
table { display: table } tr { display: table-row } td, th { display: table-cell }
body { margin: 8px }
p, blockquote, dl, ul, ol { margin-top: 1em; margin-bottom: 1em }
h1 { font-size: 2em; margin-top: 0.67em; margin-bottom: 0.67em; font-weight: bold }
h2 { font-size: 1.5em; margin-top: 0.83em; margin-bottom: 0.83em; font-weight: bold }
h3 { font-size: 1.17em; margin-top: 1em; margin-bottom: 1em; font-weight: bold }
ul, ol { padding-left: 40px }
b, strong, th { font-weight: bold }
pre { white-space: pre; font-family: monospace }
"""

INHERITED = {"color", "font-size", "font-family", "font-weight", "font-style", "line-height",
             "text-align", "white-space", "visibility", "letter-spacing", "word-spacing"}

INITIAL = {
    "display": "inline", "color": "canvastext", "font-size": "16px", "font-family": "serif",
    "font-weight": "400", "font-style": "normal", "line-height": "normal",
    "text-align": "start", "white-space": "normal", "visibility": "visible",
    "letter-spacing": "normal", "word-spacing": "0px", "position": "static",
    "float": "none", "box-sizing": "content-box", "width": "auto", "height": "auto",
    "min-width": "auto", "max-width": "none",
    **{f"margin-{s}": "0px" for s in ("top", "right", "bottom", "left")},
    **{f"padding-{s}": "0px" for s in ("top", "right", "bottom", "left")},
    **{f"border-{s}-width": "medium" for s in ("top", "right", "bottom", "left")},
    **{f"border-{s}-style": "none" for s in ("top", "right", "bottom", "left")},
}

SIDES = ("top", "right", "bottom", "left")
FONT_KEYWORDS = {"xx-small": 9, "x-small": 10, "small": 13, "medium": 16, "large": 18,
                 "x-large": 24, "xx-large": 32}
BORDER_KEYWORDS = {"thin": 1, "medium": 3, "thick": 5}
_LENGTH = re.compile(r"^(-?(?:\d+\.?\d*|\.\d+))(px|em|rem|%|pt)?$")


def expand_shorthand(d: Declaration) -> list[Declaration]:
    """margin/padding/border-width with 1-4 values -> four longhands."""
    for prop, fmt in (("margin", "margin-{}"), ("padding", "padding-{}"),
                      ("border-width", "border-{}-width"),
                      ("border-style", "border-{}-style")):
        if d.name == prop:
            vals = d.value.split()
            if not 1 <= len(vals) <= 4:
                return []
            top, right, bottom, left = {
                1: lambda v: (v[0],) * 4, 2: lambda v: (v[0], v[1], v[0], v[1]),
                3: lambda v: (v[0], v[1], v[2], v[1]), 4: lambda v: tuple(v),
            }[len(vals)](vals)
            return [Declaration(fmt.format(s), v, d.important)
                    for s, v in zip(SIDES, (top, right, bottom, left))]
    return [d]


class StyledDocument:
    def __init__(self, root: Element, author_css: str = ""):
        self.root = root
        css = author_css + "".join(
            el.text() for el in root.elements() if el.tag == "style")
        # (origin_rank, selector, declarations, order); UA = 0, author = 1
        self.rules = []
        order = 0
        for origin, sheet in ((0, UA_SHEET), (1, css)):
            for rule in parse_stylesheet(sheet):
                decls = [x for d in rule.declarations for x in expand_shorthand(d)]
                for sel in rule.selectors:
                    self.rules.append((origin, sel, decls, order))
                    order += 1
        self.computed: dict[int, dict[str, str]] = {}
        self._compute(root, None)

    def style(self, el: Element) -> dict[str, str]:
        return self.computed[id(el)]

    def cascaded(self, el: Element) -> dict[str, str]:
        """The winning declared value for every property set on el (before inheritance)."""
        candidates = []  # (sort key, declaration)
        for origin, sel, decls, order in self.rules:
            if sel.matches(el):
                for i, d in enumerate(decls):
                    candidates.append(((origin, (0,) + sel.specificity, order, i), d))
        if "style" in el.attrs:
            for i, d in enumerate(parse_declarations(el.attrs["style"])):
                for x in expand_shorthand(d):
                    candidates.append(((1, (1, 0, 0, 0), 1 << 30, i), x))

        def key(c):
            (origin, spec, order, i), d = c
            # Important author beats everything here; then normal author over UA.
            importance = 2 if d.important and origin == 1 else (1 if origin == 1 else 0)
            return (importance, spec, order, i)

        out: dict[str, str] = {}
        for _, d in sorted(candidates, key=key):
            out[d.name] = d.value
        return out

    def _compute(self, el: Element, parent: dict[str, str] | None):
        declared = self.cascaded(el)
        style: dict[str, str] = {}
        parent_fs = px(parent["font-size"]) if parent else 16.0
        root_fs = px(self.computed[id(self.root)]["font-size"]) if parent else 16.0
        names = set(INITIAL) | set(declared)
        # font-size first: em on other properties refers to this element's own font-size.
        order = ["font-size"] + sorted(n for n in names if n != "font-size")
        for name in order:
            value = declared.get(name)
            if value == "inherit" or (value is None and name in INHERITED) or \
                    (value == "unset" and name in INHERITED):
                value = parent[name] if parent else INITIAL.get(name, "")
            elif value is None or value in ("initial", "unset"):
                value = INITIAL.get(name, "")
            style[name] = self._absolutize(name, value, parent_fs, root_fs, style)
        self.computed[id(el)] = style
        for child in el.children:
            if isinstance(child, Element):
                self._compute(child, style)

    @staticmethod
    def _absolutize(name, value, parent_fs, root_fs, style):
        if name == "font-size":
            if value in FONT_KEYWORDS:
                return fmt_px(FONT_KEYWORDS[value])
            m = _LENGTH.match(value)
            if m:
                n, unit = float(m.group(1)), m.group(2) or ""
                base = {"em": parent_fs, "%": parent_fs / 100, "rem": root_fs, "px": 1,
                        "pt": 4 / 3, "": 1 if n == 0 else None}[unit]
                if base is not None:
                    return fmt_px(n * base)
            return fmt_px(parent_fs)  # invalid value: behaves as inherit
        if name.endswith("-width") and name.startswith("border-"):
            side = name.split("-")[1]
            if style.get(f"border-{side}-style", "none") in ("none", "hidden"):
                return "0px"
            if value in BORDER_KEYWORDS:
                return fmt_px(BORDER_KEYWORDS[value])
        m = _LENGTH.match(value)
        if m and name not in ("font-weight", "line-height"):
            n, unit = float(m.group(1)), m.group(2) or ""
            fs = px(style["font-size"])
            if unit == "em":
                return fmt_px(n * fs)
            if unit == "rem":
                return fmt_px(n * root_fs)
            if unit == "pt":
                return fmt_px(n * 4 / 3)
            if unit == "" and n == 0:
                return "0px"
        if name == "font-weight":
            return {"normal": "400", "bold": "700"}.get(value, value)
        return value


def px(value: str) -> float:
    if not value.endswith("px"):
        raise ValueError(f"not a px value: {value!r}")
    return float(value[:-2])


def fmt_px(n: float) -> str:
    n = round(n, 4)
    return f"{int(n)}px" if n == int(n) else f"{n}px"


def style_document(html: str, css: str = "") -> StyledDocument:
    return StyledDocument(parse_html(html), css)
