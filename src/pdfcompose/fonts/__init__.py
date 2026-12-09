"""Unicode-capable, selectable text fonts for the compose engine.

PyMuPDF's base-14 fonts (helv/hebo/heit/hebi) are WinAnsi-encoded (Latin-1
only): accented Latin outside Latin-1 (Łukasz, Şahin), Cyrillic, and CJK all
come back as '?' placeholders after an insert -> save -> reload -> extract
round trip, so they cannot be used for general text.

A single broad-coverage font such as DejaVu Sans is Unicode-correct but
measures visibly wider than Helvetica for ordinary Latin text (about +13.6%
for "The quick brown fox jumps" at 10.5pt: 141.89pt vs 124.88pt). Composed
text would then take noticeably more space than the same font size looks in
a typical UI.

This module therefore supports a small WHITELIST of 4 font families — Arimo
(Arial-metric-compatible), Tinos (Times New Roman-metric-compatible),
Carlito (Calibri-metric-compatible), Cousine (Courier New-metric-compatible)
— all licensed under the SIL Open Font License 1.1 (see data/LICENSE-*.txt) and
covering Latin Extended + Cyrillic + Greek (WGL4 charset). A document (or a single element, overriding its document's
choice) picks one of these 4. Because the families are metric-compatible
with common web/office fonts, a caller that previews text with the same font
gets matching line breaks and widths in the composed PDF.

Hebrew/Arabic remain excluded via _UNSHAPEABLE_RANGES regardless of which
family is active — none of the 4 fonts change that: PyMuPDF's plain
insert_text() does no BIDI reordering or Arabic contextual shaping, so a
naive has_glyph() check would wrongly call these "supported" when the actual
visual result is wrong-shaped/wrong-order. CJK is excluded the same way —
none of the 4 families have CJK glyphs either.

FONT_REGISTRY is the single source of truth for the whitelist: any other
place that lists the accepted family names (request validation, UI pickers)
must accept exactly its keys. Use list_fonts() to read it and register_font()
to add a family.
"""
from importlib import resources

import pymupdf as fitz

from ..errors import ComposeError

DEFAULT_FONT_FAMILY = "arimo"

_DATA = resources.files(__package__) / "data"

# Bundled families: (family, file stem) for the four variants each.
_BUNDLED_FAMILIES = {
    "arimo": "Arimo",
    "tinos": "Tinos",
    "cousine": "Cousine",
    "carlito": "Carlito",
}
_VARIANT_SUFFIXES = {
    (False, False): ("", "Regular"),
    (True, False): ("-bold", "Bold"),
    (False, True): ("-italic", "Italic"),
    (True, True): ("-bolditalic", "BoldItalic"),
}

# family -> (bold, italic) -> (registered fontname, filepath). The keys are
# the whitelist of accepted family names - see module docstring. Bundled
# fonts resolve to files inside the installed package; register_font() adds
# more at runtime.
FONT_REGISTRY: dict[str, dict[tuple[bool, bool], tuple[str, str]]] = {
    family: {
        variant: (f"{family}{name_suffix}", str(_DATA / f"{stem}-{file_suffix}.ttf"))
        for variant, (name_suffix, file_suffix) in _VARIANT_SUFFIXES.items()
    }
    for family, stem in _BUNDLED_FAMILIES.items()
}

# Glyph-covered by these fonts but not correctly renderable by PyMuPDF's
# plain insert_text() (no BIDI/shaping) — excluded deliberately rather than
# left to look "supported" by a raw has_glyph() check. Family-independent.
_UNSHAPEABLE_RANGES = [(0x0590, 0x05FF), (0x0600, 0x06FF)]  # Hebrew, Arabic

_font_objects: dict[tuple[str, bool, bool], fitz.Font] = {}


def list_fonts() -> list[str]:
    """Names of every registered font family, sorted."""
    return sorted(FONT_REGISTRY)


def register_font(
    family: str,
    regular: str,
    bold: str | None = None,
    italic: str | None = None,
    bold_italic: str | None = None,
) -> None:
    """Adds (or replaces) a font family from TrueType/OpenType files on disk.

    Missing variants fall back to the closest supplied file, so a family
    registered with only `regular` renders bold and italic text in regular
    weight. `family` is lowercased. Registering an existing name replaces it,
    including a bundled one.
    """
    name = family.strip().lower()
    if not name or not name.replace("-", "").replace("_", "").isalnum():
        raise ValueError(f"invalid font family name {family!r}")
    files = {
        (False, False): regular,
        (True, False): bold or regular,
        (False, True): italic or regular,
        (True, True): bold_italic or bold or italic or regular,
    }
    for path in files.values():
        try:
            fitz.Font(fontfile=str(path))
        except Exception as exc:
            raise ValueError(f"cannot load font file {path!r}: {exc}") from exc
    FONT_REGISTRY[name] = {
        variant: (f"{name}{_VARIANT_SUFFIXES[variant][0]}", str(path))
        for variant, path in files.items()
    }
    for key in [k for k in _font_objects if k[0] == name]:
        del _font_objects[key]


def _variants_for(family: str) -> dict[tuple[bool, bool], tuple[str, str]]:
    """Defense-in-depth only: schema.py's ElementIn.font_family is validated
    against FONT_REGISTRY's keys, so an unrecognized family is normally
    rejected at manifest-parse time before
    any drawing code runs. A loud, explicit ComposeError here (rather than a
    bare KeyError) is deliberate should that guarantee ever be bypassed
    (e.g. a hand-built manifest in a test)."""
    try:
        return FONT_REGISTRY[family]
    except KeyError:
        raise ComposeError(f"unknown font_family {family!r}") from None


def fontname_for(family: str, bold: bool, italic: bool) -> str:
    return _variants_for(family)[(bold, italic)][0]


def _font_object(family: str, bold: bool, italic: bool) -> fitz.Font:
    key = (family, bold, italic)
    font = _font_objects.get(key)
    if font is None:
        _, filepath = _variants_for(family)[(bold, italic)]
        font = fitz.Font(fontfile=filepath)
        _font_objects[key] = font
    return font


def ensure_registered(page: fitz.Page, family: str, bold: bool, italic: bool) -> str:
    """Registers the one (family, bold, italic) variant actually needed on
    this page and returns its fontname, ready to pass to insert_text().
    Deliberately lazy/per-draw rather than eagerly registering every
    whitelisted family once per page: a page whose elements only use one
    family never touches the other 3 families' font files at all this way."""
    fontname, filepath = _variants_for(family)[(bold, italic)]
    page.insert_font(fontname=fontname, fontfile=filepath)
    return fontname


def text_length(text: str, family: str, bold: bool, italic: bool, fontsize: float) -> float:
    """fitz.get_text_length() (the module-level convenience function) only
    measures PyMuPDF's own built-in fonts per its docstring ("built-in
    font") and has no fontfile parameter — a custom-loaded font must be
    measured via its own fitz.Font object instead."""
    return _font_object(family, bold, italic).text_length(text, fontsize=fontsize)


def unsupported_chars(text: str, family: str, bold: bool, italic: bool) -> list[str]:
    """Characters this engine cannot correctly render with the given family
    — either no glyph at all, or a glyph that exists but can't be correctly
    shaped/ordered without BIDI/contextual-shaping support this engine
    doesn't have (see _UNSHAPEABLE_RANGES)."""
    font = _font_object(family, bold, italic)
    return [
        ch for ch in text
        if not font.has_glyph(ord(ch)) or any(lo <= ord(ch) <= hi for lo, hi in _UNSHAPEABLE_RANGES)
    ]
