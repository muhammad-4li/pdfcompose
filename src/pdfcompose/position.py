"""Position: where an element sits on a page, in the unit you prefer.

Origin is the top-left corner of the page, y grows downward. Each field takes
a number (in the position's default `unit`) or a string with its own unit,
so one position can mix units:

    Position.pt(72, 72, 200, 24)                 # points (1/72 inch)
    Position.px(96, 96, 300, 32)                 # CSS pixels, 96 per inch
    Position.pct(10, 80, 40, 5)                  # percent of the page
    Position(x="60%", y="85%", width="180px", height=60, unit="pt")

Percentages are relative to the page: x and width to the page width, y and
height to the page height.
"""
import re
from typing import Literal

from pydantic import BaseModel, StrictFloat, StrictInt, model_validator

from .geometry import DEFAULT_DPI, PDF_POINTS_PER_INCH

Unit = Literal["pt", "px", "pct"]
# Strict numbers so True/False are not silently read as 1/0.
Length = StrictInt | StrictFloat | str | None

_LENGTH = re.compile(r"^\s*(-?\d+(?:\.\d+)?|-?\.\d+)\s*(pt|px|%)?\s*$")
_SUFFIX_TO_UNIT = {"pt": "pt", "px": "px", "%": "pct", None: None}


def _parse(value: float | str | None, default_unit: Unit, field: str) -> tuple[float, Unit]:
    if value is None:
        return 0.0, default_unit
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a number or a string like '10%', '96px', '72pt'")
    if isinstance(value, (int, float)):
        return float(value), default_unit
    match = _LENGTH.match(value)
    if not match:
        raise ValueError(f"{field}={value!r} is not a length; use a number or e.g. '10%', '96px', '72pt'")
    number, suffix = match.groups()
    return float(number), _SUFFIX_TO_UNIT[suffix] or default_unit


class Position(BaseModel):
    x: Length
    y: Length
    width: Length = 0
    height: Length = 0
    unit: Unit = "pt"

    @classmethod
    def pt(cls, x, y, width=0, height=0) -> "Position":
        return cls(x=x, y=y, width=width, height=height, unit="pt")

    @classmethod
    def px(cls, x, y, width=0, height=0) -> "Position":
        return cls(x=x, y=y, width=width, height=height, unit="px")

    @classmethod
    def pct(cls, x, y, width=0, height=0) -> "Position":
        return cls(x=x, y=y, width=width, height=height, unit="pct")

    @model_validator(mode="after")
    def _lengths_are_valid(self) -> "Position":
        for name in ("x", "y", "width", "height"):
            value, _ = _parse(getattr(self, name), self.unit, name)
            if name in ("width", "height") and value < 0:
                raise ValueError(f"{name} cannot be negative")
        return self

    def resolve(self, page_width_pt: float, page_height_pt: float) -> tuple[float, float, float, float]:
        """Returns (x, y, width, height) in points for a page of the given size."""

        def to_pt(name: str, page_extent_pt: float) -> float:
            value, unit = _parse(getattr(self, name), self.unit, name)
            if unit == "pct":
                return value / 100.0 * page_extent_pt
            if unit == "px":
                return value * PDF_POINTS_PER_INCH / DEFAULT_DPI
            return value

        return (
            to_pt("x", page_width_pt),
            to_pt("y", page_height_pt),
            to_pt("width", page_width_pt),
            to_pt("height", page_height_pt),
        )
