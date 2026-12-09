"""
Finds nearby PDF text-layer labels for detected TextBox regions, using
PyMuPDF's word-level text extraction directly on the source PDF page. Used to
infer a more specific generic field type (date, email, name, ...) than the raw
CV model's 3 visual classes distinguish — the actual type/subtype mapping
decision belongs to the caller; this module only answers "what text is near
this box."

Deliberately computes its own PDF-points -> image-pixels scale factor from the
same fitz Page object used for extraction and the caller-supplied image pixel
dimensions, rather than trusting any externally-passed page size — avoiding
the "assume a fixed relationship to a possibly-stale external value" mistake.

Gracefully returns all-None labels (never raises) for scanned/image-only PDFs
with no embedded text layer, or any malformed PDF — label-matching is a
best-effort enhancement, not a requirement of detection itself.
"""
from __future__ import annotations

import pymupdf as fitz

# How far above/left of a detected box (in image pixels) to look for a label.
# Tuned for both common layouts: "Label" on its own line above a blank line,
# and "Label: ___" on the same line as the blank.
_VERTICAL_SEARCH_PX = 60
_HORIZONTAL_SEARCH_PX = 40
_MAX_LABEL_WORDS = 4


def find_labels(
    pdf_bytes: bytes,
    page_no: int,
    image_width: float,
    image_height: float,
    boxes: list[dict],
) -> list[str | None]:
    """Returns one label string (or None) per box, in the same order as `boxes`.

    `boxes` is the same list `Model.detect()` produces — each a
    `{"class": ..., "bbox_px": {"x","y","w","h"}, ...}` dict.
    """
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page = doc[page_no - 1]
        words = page.get_text("words")  # [(x0,y0,x1,y1,word,block,line,word_no), ...]
    except Exception:
        return [None] * len(boxes)

    if not words:
        doc.close()
        return [None] * len(boxes)

    scale_x = image_width / page.rect.width
    scale_y = image_height / page.rect.height
    words_px = [
        (w[0] * scale_x, w[1] * scale_y, w[2] * scale_x, w[3] * scale_y, w[4])
        for w in words
    ]
    doc.close()

    return [
        _nearest_label(box["bbox_px"], words_px) if box.get("class") == "TextBox" else None
        for box in boxes
    ]


def _nearest_label(bbox_px: dict, words_px: list[tuple]) -> str | None:
    bx0, by0 = bbox_px["x"], bbox_px["y"]
    bx1, by1 = bx0 + bbox_px["w"], by0 + bbox_px["h"]

    above_candidates = []
    left_candidates = []
    for wx0, wy0, wx1, wy1, word in words_px:
        # Directly above the box — typical "Label" then blank-line-below layout.
        above = 0 <= by0 - wy1 <= _VERTICAL_SEARCH_PX and wx0 < bx1 and wx1 > bx0 - _HORIZONTAL_SEARCH_PX
        # Immediately to the left, roughly the same row — typical "Label: ___" layout.
        left = 0 <= bx0 - wx1 <= _HORIZONTAL_SEARCH_PX * 3 and wy0 < by1 and wy1 > by0
        if above:
            above_candidates.append((wy0, wx0, word))
        if left:
            left_candidates.append((wy0, wx0, word))

    # A same-row ("left") label is the authoritative one when present — it's
    # this box's own row, not a neighboring field's. On tightly-stacked rows
    # (common in signature blocks: "Signature Date:" directly above
    # "Signature:"), blending both pools and sorting purely by y-position lets
    # the row above bleed its words into this box's label just because they
    # sort first — e.g. a "Signature:" row's box picking up "Date" from the
    # row above and getting misclassified as a calendar field instead of a
    # signature. Only fall back to "above" candidates when this box has no
    # same-row label of its own (the "Label" on its own line, blank below it,
    # layout).
    candidates = left_candidates or above_candidates

    if not candidates:
        return None

    candidates.sort(key=lambda c: (c[0], c[1]))
    label = " ".join(c[2] for c in candidates[:_MAX_LABEL_WORDS])
    return label or None
