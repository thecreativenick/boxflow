import pytest

from boxflow import SelectorError, Text, parse_html, parse_selector, style_document


def test_tree_builder_implied_tags():
    root = parse_html("<title>t</title><p>one<p>two<ul><li>a<li>b</ul><br>tail")
    assert [c.tag for c in root.children] == ["head", "body"]
    body = root.find("body")
    assert [c.tag for c in body.children if not isinstance(c, Text)] == ["p", "p", "ul", "br"]
    assert [li.text() for li in body.find("ul").children] == ["a", "b"]
    assert root.find("head").find("title").text() == "t"
    assert body.children[-1].data == "tail"


def test_stray_end_p_and_entities():
    body = parse_html("<div>a &amp; b</p></div>").find("body")
    div = body.children[0]
    assert div.children[0].data == "a & b"
    assert div.children[1].tag == "p"


@pytest.mark.parametrize("sel,spec", [
    ("*", (0, 0, 0)), ("li", (0, 0, 1)), ("ul li", (0, 0, 2)), ("ul ol+li", None),
    ("#x", (1, 0, 0)), ("div.a.b", (0, 2, 1)), ("a[href]", (0, 1, 1)),
    ("body > div#main p.note", (1, 1, 3)),
])
def test_specificity(sel, spec):
    if spec is None:
        with pytest.raises(SelectorError):
            parse_selector(sel)
    else:
        assert parse_selector(sel).specificity == spec


def test_selector_matching_with_backtracking():
    root = parse_html('<div class="a"><section><div><p id="t" class="x y" data-k="v w">'
                      "</p></div></section></div>")
    p = root.find("p")
    for sel, ok in [
        ("div p", True), ("div > p", True), ("section > p", False),
        (".a div > p", True),  # first div tried is the inner one, which is not .a
        (".a > div > p", False), ("p.x.y#t", True), ("p.z", False),
        ("[data-k~=w]", True), ("[data-k=v]", False), ('[data-k="v w"]', True),
        ("body div section div p", True),
    ]:
        assert parse_selector(sel).matches(p) is ok, sel


def test_cascade_order_importance_and_inline():
    doc = style_document(
        '<p id="a" class="c" style="color: green">x</p><p class="c">y</p>',
        """
        #a { color: red }
        p.c { color: blue !important; margin: 1px 2px }
        p { color: purple; margin-top: 5px !important }
        .c { color: orange }
        """,
    )
    p1, p2 = [e for e in doc.root.elements() if e.tag == "p"]
    assert doc.style(p1)["color"] == "blue"  # !important beats inline style
    assert doc.style(p2)["color"] == "blue"
    assert doc.style(p1)["margin-top"] == "5px"
    assert doc.style(p1)["margin-right"] == "2px"


def test_bad_selector_drops_only_its_rule():
    doc = style_document("<p>x</p>", "p, p:hover { color: red } p { color: blue }")
    assert doc.style(doc.root.find("p"))["color"] == "blue"
    doc = style_document("<p>x</p>", "p, p:hover { color: red }")
    assert doc.style(doc.root.find("p"))["color"] == "canvastext"


def test_inheritance_and_font_size_units():
    doc = style_document(
        "<div><h1>t<span>s</span></h1><p>p</p></div>",
        "html { font-size: 10px } div { font-size: 2em; color: red; padding: 1em }"
        " p { font-size: 50%; margin-left: 2rem; line-height: 1.5 }",
    )
    st = lambda tag: doc.style(doc.root.find(tag))  # noqa: E731
    assert st("div")["font-size"] == "20px"
    assert st("div")["padding-left"] == "20px"
    assert st("h1")["font-size"] == "40px"  # UA 2em of 20px
    assert st("h1")["margin-top"] == "26.8px"  # 0.67em of its own 40px
    assert st("span")["font-size"] == "40px"
    assert st("span")["color"] == "red"
    assert st("span")["display"] == "inline"
    assert st("p")["font-size"] == "10px"
    assert st("p")["margin-left"] == "20px"  # rem = root font-size, not body
    assert st("p")["line-height"] == "1.5"
    assert st("div")["padding-top"] == "20px"
    assert st("p")["margin-top"] == "10px"  # UA 1em


def test_border_width_is_zero_without_style():
    doc = style_document('<div id="a"></div><div id="b"></div>',
                         "div { border-width: thick } #b { border-style: solid }")
    a, b = [e for e in doc.root.elements() if e.tag == "div"]
    assert doc.style(a)["border-top-width"] == "0px"
    assert doc.style(b)["border-top-width"] == "5px"


def test_style_elements_and_inherit_keyword():
    doc = style_document(
        "<style>b { color: inherit; display: block } i { color: initial }</style>"
        '<div style="color: teal"><b>x</b><i>y</i></div>')
    assert doc.style(doc.root.find("b"))["color"] == "teal"
    assert doc.style(doc.root.find("b"))["display"] == "block"
    assert doc.style(doc.root.find("i"))["color"] == "canvastext"
    assert doc.style(doc.root.find("style"))["display"] == "none"
