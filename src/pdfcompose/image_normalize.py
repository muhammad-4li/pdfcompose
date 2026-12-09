"""
Normalizes raster image bytes for fitz's `Page.insert_image()` — fitz's native
image codec does NOT cover every format Pillow can read (e.g. WEBP bytes
raise `code=7: unknown image file format` even though `PIL.Image.open()`
decodes them fine). Both call sites that place a
raster image onto a page (composer.py's image-as-page source, elements.py's
image/signature_image drawing) route through `insert_image_compatible()`
instead of calling `page.insert_image()` directly, so this fix applies
uniformly rather than needing two independent fallbacks.
"""
import io

import pymupdf as fitz
from PIL import Image


def contain_fit_rect(rect: fitz.Rect, image_bytes: bytes) -> fitz.Rect:
    """Computes the exact centered sub-rect of `rect` that preserves the
    source image's natural aspect ratio (CSS `object-fit: contain` math) —
    by hand, rather than delegating to fitz's own `insert_image(...,
    keep_proportion=True)`. `keep_proportion=True` silently
    stretches-to-fill instead of containing whenever the source image's
    aspect ratio is exactly 1:1 (a perfectly square image) — any image even
    slightly off-square (800x790 vs 800x800) contains correctly, so this is
    an equality-triggered edge case in fitz's own internal math. Passing the resulting rect into `insert_image(...,
    keep_proportion=False)` sidesteps that codepath entirely, since the
    rect this returns already matches the image's aspect exactly.

    Used for per-element image drawing in elements.py, where the box can be
    any shape. NOT used for the image-as-page whole-page placement in
    composer.py, whose rect already matches the source image's aspect by
    construction (page dimensions are derived from the image's own natural
    size).

    A zero-size `rect` (element width/height default to 0 and may be missing
    entirely) or a zero-size source image would otherwise raise an uncaught
    ZeroDivisionError here. Callers are expected to skip drawing on either
    outcome: a returned degenerate rect, or the raised ValueError below.
    """
    if rect.width <= 0 or rect.height <= 0:
        return rect  # nothing sensible to fit into; caller ends up drawing nothing
    img_w, img_h = Image.open(io.BytesIO(image_bytes)).size
    if img_w <= 0 or img_h <= 0:
        raise ValueError(f"source image has zero width/height ({img_w}x{img_h})")
    img_ar = img_w / img_h
    box_ar = rect.width / rect.height
    if img_ar > box_ar:
        fit_w, fit_h = rect.width, rect.width / img_ar
    else:
        fit_w, fit_h = rect.height * img_ar, rect.height
    x0 = rect.x0 + (rect.width - fit_w) / 2
    y0 = rect.y0 + (rect.height - fit_h) / 2
    return fitz.Rect(x0, y0, x0 + fit_w, y0 + fit_h)


def insert_image_compatible(page: fitz.Page, rect: fitz.Rect, image_bytes: bytes, **kwargs) -> None:
    try:
        page.insert_image(rect, stream=image_bytes, **kwargs)
        return
    except Exception:
        pass  # fall through to the Pillow-normalize path below

    try:
        pil_image = Image.open(io.BytesIO(image_bytes))
        buf = io.BytesIO()
        # Preserve transparency (signature/initial/stamp images may have an
        # alpha channel) — RGBA round-trips through PNG losslessly; anything
        # fitz can't place even as re-encoded PNG is a genuine, unrecoverable
        # failure, not a format-support gap, so it's allowed to raise here.
        pil_image.save(buf, format="PNG")
        page.insert_image(rect, stream=buf.getvalue(), **kwargs)
    except Exception as exc:
        raise ValueError(f"unrecognized/corrupt image format: {exc}") from exc
