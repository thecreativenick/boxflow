"""A small DOM and an HTML tree builder on top of html.parser.

This is not a full HTML5 tree builder yet. It handles void elements, the common implied end
tags (p, li, dt/dd, tr/td/th, option) and builds html/head/body when they are missing,
which covers the test pages written so far.
"""

from __future__ import annotations

from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr"}
# Opening one of these closes an open <p>.
CLOSES_P = {"address", "article", "aside", "blockquote", "div", "dl", "fieldset", "footer",
            "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "main", "nav", "ol",
            "p", "pre", "section", "table", "ul"}
# tag -> tags whose open element is closed when this tag starts.
IMPLIED_CLOSE = {"li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "tr": {"tr", "td", "th"},
                 "td": {"td", "th"}, "th": {"td", "th"}, "option": {"option"}}
HEAD_TAGS = {"title", "meta", "link", "style", "script", "base"}


class Node:
    parent: "Element | None" = None


class Text(Node):
    def __init__(self, data: str):
        self.data = data

    def __repr__(self):
        return f"Text({self.data!r})"


class Element(Node):
    def __init__(self, tag: str, attrs: dict[str, str] | None = None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[Node] = []

    def append(self, child: Node) -> Node:
        child.parent = self
        self.children.append(child)
        return child

    @property
    def classes(self) -> list[str]:
        return self.attrs.get("class", "").split()

    @property
    def id(self) -> str | None:
        return self.attrs.get("id")

    def elements(self):
        """This element and every element below it, in document order."""
        yield self
        for c in self.children:
            if isinstance(c, Element):
                yield from c.elements()

    def find(self, tag: str) -> "Element | None":
        return next((e for e in self.elements() if e.tag == tag), None)

    def text(self) -> str:
        return "".join(c.data if isinstance(c, Text) else c.text() for c in self.children)

    def __repr__(self):
        return f"<{self.tag}{''.join(f' {k}={v!r}' for k, v in self.attrs.items())}>"


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Element("html")
        self.head = self.root.append(Element("head"))
        self.body: Element | None = None
        self.stack: list[Element] = [self.root]

    @property
    def cur(self) -> Element:
        return self.stack[-1]

    def ensure_body(self):
        if self.body is None:
            self.body = self.root.append(Element("body"))
            self.stack = [self.root, self.body]

    def close(self):
        super().close()
        self.ensure_body()

    def pop_until(self, tag: str):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_starttag(self, tag, attrs):
        attrs = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "html":
            self.root.attrs.update(attrs)
            return
        if tag == "head":
            self.head.attrs.update(attrs)
            self.stack = [self.root, self.head]
            return
        if tag == "body":
            if self.body is None:
                self.body = self.root.append(Element("body", attrs))
            self.stack = [self.root, self.body]
            return
        if tag in HEAD_TAGS and self.body is None:
            el = self.head.append(Element(tag, attrs))
            if tag not in VOID:
                self.stack = [self.root, self.head, el]
            return
        if self.cur is self.root or self.cur is self.head:
            self.ensure_body()
        if tag in CLOSES_P and any(e.tag == "p" for e in self.stack):
            self.pop_until("p")
        for closes in IMPLIED_CLOSE.get(tag, ()):
            if self.cur.tag == closes:
                self.stack.pop()
        el = self.cur.append(Element(tag, attrs))
        if tag not in VOID:
            self.stack.append(el)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.cur.tag == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag in ("html", "body", "head"):
            if tag == "head":
                self.stack = [self.root]
            return
        if tag == "p" and not any(e.tag == "p" for e in self.stack):
            self.ensure_body()
            self.cur.append(Element("p"))  # a stray </p> makes an empty <p>, like browsers
            return
        if any(e.tag == tag for e in self.stack[1:]):
            self.pop_until(tag)

    def handle_data(self, data):
        if self.cur.tag in ("html", "head"):
            if not data.strip():
                return
            self.ensure_body()
        if self.cur.children and isinstance(self.cur.children[-1], Text):
            self.cur.children[-1].data += data
        else:
            self.cur.append(Text(data))


def parse_html(source: str) -> Element:
    b = _Builder()
    b.feed(source)
    b.close()
    return b.root
