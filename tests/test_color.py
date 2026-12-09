import pytest

from pdfcompose.color import dash_for_style, hex_to_rgb01

# Regression: every 6-letter CSS colour name must resolve to its hex value
# rather than raising ValueError from a length-only check that never verified
# the characters were actually hex digits.
CSS_NAME_CASES = [
    ("purple", (0x80 / 255, 0x00 / 255, 0x80 / 255)),
    ("orange", (0xFF / 255, 0xA5 / 255, 0x00 / 255)),
    ("yellow", (0xFF / 255, 0xFF / 255, 0x00 / 255)),
    ("silver", (0xC0 / 255, 0xC0 / 255, 0xC0 / 255)),
    ("indigo", (0x4B / 255, 0x00 / 255, 0x82 / 255)),
    ("violet", (0xEE / 255, 0x82 / 255, 0xEE / 255)),
    ("tomato", (0xFF / 255, 0x63 / 255, 0x47 / 255)),
    ("maroon", (0x80 / 255, 0x00 / 255, 0x00 / 255)),
]


@pytest.mark.parametrize("name,expected", CSS_NAME_CASES)
def test_css_names_do_not_crash_and_resolve_to_real_color(name, expected):
    assert hex_to_rgb01(name) == pytest.approx(expected)


def test_red_resolves_as_css_name_not_mangled_hex_shorthand():
    # 'red' is 3 chars, so the old code treated it as hex shorthand and
    # expanded it to 'rreedd' -> ValueError. Name lookup must win first.
    assert hex_to_rgb01("red") == pytest.approx((1.0, 0.0, 0.0))


def test_css_name_lookup_is_case_insensitive():
    assert hex_to_rgb01("Purple") == hex_to_rgb01("purple") == hex_to_rgb01("PURPLE")


def test_three_char_hex_shorthand_still_expands():
    assert hex_to_rgb01("fff") == pytest.approx((1.0, 1.0, 1.0))


@pytest.mark.parametrize("value", ["", None])
def test_empty_or_none_falls_back_to_default(value):
    assert hex_to_rgb01(value) == pytest.approx((0.0, 0.0, 0.0))
    assert hex_to_rgb01(value, default="#ff0000") == pytest.approx((1.0, 0.0, 0.0))


@pytest.mark.parametrize("value", ["#GGGGGG", "rgb(1,2,3)", "notacolor"])
def test_malformed_values_fall_back_to_default_instead_of_raising(value):
    assert hex_to_rgb01(value) == pytest.approx((0.0, 0.0, 0.0))


@pytest.mark.parametrize("value", ["#ff0000", "ff0000"])
def test_valid_hex_with_or_without_hash(value):
    assert hex_to_rgb01(value) == pytest.approx((1.0, 0.0, 0.0))


def test_dash_for_style_known_and_unknown():
    assert dash_for_style("solid") is None
    assert dash_for_style("dashed") == "[3 3] 0"
    assert dash_for_style("unknownstyle") is None
    assert dash_for_style(None) is None
