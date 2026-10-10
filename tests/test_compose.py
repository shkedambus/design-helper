import pymupdf
import pytest

from techpack.compose import compose, compute_layout, resolve_fonts
from techpack.template import PT_PER_MM
from tests.helpers import box_scheme, scheme_for


@pytest.fixture
def fonts(tmp_path):
    return resolve_fonts(tmp_path / "no-fonts")


def _page(result):
    return pymupdf.open(stream=result.pdf, filetype="pdf")[0]


def test_zippa_fits_without_scaling(template_info, config, fonts):
    s = scheme_for("177480")
    area = s.places[0].areas[0]
    result = compose(template_info, s, area, config.variants["yellow"], (20, 20), fonts)
    assert result.scale == 1
    page = _page(result)
    assert (page.rect.width, page.rect.height) == pytest.approx(template_info.page_size, abs=0.01)
    text = page.get_text()
    for expected in ("M1:1", "Pantone 108 C", "CMYK 0/13/100/0", "Pantone Black 6 C",
                     "SH1: Шелкография (1 цвет) 60×59 мм", "Цвета для печати:"):
        assert expected in text
    assert result.preview_png.startswith(b"\x89PNG")


def test_shield_is_centered_in_selected_area(template_info, config, fonts):
    s = scheme_for("177480")
    area = s.places[1].areas[0]
    page = _page(compose(template_info, s, area, config.variants["yellow"], (20, 20), fonts))
    layout = compute_layout(template_info, s.size_mm)
    cx, cy = layout.to_pt(area.bbox.center)
    side = 20 * PT_PER_MM
    shields = [
        d for d in page.get_drawings()
        if d.get("fill") and abs(d["rect"].width - side) < 0.1 and abs(d["rect"].height - side) < 0.1
    ]
    assert len(shields) == 1
    r = shields[0]["rect"]
    assert ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2) == pytest.approx((cx, cy), abs=0.05)


def test_box_is_scaled_down(template_info, config, fonts):
    s = scheme_for("165000")
    result = compose(template_info, s, s.places[0].areas[0], config.variants["yellow"], (20, 20), fonts)
    assert result.scale == 3
    text = _page(result).get_text()
    assert "M1:3" in text and "M1:1" not in text
    assert any("1:3" in w for w in result.warnings)


def test_tall_scheme_grows_page_and_moves_footer(template_info, config, fonts):
    s = box_scheme(100, 300)
    result = compose(template_info, s, s.places[0].areas[0], config.variants["yellow"], (20, 20), fonts)
    delta = 300 * PT_PER_MM - template_info.zone.height
    page = _page(result)
    assert page.rect.height == pytest.approx(template_info.page_size[1] + delta, abs=0.01)
    label = page.search_for("Цвета для печати:")[0]
    assert label.y0 == pytest.approx(template_info.footer_label.y0 + delta, abs=0.5)


def test_wide_and_tall_scheme_scales_then_grows(template_info):
    layout = compute_layout(template_info, (600, 1500))
    assert layout.scale == 3
    assert layout.delta == pytest.approx(1500 * PT_PER_MM / 3 - template_info.zone.height)
    assert layout.k == pytest.approx(PT_PER_MM / 3)


def test_big_shield_warns(template_info, config, fonts):
    s = scheme_for("177480")
    result = compose(template_info, s, s.places[0].areas[0], config.variants["yellow"], (100, 100), fonts)
    assert any("больше области нанесения" in w for w in result.warnings)


def test_white_swatch_gets_outline(template_info, config, fonts):
    s = scheme_for("177480")
    page = _page(compose(template_info, s, s.places[0].areas[0], config.variants["white"], (20, 20), fonts))
    swatches = [d for d in page.get_drawings() if abs(d["rect"].width - 38.51) < 0.1 and d["rect"].y0 > 1100]
    assert len(swatches) == 1
    assert swatches[0]["color"] is not None
    assert "White" in page.get_text()


def test_fallback_font_warning(template_info, config, fonts):
    s = scheme_for("177480")
    result = compose(template_info, s, s.places[0].areas[0], config.variants["yellow"], (20, 20), fonts)
    assert fonts.fallback
    assert any("TSans" in w for w in result.warnings)


def test_area_label_is_drawn_above_shield(template_info, config, fonts):
    s = scheme_for("172889")  # щит 20 мм больше области 10×15 мм и накрывает её
    page = _page(compose(template_info, s, s.places[0].areas[0], config.variants["yellow"], (20, 20), fonts))
    content = page.read_contents()
    shield_fill = content.find(b"0 .13 1 0 k")
    label_fill = content.find(b"0 1 0 0 k")  # подпись области: заливка текста CMYK (0,1,0,0)
    assert 0 <= shield_fill < label_fill
