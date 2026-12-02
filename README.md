# boxflow

An HTML and CSS layout engine in Python. It takes a page and computes where every box and
line of text goes, and the answer is checked against Chrome: the same page is opened with
Playwright, and every element's `getBoundingClientRect()` must match boxflow's to within
half a pixel.

## Status

Early scaffold. Done so far:

- DOM and a tree builder on `html.parser`: void elements, implied end tags (`p`, `li`, `td`,
  ...), missing `html`/`head`/`body` filled in.
- CSS parser: rules, declarations, `!important`, comments; unsupported selectors drop the
  whole rule, as the spec says.
- Selector matching with specificity: type, `*`, `#id`, `.class`, attribute selectors,
  descendant and child combinators (with backtracking over ancestors).
- The cascade: a user-agent sheet, author `<style>` sheets and inline `style`, importance,
  specificity and source order, inheritance, `inherit`/`initial`/`unset`, shorthand
  expansion for margin/padding/border, and em/rem/%/pt font sizes resolved to px.

## Planned milestones

1. Block layout: the box model, width/height/auto margins, margin collapsing, `box-sizing`.
2. Inline layout: line boxes, word wrapping, `white-space`, `text-align`, line-height and
   baselines, using a bundled open font's real glyph metrics (DejaVu, free licence).
3. The Chrome oracle: a Playwright script that dumps the boxes of a page, and a test runner
   over a corpus of hand-written and generated pages.
4. Floats and clearance, then positioned elements (relative, absolute, fixed).
5. Flexbox, and a localhost viewer that draws boxflow's boxes over Chrome's screenshot.

## Success bar

On a corpus of 500 pages (block, inline, floats, positioning, flexbox), every element's box
matches Chrome's `getBoundingClientRect()` within 0.5 px, and a 2,000-element page lays out
in under a second.

## Development

```bash
pip install -e .[dev]
pytest
```
