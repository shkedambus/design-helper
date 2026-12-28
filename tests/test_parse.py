import pytest

from techpack.gifts.parse import ParseError, parse_page
from techpack.models import BBox, Method, PrintArea, fmt_mm
from tests.helpers import page_html


def test_zippa_page():
    page = parse_page("177480", page_html("177480"))
    assert page.product_id == "177480"
    assert page.article == "13996.00"
    assert page.name == "Пакет с замком Zippa XS, полупрозрачный матовый"
    assert page.color_raw == "полупрозрачный матовый"
    assert len(page.svgs) == 1
    assert page.layers["n_177480_print1"] == ("сторона b", ("136",))
    assert page.layers["n_177480_print4"] == ("сторона а", ("4162",))
    assert page.methods == {"4162": "SH1: Шелкография (1 цвет)", "136": "SL1: Наклейка бумажная"}


def test_box_page_names_and_methods():
    page = parse_page("165000", page_html("165000"))
    assert page.article == "12600.40"
    assert page.color_raw == "темно-синяя"
    assert page.layers["n_165000_print5"] == ("крышка, снаружи", ("4164",))
    assert page.layers["n_165000_print1"] == ("светлая лента, конец 1", ("4128", "4138"))
    assert page.methods["4128"] == "D1: Шелкография с трансфером"


def test_set_page_has_three_schemes_without_layer_names():
    page = parse_page("164402", page_html("164402"))
    assert page.article == "11681.36"
    assert len(page.svgs) == 3
    assert page.layers == {}
    assert page.methods == {}


def test_page_without_scheme():
    page = parse_page("140000", page_html("140000"))
    assert page.article == "52057.30"
    assert page.svgs == ()


def test_page_without_article_raises():
    with pytest.raises(ParseError, match="артикул"):
        parse_page("1", "<html><head><title>Проект 111</title></head><body></body></html>")


def test_fmt_mm():
    assert fmt_mm(59.0) == "59"
    assert fmt_mm(7.5) == "7,5"
    assert fmt_mm(60.04) == "60"
    assert fmt_mm(100.0) == "100"


def test_print_area_label():
    bbox = BBox(0, 0, 60, 59)
    with_method = PrintArea("l1", ((0, 0), (60, 0), (60, 59)), bbox, (Method("4162", "SH1: Шелкография (1 цвет)"),))
    assert with_method.label() == "SH1: Шелкография (1 цвет) 60×59 мм"
    assert PrintArea("l2", ((0, 0), (60, 0), (60, 59)), bbox, ()).label() == "Область 60×59 мм"


def test_bbox_helpers():
    a, b = BBox(0, 0, 10, 10), BBox(10.3, 0, 20, 10)
    assert not a.intersects(b)
    assert a.intersects(b, tol=0.5)
    assert a.union(b) == BBox(0, 0, 20, 10)
    assert BBox.of_points([(1, 5), (3, 2)]) == BBox(1, 2, 3, 5)
    assert a.contains((10, 10)) and not a.contains((10.1, 5))


def test_drawtypeids_in_unexpected_format_still_parse():
    html = (
        "<html><head><title>Кружка, белая (артикул 1.00)</title></head><body>"
        '<button data-svglayerid="n_1_print1" data-name="бок" data-drawtypeids="136"></button>'
        '<button data-svglayerid="n_1_print2" data-drawtypeids="[136,]"></button>'
        "</body></html>"
    )
    page = parse_page("1", html)
    assert page.layers["n_1_print1"] == ("бок", ("136",))
    assert page.layers["n_1_print2"] == (None, ("136",))


def test_empty_page_is_parse_error():
    with pytest.raises(ParseError):
        parse_page("1", "")


def test_print_area_method_label():
    bbox = BBox(0, 0, 60, 59)
    area = PrintArea("l1", ((0, 0), (60, 0), (60, 59)), bbox, (Method("4162", "SH1: Шелкография (1 цвет)"),))
    assert area.method_label() == "SH1: Шелкография (1 цвет)"
    assert PrintArea("l2", ((0, 0), (60, 0), (60, 59)), bbox, ()).method_label() == "Область нанесения"
