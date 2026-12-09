import pytest

from pdfcompose.geometry import pct_to_px, px_to_pt, swap_for_angle


def test_px_to_pt_default_dpi():
    # 96 px at 96 DPI is exactly 1 inch -> 72 pt.
    assert px_to_pt(96) == pytest.approx(72.0)


def test_px_to_pt_custom_dpi():
    assert px_to_pt(150, dpi=150) == pytest.approx(72.0)


def test_px_to_pt_zero():
    assert px_to_pt(0) == 0.0


def test_pct_to_px_zero_percent():
    assert pct_to_px(0, 200) == 0.0


def test_pct_to_px_full():
    assert pct_to_px(100, 200) == pytest.approx(200.0)


def test_pct_to_px_half():
    assert pct_to_px(50, 200) == pytest.approx(100.0)


@pytest.mark.parametrize("angle", [0, 180])
def test_swap_for_angle_no_swap(angle):
    assert swap_for_angle(300, 200, angle) == (300, 200)


@pytest.mark.parametrize("angle", [90, 270])
def test_swap_for_angle_swaps(angle):
    assert swap_for_angle(300, 200, angle) == (200, 300)
