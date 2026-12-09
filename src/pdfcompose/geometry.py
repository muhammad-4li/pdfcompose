"""
Single authoritative unit-conversion function for the /compose engine.

The element model stores width/height in absolute pixels at a 96-DPI
convention and x/y as percentages of the page. PDF geometry (fitz.Rect, page
sizes) is in points (1/72"). Every place this engine turns a manifest px
value into PDF geometry must go through px_to_pt() — there is deliberately no
second DPI convention to drift out of sync with.
"""

PDF_POINTS_PER_INCH = 72
DEFAULT_DPI = 96


def px_to_pt(px: float, dpi: int = DEFAULT_DPI) -> float:
    return px * PDF_POINTS_PER_INCH / dpi


def pct_to_px(pct: float, total_px: float) -> float:
    """Element x/y are stored as a percentage of the (angle-adjusted) page
    size: `top = (y / 100) * height`, `left = (x / 100) * width`."""
    return (pct / 100.0) * total_px


def swap_for_angle(width: float, height: float, angle: int) -> tuple[float, float]:
    """90/270-degree pages swap effective width/height for percentage-based
    element positioning."""
    if angle in (90, 270):
        return height, width
    return width, height
