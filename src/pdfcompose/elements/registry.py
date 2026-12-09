"""The catalog of element types the engine can draw.

Each type has one canonical name, a category, the ElementIn fields it reads,
and optional aliases (alternative names that resolve to it). `list_elements()`
is the public way to discover them; docs/elements-and-fonts.md is generated
from this table.
"""
from dataclasses import dataclass


class UnknownElementError(ValueError):
    """The element type is not in the registry."""


@dataclass(frozen=True)
class ElementSpec:
    type: str
    category: str
    summary: str
    value: str
    fields: tuple[str, ...]
    aliases: tuple[str, ...] = ()
    fetches_url: bool = False
    """True when `value` may be an http(s) URL the engine downloads at compose time."""


_TEXT_FIELDS = ("value", "font_family", "font_size", "font_color", "font_style")

_SPECS: tuple[ElementSpec, ...] = (
    ElementSpec(
        type="text",
        category="text",
        summary="Text in a box, vertically centered and word-wrapped to the box width.",
        value="str",
        fields=_TEXT_FIELDS,
        aliases=("date",),
    ),
    ElementSpec(
        type="note",
        category="text",
        summary="Text in a box, aligned to the top and word-wrapped.",
        value="str",
        fields=_TEXT_FIELDS,
        aliases=("prefilled_text", "prefilled_number", "prefilled_date"),
    ),
    ElementSpec(
        type="checkbox",
        category="choice",
        summary="A box with a checkmark inside when the value is true.",
        value="bool",
        fields=("value", "font_color"),
    ),
    ElementSpec(
        type="choice",
        category="choice",
        summary="The selected option or options as text, joined with ', '.",
        value="str or list of str",
        fields=_TEXT_FIELDS,
        aliases=("radio", "dropdown", "select"),
    ),
    ElementSpec(
        type="signature",
        category="image",
        summary="A signature, initials or stamp image, fitted inside the box keeping its proportions.",
        value="data: URI or http(s) URL of an image",
        fields=("value",),
        aliases=("initial", "stamp"),
        fetches_url=True,
    ),
    ElementSpec(
        type="image",
        category="image",
        summary="A photo or logo, fitted inside the box keeping its proportions.",
        value="data: URI or http(s) URL of an image",
        fields=("value",),
        fetches_url=True,
    ),
    ElementSpec(
        type="attachment",
        category="link",
        summary="A labeled box that is a clickable link to a file. Without download_url it is just a label.",
        value="str (ignored; the label is drawn)",
        fields=("label", "download_url", "fill_color", "font_family", "font_size", "font_color", "font_style"),
    ),
    ElementSpec(
        type="table",
        category="table",
        summary="A table with an optional header row, per-column widths and outer/row/column borders.",
        value="none (use `table`)",
        fields=("table",),
    ),
    ElementSpec(
        type="line",
        category="shape",
        summary="A solid bar, optionally rotated around its center. fill_color defaults to black.",
        value="none",
        fields=("fill_color", "angle"),
    ),
    ElementSpec(
        type="badge",
        category="shape",
        summary="A colored label box with bold white text, drawn only when true. fill_color defaults to green.",
        value="bool",
        fields=("value", "label", "fill_color", "font_family", "font_size"),
    ),
)

_BY_NAME: dict[str, ElementSpec] = {}
for _spec in _SPECS:
    for _name in (_spec.type, *_spec.aliases):
        if _name in _BY_NAME:
            raise RuntimeError(f"duplicate element name {_name!r}")
        _BY_NAME[_name] = _spec


def list_elements() -> list[ElementSpec]:
    """Every supported element type, in documentation order."""
    return list(_SPECS)


def get_element(name: str) -> ElementSpec:
    """Looks up a type by canonical name or alias. Raises UnknownElementError."""
    try:
        return _BY_NAME[name]
    except (KeyError, TypeError):
        known = ", ".join(spec.type for spec in _SPECS)
        raise UnknownElementError(f"unknown element type {name!r}; supported types: {known}") from None


def resolve_type(name: str) -> str:
    """Canonical type name for a type or alias."""
    return get_element(name).type
