from techpack.web.render import scheme_svg
from tests.helpers import box_scheme, scheme_for


def test_svg_has_outlines_and_clickable_areas():
    svg = str(scheme_svg(scheme_for("177480")))
    assert svg.startswith('<svg class="scheme" viewBox="0 0 220.2 150.2"')
    assert svg.count('class="outline"') == 2
    assert svg.count('class="area"') == 4
    assert 'data-value="place1:0"' in svg and 'data-value="place2:1"' in svg
    # мелкая область (60×59) идёт после крупной (60×75), чтобы быть сверху и ловить клик
    assert svg.index('data-value="place1:1"') < svg.index('data-value="place1:0"')


def test_svg_escapes_names():
    s = box_scheme(10, 10)
    place = s.places[0]
    evil = type(place)(place.id, '<script>alert(1)</script>', place.part_id, place.areas)
    svg = str(scheme_svg(type(s)(s.index, s.usable, s.reason, s.size_mm, s.parts, (evil,))))
    assert "<script>" not in svg and "&lt;script&gt;" in svg
