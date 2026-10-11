import pymupdf
import pytest

from techpack.pdf.shield import draw_shield, shield_size_mm


def test_size_from_height_only():
    assert shield_size_mm(0.8, None, 20) == pytest.approx((16, 20))


def test_size_from_width_only():
    assert shield_size_mm(0.8, 16, None) == pytest.approx((16, 20))


def test_size_fits_box_and_keeps_aspect():
    assert shield_size_mm(1.0, 30, 20) == pytest.approx((20, 20))
    assert shield_size_mm(1.0, 20, 30) == pytest.approx((20, 20))


def test_default_size():
    assert shield_size_mm(1.0, None, None) == (20.0, 20.0)


@pytest.mark.parametrize("w,h", [(0, None), (None, -5), (10, 0)])
def test_non_positive_size_rejected(w, h):
    with pytest.raises(ValueError, match="больше 0"):
        shield_size_mm(1.0, w, h)


def _draw(template_info, variant):
    doc = pymupdf.open()
    page = doc.new_page()
    rect = pymupdf.Rect(100, 100, 156.69, 156.69)
    draw_shield(page, template_info.shield, rect, variant)
    return page, rect


def test_yellow_shield_uses_variant_cmyk(template_info, config):
    page, rect = _draw(template_info, config.variants["yellow"])
    content = page.read_contents().decode("latin1")
    assert "0 .13 1 0 k" in content
    assert ".5 .5 .5 1 k" in content
    drawings = page.get_drawings()
    assert len(drawings) == 2
    assert tuple(drawings[0]["rect"]) == pytest.approx(tuple(rect), abs=0.05)


def test_knockout_shield_is_single_even_odd_path(template_info, config):
    page, rect = _draw(template_info, config.variants["white"])
    drawings = page.get_drawings()
    assert len(drawings) == 1
    assert drawings[0]["even_odd"] is True
    assert tuple(drawings[0]["rect"]) == pytest.approx(tuple(rect), abs=0.05)
    assert "0 0 0 0 k" in page.read_contents().decode("latin1")


def test_white_shield_gets_outline_to_stay_visible(template_info, config):
    page, _ = _draw(template_info, config.variants["white"])
    assert page.get_drawings()[0]["color"] is not None


def test_colored_shield_has_no_outline(template_info, config):
    page, _ = _draw(template_info, config.variants["yellow"])
    assert all(d["color"] is None for d in page.get_drawings())
