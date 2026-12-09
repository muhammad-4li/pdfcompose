"""
Native, per-type element drawing. Every element is drawn directly onto
the destination page's own content stream: no HTML render step, no second
page, no DPI ambiguity (see geometry.py). Attachment elements become real PDF
link annotations.
"""
from __future__ import annotations

import base64
import math
from collections.abc import Callable
from typing import TYPE_CHECKING

import pymupdf as fitz

from ..color import hex_to_rgb01
from ..image_normalize import contain_fit_rect, insert_image_compatible
from ..table_render import draw_table
from ..text_render import draw_text_in_rect

if TYPE_CHECKING:
    from ..schema import ElementIn

_ATTACHMENT_BG = "#fff8e1"  # light yellow background behind an attachment element
_BADGE_BG = "#28a745"  # green
_LINE_COLOR = "#000000"

# A single-mode checkbox is a fixed, code-controlled visual — a vector box
# outline plus a checkmark glyph when checked, never a per-element custom
# string. 'zadb' is PyMuPDF's base-14 ZapfDingbats font. Unlike 'helv'
# (which has no checkmark glyph at all, since the base-14 fonts are not
# Unicode fonts), 'zadb' has real, correctly-shaped checkmark glyphs built
# in. chr(52) is a clean, bold checkmark in that font's own encoding — not a
# Unicode codepoint: feeding U+2713 through 'zadb' renders the WRONG glyph, a
# circled "2", because ZapfDingbats' encoding is its own legacy ASCII-range
# table, not Unicode.
_CHECKBOX_GLYPH_FONT = "zadb"
_CHECKBOX_CHECK_CHAR = chr(52)

ResolveAsset = Callable[[str], bytes]
"""Resolves an element `value` that's either a base64 data URI or a signed
HTTP(S) URL into raw bytes — implemented in composer.py (owns the shared
HTTP client), injected here so this module stays pure drawing logic with no
I/O of its own."""


def element_rect_pt(element: ElementIn, page_width_pt: float, page_height_pt: float) -> fitz.Rect:
    x, y, width, height = element.position.resolve(page_width_pt, page_height_pt)
    return fitz.Rect(x, y, x + width, y + height)


def draw_element(
    page: fitz.Page,
    element: ElementIn,
    page_width_pt: float,
    page_height_pt: float,
    resolve_asset: ResolveAsset,
) -> None:
    rect = element_rect_pt(element, page_width_pt, page_height_pt)

    if element.type in ("signature", "image"):
        _draw_image_value(page, rect, element.value, resolve_asset)
    elif element.type == "attachment":
        _draw_attachment(page, rect, element)
    elif element.type == "badge":
        _draw_badge(page, rect, element)
    elif element.type == "table":
        if element.table is not None:
            draw_table(page, fitz.Point(rect.x0, rect.y0), rect.width, element.table)
    elif element.type == "line":
        _draw_line_bar(page, rect, element)
    elif element.type == "checkbox":
        _draw_checkbox_mark(page, rect, element)
    elif element.type == "choice":
        _draw_choice(page, rect, element)
    elif element.type == "note":
        # Plain text block, top-aligned.
        draw_text_in_rect(
            page, rect, str(element.value or ""), element.font_size, element.font_color,
            element.font_family, element.font_style, vcenter=False,
        )
    else:
        # text: a vertically-centered, left-aligned value box.
        draw_text_in_rect(
            page, rect, str(element.value or ""), element.font_size, element.font_color,
            element.font_family, element.font_style, vcenter=True,
        )


def _decode_data_uri(value: str) -> bytes:
    _, _, b64 = value.partition(",")
    try:
        return base64.b64decode(b64, validate=True)
    except ValueError as exc:  # binascii.Error is a ValueError subclass
        raise ValueError(f"malformed data URI for element image: {exc}") from exc


def _draw_image_value(page: fitz.Page, rect: fitz.Rect, value, resolve_asset: ResolveAsset) -> None:
    if not value or not isinstance(value, str):
        return
    if value.startswith("data:"):
        image_bytes = _decode_data_uri(value)
    else:
        image_bytes = resolve_asset(value)
    if not image_bytes:
        return
    # fitz preserves the source PNG's alpha channel automatically — signature/
    # initial/stamp values are not reliably transparent (only a typed-style
    # signature produces a transparent background; drawn/uploaded ones are
    # opaque), so this deliberately does no re-trimming — whatever alpha the
    # caller submitted is what gets drawn, unchanged.
    # insert_image_compatible() (not a direct page.insert_image() call) covers
    # formats fitz's native codec can't decode itself (e.g. WEBP fails
    # directly, but decodes fine once re-encoded via Pillow).
    #
    # The contain-fit rect is computed by hand (contain_fit_rect(), the
    # equivalent of CSS object-fit: contain) rather than relying on fitz's own
    # keep_proportion=True, which silently stretches-to-fill instead of
    # containing whenever the source image's aspect ratio is exactly 1:1 (a
    # perfectly square image). keep_proportion=False here is deliberate:
    # fit_rect already matches the image's aspect exactly, so no further
    # adjustment is needed, and this guarantees the buggy codepath is never
    # reached.
    fit_rect = contain_fit_rect(rect, image_bytes)
    insert_image_compatible(page, fit_rect, image_bytes, keep_proportion=False)


def _draw_attachment(page: fitz.Page, rect: fitz.Rect, element: ElementIn) -> None:
    # Label + a background box, with a link only when the file exists
    # (download_url is None otherwise; the caller supplies it already resolved
    # — see schema.py).
    page.draw_rect(rect, color=None, fill=hex_to_rgb01(element.fill_color or _ATTACHMENT_BG), fill_opacity=1)
    draw_text_in_rect(
        page, rect, element.label or "", element.font_size, element.font_color,
        element.font_family, element.font_style,
    )

    if element.download_url:
        # The whole element's box becomes a first-class PDF link annotation,
        # drawn directly here — this is a NEW annotation this engine creates
        # itself, not one inherited from a source page. Scoped claim:
        # show_pdf_page() (composer.py, source-page placement) does NOT
        # preserve a source PDF's own pre-existing link annotations — only
        # element-drawn links like this one exist in the output.
        page.insert_link({
            "kind": fitz.LINK_URI,
            "from": rect,
            "uri": element.download_url,
        })


def _draw_badge(page: fitz.Page, rect: fitz.Rect, element: ElementIn) -> None:
    # Drawn only when the value is truthy.
    if not element.value:
        return
    # No checkmark/cross glyph prefix: PyMuPDF's base-14 fonts lack them, and
    # the colored box plus label already say it.
    page.draw_rect(rect, color=None, fill=hex_to_rgb01(element.fill_color or _BADGE_BG), fill_opacity=1)
    draw_text_in_rect(page, rect, element.label or "", element.font_size, "#ffffff", element.font_family, ["bold"])


def _draw_choice(page: fitz.Page, rect: fitz.Rect, element: ElementIn) -> None:
    if isinstance(element.value, list):
        # Selected options are joined with ", " so adjacent options stay
        # readable.
        text = ", ".join(element.value)
    else:
        text = str(element.value) if element.value else ""
    draw_text_in_rect(page, rect, text, element.font_size, element.font_color, element.font_family, element.font_style)


def _draw_checkbox_mark(page: fitz.Page, rect: fitz.Rect, element: ElementIn) -> None:
    """A single-mode checkbox is always the same fixed, code-controlled
    visual — a vector box outline (page.draw_rect, exact regardless of font
    metrics), plus a real ZapfDingbats checkmark glyph drawn inside it when
    element.value is truthy. No per-element custom sign text is supported
    (see _CHECKBOX_GLYPH_FONT/_CHECKBOX_CHECK_CHAR above)."""
    color = hex_to_rgb01(element.font_color)
    size = min(rect.width, rect.height)
    box_x0 = rect.x0 + (rect.width - size) / 2
    box_y0 = rect.y0 + (rect.height - size) / 2
    box = fitz.Rect(box_x0, box_y0, box_x0 + size, box_y0 + size)
    stroke_width = max(1.0, size * 0.08)
    page.draw_rect(box, color=color, width=stroke_width)

    if not element.value:
        return

    font = fitz.Font(_CHECKBOX_GLYPH_FONT)
    fontsize = size * 0.7
    text_width = font.text_length(_CHECKBOX_CHECK_CHAR, fontsize=fontsize)
    # insert_text's point is the glyph's baseline origin, not a bounding-box
    # corner — center by hand using the font's own ascender/descender metrics
    # rather than guessing a fixed offset.
    baseline_x = box.x0 + (box.width - text_width) / 2
    baseline_y = box.y0 + (box.height + (font.ascender + font.descender) * fontsize) / 2
    page.insert_text(
        fitz.Point(baseline_x, baseline_y), _CHECKBOX_CHECK_CHAR,
        fontname=_CHECKBOX_GLYPH_FONT, fontsize=fontsize, color=color,
    )


def _rotate_point(x: float, y: float, cx: float, cy: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    dx, dy = x - cx, y - cy
    rx = dx * math.cos(rad) - dy * math.sin(rad)
    ry = dx * math.sin(rad) + dy * math.cos(rad)
    return cx + rx, cy + ry


def _draw_line_bar(page: fitz.Page, rect: fitz.Rect, element: ElementIn) -> None:
    # A solid bar rotated around its own center by `element.angle`. fitz has
    # no rotated-fill-rect primitive, so this rotates the 4 corners by hand and
    # fills the resulting quad.
    cx, cy = rect.x0 + rect.width / 2, rect.y0 + rect.height / 2
    # fitz.Quad(ul, ur, ll, lr) takes its 4 points in ROW-MAJOR order, not
    # clockwise-loop order: feeding a clockwise loop (TL, TR, BR, BL) produces a
    # self-intersecting/bowtie quad that fills as a degenerate sliver instead
    # of a solid rectangle, for both angle=0 and rotated bars.
    corners = [
        (rect.x0, rect.y0), (rect.x1, rect.y0), (rect.x0, rect.y1), (rect.x1, rect.y1),
    ]
    rotated = [_rotate_point(x, y, cx, cy, element.angle) for x, y in corners]
    quad = fitz.Quad(*[fitz.Point(x, y) for x, y in rotated])
    page.draw_quad(quad, color=None, fill=hex_to_rgb01(element.fill_color or _LINE_COLOR), fill_opacity=1)
