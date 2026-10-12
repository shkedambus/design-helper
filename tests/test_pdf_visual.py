import pymupdf
import pytest

from techpack.models import Visual
from techpack.pdf.visual import VisualError, place_visual

RECT = pymupdf.Rect(0, 0, 400, 400)
FITTED = (0, 100, 400, 300)  # 2:1 в квадрате 400×400 — по центру


def _png(fmt="png"):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
    pix.clear_with(120)
    return pix.tobytes(fmt)


def _pdf(pages=1):
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page(width=200, height=100).draw_rect(pymupdf.Rect(0, 0, 200, 100), fill=(1, 0, 0))
    return doc.tobytes()


SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
    b'<rect width="200" height="100" fill="red"/></svg>'
)


def _place(data, name):
    page = pymupdf.open().new_page(width=400, height=400)
    warnings = place_visual(page, RECT, Visual(data, name))
    return page, warnings


@pytest.mark.parametrize("fmt,name", [("png", "a.png"), ("jpeg", "a.JPG"), ("jpeg", "a.jpeg")])
def test_raster_is_embedded_as_image(fmt, name):
    page, warnings = _place(_png(fmt), name)
    (info,) = page.get_image_info()
    assert tuple(info["bbox"]) == pytest.approx(FITTED, abs=0.5)
    assert warnings == []


@pytest.mark.parametrize("data,name", [(_pdf(), "a.pdf"), (SVG, "a.svg")])
def test_vector_stays_vector(data, name):
    page, _ = _place(data, name)
    assert page.get_image_info() == []
    drawings = page.get_drawings()
    assert drawings and tuple(drawings[0]["rect"]) == pytest.approx(FITTED, abs=0.5)


def test_multipage_pdf_uses_first_page_with_warning():
    _, warnings = _place(_pdf(pages=3), "a.pdf")
    assert any("первая" in w for w in warnings)


def test_unsupported_format_is_error():
    with pytest.raises(VisualError, match="PNG, JPG, PDF и SVG"):
        _place(b"GIF89a", "a.gif")


@pytest.mark.parametrize("name", ["a.png", "a.pdf", "a.svg"])
def test_broken_file_is_error(name):
    with pytest.raises(VisualError, match="Не удалось открыть"):
        _place(b"definitely not an image", name)
