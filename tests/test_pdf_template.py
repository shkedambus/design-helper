import pymupdf
import pytest

from techpack.pdf.template import TemplateError, load_template, prepare_page


def test_anchors_and_zone(template_info):
    t = template_info
    assert t.page_size == pytest.approx((841.89, 1218.07), abs=0.01)
    assert t.zone.x0 == pytest.approx(62.22, abs=0.01)
    assert t.zone.x1 == pytest.approx(841.89 - 62.22, abs=0.01)
    assert t.zone.y0 == pytest.approx(586.25 + 10, abs=0.01)
    assert t.zone.y1 == pytest.approx(1115.57 - 10, abs=0.01)
    assert tuple(t.header_band) == pytest.approx((0, 0, 841.89, 63.5), abs=0.1)
    assert t.footer_label.y1 == pytest.approx(1131.02, abs=0.01)


def test_prepare_page_removes_placeholders(template_info):
    page = prepare_page(template_info)[0]
    text = page.get_text()
    assert "Pantone" not in text and "CMYK" not in text
    assert "Цвета для печати:" in text and "M1:1" in text and "Визуализация" in text
    assert not [d for d in page.get_drawings() if d["rect"] in template_info.zone]
    assert len(page.get_drawings()) == 3  # шапка: тёмная плашка, щит-лого, буква


def test_template_without_anchors_is_error(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "Макет", fontname="notos")
    path = tmp_path / "t.pdf"
    doc.save(path)
    with pytest.raises(TemplateError, match="Цвета для печати"):
        load_template(path)


def _bare_template(tmp_path, extra=None):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((50, 50), "Макет", fontname="notos")
    page.insert_text((50, 80), "M1:1", fontname="notos")  # отдельной строкой, чтобы не слиться в один span
    page.insert_text((50, 700), "Цвета для печати:", fontname="notos")
    if extra:
        extra(page)
    path = tmp_path / "t.pdf"
    doc.save(path)
    return path


def test_template_without_placeholder_loads(tmp_path):
    t = load_template(_bare_template(tmp_path))
    assert t.zone.y0 < t.zone.y1


def test_prepare_page_clears_whole_maket_zone(tmp_path):
    def extra(page):
        page.draw_rect(pymupdf.Rect(100, 200, 300, 400), fill=(1, 0, 0))
        page.draw_rect(pymupdf.Rect(400, 500, 420, 520), fill=(0, 1, 0))
        page.insert_text((100, 450), "Пример макета", fontname="notos")

    t = load_template(_bare_template(tmp_path, extra))
    page = prepare_page(t)[0]
    assert not [d for d in page.get_drawings() if d["rect"].intersects(t.zone)]
    text = page.get_text()
    assert "Пример макета" not in text and "Макет" in text and "Цвета для печати:" in text
