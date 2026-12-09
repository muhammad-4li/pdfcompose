"""Hyperlink recovery for pages placed with show_pdf_page(), which drops /Annots."""
import logging

import pymupdf as fitz

_logger = logging.getLogger(__name__)


def _remap_link_rect(
    rect: fitz.Rect, src_w: float, src_h: float, angle: int, dest_rect: fitz.Rect
) -> fitz.Rect:
    """Maps a link rect from the source page's own (unrotated) point-space
    into the destination page's point-space, matching exactly the geometry
    show_pdf_page(dest_rect, ..., rotate=angle) uses to place page content
    (verified against fitz's own rendered output at all 4 supported rotation
    angles, at both 1:1 and scaled sizes). Assumes dest_rect's aspect ratio
    matches the (rotated) source page's own aspect ratio — true by
    construction here, since dest_page's size comes from this exact source
    page's natural dimensions (the same assumption image_normalize.py's
    contain_fit_rect() docstring makes for the image-as-page case) — so no
    keep_proportion-style letterbox/centering offset is applied here.
    """
    def rotate(x: float, y: float) -> tuple[float, float]:
        if angle == 90:
            return y, src_w - x
        if angle == 180:
            return src_w - x, src_h - y
        if angle == 270:
            return src_h - y, x
        return x, y  # angle == 0 (or any other unsupported value — pass through)

    rot_w, rot_h = (src_h, src_w) if angle in (90, 270) else (src_w, src_h)
    scale_x = (dest_rect.width / rot_w) if rot_w else 1.0
    scale_y = (dest_rect.height / rot_h) if rot_h else 1.0

    corners = [(rect.x0, rect.y0), (rect.x1, rect.y0), (rect.x1, rect.y1), (rect.x0, rect.y1)]
    rotated = [rotate(x, y) for x, y in corners]
    xs = [dest_rect.x0 + x * scale_x for x, _ in rotated]
    ys = [dest_rect.y0 + y * scale_y for _, y in rotated]
    return fitz.Rect(min(xs), min(ys), max(xs), max(ys))


def _copy_link_annotations(dest_page: fitz.Page, src_page: fitz.Page, angle: int) -> None:
    """Recovers URL hyperlinks dropped by show_pdf_page() (see module
    docstring). Scoped to LINK_URI only: LINK_GOTO/LINK_NAMED (internal same-document navigation)
    have no sound target in the composed document, which can interleave/
    reorder pages from multiple source files — remapping their destination
    would be guessing, not recovering, so they're deliberately left dropped
    rather than risk a link that jumps to the wrong page. A failure here (a
    malformed link, an unexpected fitz error) must never fail the whole
    compose — hyperlink recovery is a value-add on top of already-placed
    page content, not part of it.
    """
    try:
        links = src_page.get_links()
        src_w, src_h = src_page.rect.width, src_page.rect.height
    except Exception as exc:
        _logger.warning("could not read source page links, skipping: %s", exc)
        return

    # page.annots() covers everything show_pdf_page() drops that ISN'T a
    # link (FreeText comments, highlights, stamps, etc. — Link annotations
    # are a separate accessor, get_links() above). No recovery path exists
    # for these (unlike LINK_URI), so at minimum make the content loss
    # visible instead of silent.
    try:
        dropped_types = [a.type[1] for a in src_page.annots()]
    except Exception as exc:
        _logger.warning("could not read source page annotations: %s", exc)
    else:
        if dropped_types:
            _logger.warning(
                "source page has %d non-link annotation(s) dropped by show_pdf_page(): %s",
                len(dropped_types), dropped_types,
            )

    for link in links:
        if link.get("kind") != fitz.LINK_URI:
            continue
        uri = link.get("uri")
        rect = link.get("from")
        if not uri or rect is None:
            continue
        try:
            new_rect = _remap_link_rect(rect, src_w, src_h, angle, dest_page.rect)
            dest_page.insert_link({"kind": fitz.LINK_URI, "from": new_rect, "uri": uri})
        except Exception as exc:
            _logger.warning("could not copy link annotation, skipping: %s", exc)
