import pytest
from pydantic import ValidationError

from pdfcompose.position import Position

PAGE = (600.0, 800.0)  # points


def test_points_are_used_as_is():
    assert Position.pt(10, 20, 30, 40).resolve(*PAGE) == (10, 20, 30, 40)


def test_pixels_are_96_per_inch():
    assert Position.px(96, 192, 48, 24).resolve(*PAGE) == (72, 144, 36, 18)


def test_percent_is_relative_to_page_width_for_x_and_width_and_height_for_y_and_height():
    assert Position.pct(10, 50, 25, 5).resolve(*PAGE) == (60, 400, 150, 40)


def test_units_can_be_mixed_with_suffixes():
    pos = Position(x="60%", y="10%", width="96px", height=30)  # bare number follows `unit` (pt)

    assert pos.resolve(*PAGE) == (360, 80, 72, 30)


def test_default_unit_applies_to_bare_numbers_and_suffix_overrides_it():
    pos = Position(x=96, y="50pt", width=96, height=0, unit="px")

    assert pos.resolve(*PAGE) == (72, 50, 72, 0)


@pytest.mark.parametrize("text,expected", [("12.5%", 75.0), (" 12 % ", 72.0), ("-5pt", -5.0), (".5px", 0.375)])
def test_length_strings(text, expected):
    x = Position(x=text, y=0).resolve(*PAGE)[0]

    assert x == pytest.approx(expected)


def test_width_and_height_default_to_zero_and_null_means_zero():
    assert Position(x=1, y=2).resolve(*PAGE) == (1, 2, 0, 0)
    assert Position(x=1, y=2, width=None, height=None).resolve(*PAGE) == (1, 2, 0, 0)


@pytest.mark.parametrize("bad", ["abc", "10em", "10 %%", "", "1,5", True])
def test_bad_lengths_are_rejected(bad):
    with pytest.raises(ValidationError):
        Position(x=bad, y=0)


def test_negative_size_is_rejected_but_negative_offsets_are_allowed():
    with pytest.raises(ValidationError, match="cannot be negative"):
        Position(x=0, y=0, width=-1)
    with pytest.raises(ValidationError, match="cannot be negative"):
        Position(x=0, y=0, height="-5%")
    assert Position(x=-10, y=-10, width=5, height=5).resolve(*PAGE)[:2] == (-10, -10)


def test_unknown_unit_is_rejected():
    with pytest.raises(ValidationError):
        Position(x=0, y=0, unit="mm")


def test_round_trips_through_json():
    pos = Position(x="60%", y=10, width="180px", height=60, unit="pt")

    again = Position.model_validate_json(pos.model_dump_json())

    assert again == pos and again.resolve(*PAGE) == pos.resolve(*PAGE)
