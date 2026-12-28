import pymupdf
import pytest

from techpack.pdf.shield import ShieldError, default_shield_size_mm, draw_shield, load_shield, shield_size_mm


def test_size_from_height_only():
    assert shield_size_mm(0.8, None, 20) == pytest.approx((16, 20))


def test_size_from_width_only():
    assert shield_size_mm(0.8, 16, None) == pytest.approx((16, 20))


def test_size_fits_box_and_keeps_aspect():
    assert shield_size_mm(1.0, 30, 20) == pytest.approx((20, 20))
    assert shield_size_mm(1.0, 20, 30) == pytest.approx((20, 20))


def test_default_size():
    assert shield_size_mm(1.0, None, None) == (20.0, 20.0)


@pytest.mark.parametrize("aspect,area,expected", [
    (1.0, (80, 110), (20, 20)),  # большая область — обычные 20 мм
    (1.0, (15, 40), (15, 15)),
    (1.0, (30, 10), (10, 10)),
    (0.8, (100, 100), (16, 20)),
    (0.8, (12, 100), (12, 15)),
])
def test_default_size_fits_area(aspect, area, expected):
    assert default_shield_size_mm(aspect, *area) == pytest.approx(expected)


@pytest.mark.parametrize("w,h", [(0, None), (None, -5), (10, 0)])
def test_non_positive_size_rejected(w, h):
    with pytest.raises(ValueError, match="больше 0"):
        shield_size_mm(1.0, w, h)


def _svg(tmp_path, body, viewbox="0 0 400 200"):
    path = tmp_path / "shield.svg"
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}">{body}</svg>', encoding="utf-8")
    return path


def test_shield_file_geometry_is_normalized(shield):
    assert shield.aspect == pytest.approx(1.0, abs=0.01)
    for path in (shield.shield, shield.letter):
        assert path[0][0] == "M" and path[-1] == ("Z",)
        points = [p for seg in path for p in seg[1:]]
        assert all(-1e-6 <= x <= 1 + 1e-6 and -1e-6 <= y <= 1 + 1e-6 for x, y in points)
    assert any(seg[0] == "C" for seg in shield.shield)


def test_shield_is_normalized_whatever_units_and_transforms(tmp_path):
    g = load_shield(_svg(tmp_path, '''<g transform="translate(100,0)">
        <rect id="shield" x="0" y="0" width="200" height="100"/>
        <rect id="letter" x="50" y="25" width="100" height="50"/></g>'''))
    assert g.aspect == pytest.approx(2.0)
    letter = {(round(x, 6), round(y, 6)) for seg in g.letter for x, y in seg[1:]}
    assert {(0.25, 0.25), (0.75, 0.75)} <= letter


@pytest.mark.parametrize("body,message", [
    ('<rect id="shield" width="10" height="10"/>', "letter"),
    ('<rect id="letter" width="10" height="10"/>', "shield"),
    ('<rect id="shield" width="10" height="10"/><rect id="letter" x="20" width="5" height="5"/>', "внутри"),
])
def test_bad_shield_file_is_error(tmp_path, body, message):
    with pytest.raises(ShieldError, match=message):
        load_shield(_svg(tmp_path, body))


def test_missing_shield_file_is_error(tmp_path):
    with pytest.raises(ShieldError, match="nope.svg"):
        load_shield(tmp_path / "nope.svg")


def _draw(shield, variant):
    doc = pymupdf.open()
    page = doc.new_page()
    rect = pymupdf.Rect(100, 100, 156.69, 156.69)
    draw_shield(page, shield, rect, variant)
    return page, rect


def test_yellow_shield_uses_variant_cmyk(shield, config):
    page, rect = _draw(shield, config.variants["yellow"])
    content = page.read_contents().decode("latin1")
    assert "0 .13 1 0 k" in content
    assert ".5 .5 .5 1 k" in content
    drawings = page.get_drawings()
    assert len(drawings) == 2
    assert tuple(drawings[0]["rect"]) == pytest.approx(tuple(rect), abs=0.05)


def test_knockout_shield_is_single_even_odd_path(shield, config):
    page, rect = _draw(shield, config.variants["white"])
    drawings = page.get_drawings()
    assert len(drawings) == 1
    assert drawings[0]["even_odd"] is True
    assert tuple(drawings[0]["rect"]) == pytest.approx(tuple(rect), abs=0.05)
    assert "0 0 0 0 k" in page.read_contents().decode("latin1")


def test_white_shield_gets_outline_to_stay_visible(shield, config):
    page, _ = _draw(shield, config.variants["white"])
    assert page.get_drawings()[0]["color"] is not None


def test_colored_shield_has_no_outline(shield, config):
    page, _ = _draw(shield, config.variants["yellow"])
    assert all(d["color"] is None for d in page.get_drawings())
