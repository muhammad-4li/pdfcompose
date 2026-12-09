"""Shared text-drawing primitive used by every text-bearing element type
(text, note, choice, attachment, badge) and by table_render.py for cell text —
kept in its own module so table_render.py and elements/draw.py can both depend
on it without a circular import between them.
"""
import logging

import pymupdf as fitz

from . import fonts
from .color import hex_to_rgb01
from .errors import ComposeError
from .geometry import px_to_pt

_logger = logging.getLogger(__name__)

# Rough, font-metric-free approximation — same spirit as the 0.32/0.85/0.12
# baseline constants below. No other line-height convention constrains this
# value.
# Public (no leading underscore): table_render.py also needs this to size a
# row to fit its wrapped content before drawing, not just after.
LINE_HEIGHT_RATIO = 1.2

# Safety cap on wrapping cost, not on correctness — see _wrap_lines' docstring.
# schema.py places no length limit on ElementIn.value, so a pathological
# single-element value in a narrow rect could otherwise force an unbounded
# number of width measurements.
_MAX_WRAP_LINES = 200


def _fits(candidate: str, max_width_pt: float, font_family: str, bold: bool, italic: bool, fontsize_pt: float) -> bool:
    return fonts.text_length(candidate, font_family, bold, italic, fontsize_pt) <= max_width_pt


def _split_word_by_chars(
    word: str, max_width_pt: float, font_family: str, bold: bool, italic: bool, fontsize_pt: float
) -> list[str]:
    """Greedily splits one unbreakable word (no internal spaces) into chunks
    that each fit max_width_pt.

    The first character of any chunk is always accepted unconditionally (fit
    is only checked once `current` is non-empty) — this guarantees forward
    progress even when max_width_pt is zero, negative, or narrower than a
    single glyph: worst case, one character per line, never an infinite loop.
    This termination guarantee comes from the loop structure itself, not from
    the cap below.

    Capped at _MAX_WRAP_LINES chunks on its own, independent of _wrap_lines'
    own per-word cap — a single _wrap_lines() call can consist of just ONE
    pathologically long unbreakable word (e.g. a giant token with no spaces),
    which would never even reach _wrap_lines' per-word check. Once the cap is
    hit, the remaining characters are appended as one final, unwrapped chunk
    instead of continuing to measure character-by-character — bounds this
    function's cost to O(_MAX_WRAP_LINES) width measurements regardless of
    the word's actual length.
    """
    chunks: list[str] = []
    current = ""
    for idx, ch in enumerate(word):
        if len(chunks) >= _MAX_WRAP_LINES - 1:
            chunks.append(current + word[idx:])
            return chunks
        candidate = current + ch
        if current and not _fits(candidate, max_width_pt, font_family, bold, italic, fontsize_pt):
            chunks.append(current)
            current = ch
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def _wrap_lines(
    text: str, max_width_pt: float, font_family: str, bold: bool, italic: bool, fontsize_pt: float
) -> list[str]:
    """Greedy word-wrap of `text` into lines that each fit max_width_pt.

    Collapses all whitespace runs (including embedded newlines) into single
    spaces via `" ".join(text.split())` — the same as the HTML default
    `white-space: normal` collapsing behavior, so an embedded newline is not
    treated as a forced line break here.

    Always returns at least one element (`[""]` for empty/whitespace-only
    input) so callers can safely use `len(lines)` for vertical layout math
    without a special empty case.

    Capped at _MAX_WRAP_LINES: past that many lines, all remaining words are
    appended verbatim as one final (possibly overflowing) line instead of
    continuing to wrap word-by-word — bounds the cost of a pathological
    multi-word value to a fixed number of width checks, while still drawing
    every character (nothing silently dropped). `_split_word_by_chars` has
    its own, independent instance of this same cap for a single word — a
    value can be just ONE pathologically long unbreakable token (no spaces),
    which would never reach this per-word check at all. Logged once via
    `_logger` when hit — ordinary overflow within normal bounds is NOT logged
    (expected, per this file's existing "never vanish" precedent for
    vertical overflow), only the pathological cap-hit case, to keep this
    signal useful rather than noisy.
    """
    normalized = " ".join(text.split())
    if not normalized:
        return [""]

    # Numeric hygiene only — NOT required for loop termination, which is
    # guaranteed by _split_word_by_chars' unconditional-first-character rule
    # regardless of how narrow (or negative) max_width_pt is.
    max_width_pt = max(max_width_pt, 0.01)

    words = normalized.split(" ")
    lines: list[str] = []
    current = ""

    for w_idx, word in enumerate(words):
        if len(lines) >= _MAX_WRAP_LINES - 1:
            _logger.warning(
                "text wrapping hit the %d-line safety cap (max_width_pt=%.1f, text_len=%d) "
                "— remaining text drawn as one unwrapped overflow line",
                _MAX_WRAP_LINES, max_width_pt, len(text),
            )
            remainder = " ".join(([current] if current else []) + words[w_idx:])
            lines.append(remainder)
            current = ""
            break

        chunks = (
            [word]
            if _fits(word, max_width_pt, font_family, bold, italic, fontsize_pt)
            else _split_word_by_chars(word, max_width_pt, font_family, bold, italic, fontsize_pt)
        )

        for i, chunk in enumerate(chunks):
            if i > 0:
                # A mid-word character split forces a line boundary
                # regardless of what's already accumulated in `current`.
                if current:
                    lines.append(current)
                current = chunk
                continue
            candidate = f"{current} {chunk}" if current else chunk
            if current and not _fits(candidate, max_width_pt, font_family, bold, italic, fontsize_pt):
                lines.append(current)
                current = chunk
            else:
                current = candidate

    if current:
        lines.append(current)
    return lines or [""]


def line_count_for(
    text: str, max_width_pt: float, font_family: str, bold: bool, italic: bool, fontsize_pt: float
) -> int:
    """How many wrapped lines `text` would occupy at this width/font — the
    same word-wrap `draw_text_in_rect()` itself uses, exposed so a caller
    (table_render.py) can size a container to fit *before* drawing into it,
    instead of drawing at a fixed size and letting overflow silently spill
    past it into whatever is positioned next.
    """
    if not text:
        return 1
    return len(_wrap_lines(text, max_width_pt, font_family, bold, italic, fontsize_pt))


def draw_text_in_rect(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    font_size_px: float,
    color_hex: str,
    font_family: str,
    font_style: list[str] | None = None,
    align: int = fitz.TEXT_ALIGN_LEFT,
    h_padding_pt: float = 2.0,
    vcenter: bool = True,
) -> None:
    """Draws `text` word-wrapped to fit within `rect`'s width, positioned
    within `rect` vertically, using `font_family` (one of fonts.FONT_REGISTRY's
    keys — the caller must supply it already resolved, see schema.py's
    ElementIn.font_family).

    Deliberately uses `page.insert_text()` (an explicit baseline origin point,
    called once per wrapped line) rather than `page.insert_textbox()`
    (fit-into-a-rect). This is a functional requirement, not a style choice:
    insert_textbox() requires roughly `fontsize * 1.7`+ of rect height to fit
    even a single line, and silently draws NOTHING (no exception, no partial
    text) when it doesn't fit — short rects (e.g. a 20px = 15pt tall text
    field) are routinely smaller than that at ordinary font sizes, which would
    make text vanish entirely. insert_text() has no such fit-checking: each
    line is drawn regardless of whether the full wrapped block fits within
    `rect`'s height, so text is never vertically clipped — only the *width* is
    ever constrained, by wrapping text onto additional lines (see
    `_wrap_lines`), never by clipping or shrinking it.

    `vcenter=True` (the default) centers the wrapped text block's approximate
    visual (cap-height to baseline) box vertically within `rect`.
    `vcenter=False` top-aligns it. Both reduce to the same single-line
    formulas when the text fits on one line.
    """
    font_style = font_style or []
    fontsize_pt = px_to_pt(font_size_px)
    color = hex_to_rgb01(color_hex)
    bold = "bold" in font_style
    italic = "italic" in font_style
    fontname = fonts.fontname_for(font_family, bold, italic)

    # Text (e.g. a signer's name) that this engine can't correctly render
    # must fail the whole compose, not silently ship as tofu boxes or
    # wrong-shaped glyphs in a legally-signed document. ComposeError (not a
    # plain exception) so composer.py's per-element loop re-raises this
    # instead of skipping just this one element (skip-and-continue is for
    # genuinely broken elements, not for "this document misrepresents who
    # signed it").
    # Checked once against the original, un-normalized `text` — whitespace
    # collapsing in `_wrap_lines` never changes the character set here.
    #
    # Registration (and the font file itself) is only ever touched when
    # there's real text to draw — a page/document with no text elements at
    # all never needs the font present. insert_text() with an empty string
    # doesn't require its fontname to be registered either, so an unregistered fontname is never actually reached below.
    if text:
        unsupported = fonts.unsupported_chars(text, font_family, bold, italic)
        if unsupported:
            raise ComposeError(
                f"text contains characters this engine cannot render correctly: {unsupported!r}"
            )
        fonts.ensure_registered(page, font_family, bold, italic)

    max_width_pt = max(rect.width - 2 * h_padding_pt, 0.01)
    lines = _wrap_lines(text, max_width_pt, font_family, bold, italic, fontsize_pt) if text else [""]
    n = len(lines)
    line_height_pt = fontsize_pt * LINE_HEIGHT_RATIO

    # Baseline offsets are rough, font-metric-free approximations (no access
    # to real ascent/descent tables here) — good enough for positioning a
    # field value, not typeset-precision line layout.
    if vcenter:
        total_height = line_height_pt * n
        block_top = rect.y0 + (rect.height - total_height) / 2
        # Overflow (more wrapped lines than rect.height allows) only ever
        # grows downward, never upward into whatever is positioned above
        # this element on the page.
        block_top = max(block_top, rect.y0)
        baseline_ys = [block_top + line_height_pt * (i + 0.5) + fontsize_pt * 0.32 for i in range(n)]
    else:
        baseline_ys = [rect.y0 + line_height_pt * i + fontsize_pt * 0.85 for i in range(n)]

    for i, line in enumerate(lines):
        baseline_y = baseline_ys[i]
        x0 = rect.x0 + h_padding_pt
        if align == fitz.TEXT_ALIGN_CENTER and line:
            # Ragged-center: each line is centered against its own measured
            # width, not the widest line's — matches a browser's
            # `text-align: center` behavior on wrapped text.
            line_width_pt = fonts.text_length(line, font_family, bold, italic, fontsize_pt)
            x0 = rect.x0 + max(0.0, (rect.width - line_width_pt) / 2)

        page.insert_text(fitz.Point(x0, baseline_y), line, fontsize=fontsize_pt, fontname=fontname, color=color)

        if "underline" in font_style and line:
            line_width_pt = fonts.text_length(line, font_family, bold, italic, fontsize_pt)
            underline_y = baseline_y + fontsize_pt * 0.12
            page.draw_line(
                fitz.Point(x0, underline_y),
                fitz.Point(x0 + line_width_pt, underline_y),
                color=color,
                width=max(fontsize_pt * 0.05, 0.5),
            )
