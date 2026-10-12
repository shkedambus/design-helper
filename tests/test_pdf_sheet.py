import pymupdf
import pytest

from techpack.pdf.sheet import compose, plan_layout, resolve_fonts
from techpack.pdf.shield import load_shield
from techpack.models import Header, Visual
from techpack.pdf.template import PT_PER_MM
from tests.helpers import SHIELD, TEMPLATE, box_scheme, scheme_for

shield = load_shield(SHIELD)


@pytest.fixture
def fonts(tmp_path):
    return resolve_fonts(tmp_path / "no-fonts")


def _page(result):
    return pymupdf.open(stream=result.pdf, filetype="pdf")[0]


def _select(pid, place_name=None):
    s = scheme_for(pid)
    place = next(p for p in s.places if p.name == place_name) if place_name else s.places[0]
    part = next(p for p in s.parts if p.id == place.part_id)
    return s, part, place, place.areas[0]


def _build(template_info, config, fonts, pid, place_name=None, variant="yellow", size=(20, 20),
           header=Header(), visual=None):
    s, part, place, area = _select(pid, place_name)
    result = compose(template_info, shield, s, place, area, config.variants[variant], size, fonts,
                     header=header, visual=visual)
    return result, plan_layout(template_info, part, area, size), part, area


def test_zippa_draws_only_selected_side(template_info, config, fonts):
    result, _, _, _ = _build(template_info, config, fonts, "177480")
    page = _page(result)
    assert (page.rect.width, page.rect.height) == pytest.approx(template_info.page_size, abs=0.01)
    text = page.get_text()
    for expected in ("M1:1", "Сторона а", "SH1: Шелкография (1 цвет)", "Pantone 108 C", "Цвета для печати:"):
        assert expected in text
    assert "60×59" not in text and "Сторона b" not in text
    outlines = [d["rect"] for d in page.get_drawings() if d["width"] and abs(d["width"] - 0.3) < 0.01]
    union = outlines[0]
    for r in outlines[1:]:
        union |= r
    assert union.width == pytest.approx(105 * PT_PER_MM, abs=1)
    assert result.preview_png.startswith(b"\x89PNG")


def test_shield_dimensions_are_labelled(template_info, config, fonts):
    result, _, _, _ = _build(template_info, config, fonts, "177480", size=(20, 20))
    assert _page(result).get_text().count("20 мм") == 2


def test_shield_is_centered_in_selected_area(template_info, config, fonts):
    result, layout, _, area = _build(template_info, config, fonts, "177480", "сторона b")
    page = _page(result)
    cx, cy = layout.to_pt(area.bbox.center)
    side = 20 * PT_PER_MM
    shields = [
        d for d in page.get_drawings()
        if d.get("fill") and abs(d["rect"].width - side) < 0.1 and abs(d["rect"].height - side) < 0.1
    ]
    assert len(shields) == 1
    r = shields[0]["rect"]
    assert ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2) == pytest.approx((cx, cy), abs=0.05)


def test_wide_part_grows_page_width_and_stretches_header(template_info, config, fonts):
    result, layout, _, _ = _build(template_info, config, fonts, "165000", "светлая лента, конец 1")
    page = _page(result)
    width, height = template_info.page_size
    assert layout.dw > 0 and layout.dh == 0
    assert page.rect.width == pytest.approx(width + layout.dw, abs=0.01)
    original_year = pymupdf.open(TEMPLATE)[0].search_for("2026")[0]
    assert page.search_for("2026")[0].x0 == pytest.approx(original_year.x0 + layout.dw, abs=0.5)
    dpi = 20
    pix = page.get_pixmap(dpi=dpi)
    gap_x = int((width / 2 + layout.dw / 2) * dpi / 72)
    assert sum(pix.pixel(gap_x, int(30 * dpi / 72))) < 150  # плашка шапки тёмная и в растянутой части
    assert "Светлая лента" in page.get_text()
    assert any("Лист увеличен" in w for w in result.warnings)


def test_tall_part_grows_page_height_and_moves_footer(template_info, config, fonts):
    s = box_scheme(100, 300)
    place, part = s.places[0], s.parts[0]
    result = compose(template_info, shield, s, place, place.areas[0], config.variants["yellow"], (20, 20), fonts)
    layout = plan_layout(template_info, part, place.areas[0], (20, 20))
    page = _page(result)
    assert layout.dw == 0 and layout.dh > 0
    assert page.rect.height == pytest.approx(template_info.page_size[1] + layout.dh, abs=0.01)
    label = page.search_for("Цвета для печати:")[0]
    assert label.y0 == pytest.approx(template_info.footer_label.y0 + layout.dh, abs=0.5)
    assert "Деталь 1" in page.get_text()


def test_big_shield_warns(template_info, config, fonts):
    result, _, _, _ = _build(template_info, config, fonts, "177480", size=(100, 100))
    assert any("больше области нанесения" in w for w in result.warnings)


def test_white_swatch_gets_outline(template_info, config, fonts):
    result, _, _, _ = _build(template_info, config, fonts, "177480", variant="white")
    page = _page(result)
    swatches = [d for d in page.get_drawings() if abs(d["rect"].width - 38.51) < 0.1 and d["rect"].y0 > 1100]
    assert len(swatches) == 1
    assert swatches[0]["color"] is not None
    assert "White" in page.get_text()


def test_fallback_font_warning(template_info, config, fonts):
    result, _, _, _ = _build(template_info, config, fonts, "177480")
    assert fonts.fallback
    assert any("TSans" in w for w in result.warnings)


def test_area_label_is_drawn_above_shield(template_info, config, fonts):
    result, _, _, _ = _build(template_info, config, fonts, "172889")  # щит 20 мм больше области 10×15 мм
    content = _page(result).read_contents()
    shield_fill = content.find(b"0 .13 1 0 k")
    label_fill = content.find(b"0 1 0 0 k")  # подпись области: заливка текста CMYK (0,1,0,0)
    assert 0 <= shield_fill < label_fill


def test_header_has_no_seam_when_width_does_not_grow(template_info, config, fonts):
    result, layout, _, _ = _build(template_info, config, fonts, "177480")
    assert layout.dw == 0
    dpi = 36
    ours = _page(result).get_pixmap(dpi=dpi)
    original = pymupdf.open(TEMPLATE)[0].get_pixmap(dpi=dpi)
    header_rows = int(70 * dpi / 72)
    diff = [
        (x, y) for y in range(header_rows) for x in range(ours.width)
        if sum(abs(a - b) for a, b in zip(ours.pixel(x, y), original.pixel(x, y))) > 60
    ]
    assert diff == []


def _header_spans(page, t):
    clip = pymupdf.Rect(0, 0, page.rect.width, t.header_band.y1)
    return [s for b in page.get_text("dict", clip=clip)["blocks"] for line in b.get("lines", []) for s in line["spans"]]


def _title_span(page, t):
    (span,) = [s for s in _header_spans(page, t) if s["text"].startswith("Техпак:")]
    return span


def test_article_comes_from_product(template_info, config, fonts):
    result, *_ = _build(template_info, config, fonts, "177480", header=Header(article="13996.00"))
    text = _page(result).get_text()
    assert "Арт. 13996.00" in text and "44420" not in text


def test_user_title_replaces_template_title_at_same_right_edge(template_info, config, fonts):
    result, *_ = _build(template_info, config, fonts, "177480",
                        header=Header(title_task="Новый год", title_merch="Пакет"))
    page = _page(result)
    span = _title_span(page, template_info)
    assert span["text"] == "Техпак: Новый год — Пакет"
    assert span["bbox"][2] == pytest.approx(template_info.title.rect.x1, abs=1.5)
    assert "Задача" not in page.get_text()
    assert any(s["text"] == "2026" for s in _header_spans(page, template_info))


def test_single_title_field_has_no_dash(template_info, config, fonts):
    result, *_ = _build(template_info, config, fonts, "177480", header=Header(title_merch="Пакет"))
    assert _title_span(_page(result), template_info)["text"] == "Техпак: Пакет"


def test_empty_title_keeps_template_title(template_info, config, fonts):
    result, *_ = _build(template_info, config, fonts, "177480")
    assert _title_span(_page(result), template_info)["text"] == "Техпак: Задача — Мерч"


def test_long_title_shrinks_to_stay_right_of_logo(template_info, config, fonts):
    header = Header(title_task="Новогодняя кампания для клиентов премиального сегмента",
                    title_merch="Пакет с замком Zippa XS, полупрозрачный матовый")
    result, *_ = _build(template_info, config, fonts, "177480", header=header)
    span = _title_span(_page(result), template_info)
    assert span["size"] < template_info.title.size
    assert span["bbox"][0] > template_info.logo_right
    assert span["bbox"][2] == pytest.approx(template_info.title.rect.x1, abs=1.5)


def test_title_moves_with_right_half_on_wide_page(template_info, config, fonts):
    result, layout, _, _ = _build(template_info, config, fonts, "165000", "светлая лента, конец 1",
                                  header=Header(title_task="Новый год"))
    assert layout.dw > 0
    span = _title_span(_page(result), template_info)
    assert span["bbox"][2] == pytest.approx(template_info.title.rect.x1 + layout.dw, abs=1.5)


def test_visual_is_fitted_and_centered_in_visual_zone(template_info, config, fonts):
    png = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 100), False)
    png.clear_with(200)
    result, *_ = _build(template_info, config, fonts, "177480", visual=Visual(png.tobytes("png"), "v.png"))
    (info,) = _page(result).get_image_info()
    box, zone = pymupdf.Rect(info["bbox"]), template_info.visual_zone
    assert box in zone + (-0.5, -0.5, 0.5, 0.5)
    assert box.width / box.height == pytest.approx(3, abs=0.01)
    assert (box.x0 + box.x1) / 2 == pytest.approx((zone.x0 + zone.x1) / 2, abs=0.5)
    assert (box.y0 + box.y1) / 2 == pytest.approx((zone.y0 + zone.y1) / 2, abs=0.5)


def _layers(result):
    return list(pymupdf.open(stream=result.layers_pdf, filetype="pdf"))


def test_layers_pdf_has_three_pages_of_sheet_size(template_info, config, fonts):
    result, layout, _, _ = _build(template_info, config, fonts, "165000", "светлая лента, конец 1")
    assert layout.dw > 0
    layers = _layers(result)
    assert len(layers) == 3
    assert b"techpack-layers-v1" in result.layers_pdf  # по этой метке скрипт Illustrator узнаёт файл
    assert all(p.rect == _page(result).rect for p in layers)


def test_each_layer_holds_only_its_elements(template_info, config, fonts):
    result, *_ = _build(template_info, config, fonts, "177480", header=Header(article="13996.00"))
    base, shield_page, labels = _layers(result)

    base_text = base.get_text()
    assert "Цвета для печати:" in base_text and "Арт. 13996.00" in base_text and "Pantone 108 C" in base_text
    assert "Сторона а" not in base_text and "SH1" not in base_text and " мм" not in base_text

    assert shield_page.get_text().strip() == ""
    assert len(shield_page.get_drawings()) == 2  # щит и буква
    assert b"0 .13 1 0 k" in shield_page.read_contents()

    labels_text = labels.get_text()
    assert "20 мм" in labels_text and "SH1: Шелкография (1 цвет)" in labels_text and "Сторона а" in labels_text
    assert "Цвета для печати" not in labels_text


def test_visual_goes_to_base_layer_and_warns_once(template_info, config, fonts):
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=200, height=100).draw_rect(pymupdf.Rect(10, 10, 190, 90), fill=(0, 0, 1))
    png = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 20), False)
    png.clear_with(50)

    result, *_ = _build(template_info, config, fonts, "177480", visual=Visual(png.tobytes("png"), "v.png"))
    base, shield_page, labels = _layers(result)
    assert len(base.get_image_info()) == 1
    assert shield_page.get_image_info() == [] and labels.get_image_info() == []

    result, *_ = _build(template_info, config, fonts, "177480", visual=Visual(doc.tobytes(), "v.pdf"))
    assert sum("первая" in w for w in result.warnings) == 1
