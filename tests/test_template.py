import pymupdf
import pytest

from techpack.template import TemplateError, load_template, prepare_page


def test_anchors_and_zone(template_info):
    t = template_info
    assert t.page_size == pytest.approx((841.89, 1218.07), abs=0.01)
    assert t.zone.x0 == pytest.approx(62.22, abs=0.01)
    assert t.zone.x1 == pytest.approx(841.89 - 62.22, abs=0.01)
    assert t.zone.y0 == pytest.approx(586.25 + 10, abs=0.01)
    assert t.zone.y1 == pytest.approx(1115.57 - 10, abs=0.01)
    assert tuple(t.placeholder) == pytest.approx((392.6, 793.84, 449.29, 850.53), abs=0.01)
    assert t.scale_origin == pytest.approx((115.95, 582.79), abs=0.01)
    assert t.footer_label.y1 == pytest.approx(1131.02, abs=0.01)


def test_shield_geometry_is_normalized(template_info):
    g = template_info.shield
    assert g.aspect == pytest.approx(1.0, abs=0.01)
    for path in (g.shield, g.letter):
        assert path[0][0] == "M" and path[-1] == ("Z",)
        points = [p for seg in path for p in seg[1:]]
        assert all(-1e-6 <= x <= 1 + 1e-6 and -1e-6 <= y <= 1 + 1e-6 for x, y in points)
    assert any(seg[0] == "C" for seg in g.shield)


def test_prepare_page_removes_placeholders(template_info):
    page = prepare_page(template_info, 1)[0]
    text = page.get_text()
    assert "Pantone" not in text and "CMYK" not in text
    assert "Цвета для печати:" in text and "M1:1" in text and "Визуализация" in text
    assert not [d for d in page.get_drawings() if d["rect"] in template_info.zone]
    assert len(page.get_drawings()) == 3  # шапка: тёмная плашка, щит-лого, буква


def test_prepare_page_removes_scale_label_when_scaled(template_info):
    text = prepare_page(template_info, 3)[0].get_text()
    assert "M1:1" not in text
    assert "Макет" in text


def test_template_without_anchors_is_error(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "Макет", fontname="notos")
    path = tmp_path / "t.pdf"
    doc.save(path)
    with pytest.raises(TemplateError, match="Цвета для печати"):
        load_template(path)


def test_template_without_placeholder_is_error(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((50, 50), "Макет", fontname="notos")
    page.insert_text((50, 80), "M1:1", fontname="notos")  # отдельной строкой, чтобы не слиться в один span
    page.insert_text((50, 700), "Цвета для печати:", fontname="notos")
    path = tmp_path / "t.pdf"
    doc.save(path)
    with pytest.raises(TemplateError, match="заглушка"):
        load_template(path)
