from techpack.scheme.parts import build_scheme
from techpack.scheme.svg import RawScheme
from tests.helpers import scheme_for, square


def test_zippa_two_sides():
    s = scheme_for("177480")
    assert s.usable
    assert [(round(p.bbox.width), round(p.bbox.height)) for p in s.parts] == [(105, 150), (105, 150)]
    assert [p.name for p in s.places] == ["сторона а", "сторона b"]
    side_a = s.places[0]
    assert side_a.id == "place1" and side_a.part_id == "part1"
    assert [a.methods[0].title for a in side_a.areas] == ["SH1: Шелкография (1 цвет)", "SL1: Наклейка бумажная"]
    assert (round(side_a.areas[0].bbox.width), round(side_a.areas[0].bbox.height)) == (60, 59)
    assert s.places[1].part_id == "part2"


def test_box_four_parts_six_places():
    s = scheme_for("165000")
    assert len(s.parts) == 4
    by_name = {p.name: p for p in s.places}
    assert set(by_name) == {
        "светлая лента, конец 1", "светлая лента, конец 2",
        "темная лента, конец 1", "темная лента, конец 2",
        "крышка, снаружи", "крышка, внутри",
    }
    light = by_name["светлая лента, конец 1"].part_id
    dark = by_name["темная лента, конец 1"].part_id
    assert by_name["светлая лента, конец 2"].part_id == light
    assert by_name["темная лента, конец 2"].part_id == dark
    assert light != dark
    assert by_name["крышка, снаружи"].part_id != by_name["крышка, внутри"].part_id
    assert all(len(p.areas) == 1 for p in s.places)


def test_flash_unnamed_places_one_per_part():
    s = scheme_for("172889")
    assert len(s.parts) == 4 and len(s.places) == 4
    assert [p.name for p in s.places] == [
        "Место 1, деталь 1", "Место 2, деталь 2", "Место 3, деталь 3", "Место 4, деталь 4",
    ]
    assert len({p.part_id for p in s.places}) == 4


def test_set_px_scheme_is_unusable():
    s = scheme_for("164402", 2)
    assert not s.usable and "px" in s.reason
    assert s.parts == () and s.places == ()


def test_fallback_places_when_no_print_areas():
    raw = RawScheme(True, None, (100.0, 50.0), (square(0, 0, 40, 50), square(60, 0, 100, 50)), ())
    s = build_scheme(0, raw, {}, {})
    assert [p.name for p in s.places] == ["Деталь 1", "Деталь 2"]
    assert s.places[1].areas[0].bbox.center == (80, 25)
    assert s.places[1].areas[0].methods == ()


def test_same_name_on_two_parts_gives_two_places():
    raw = RawScheme(
        True, None, (100.0, 50.0),
        (square(0, 0, 40, 50), square(60, 0, 100, 50)),
        (("n_1_print1", ((10, 10), (30, 10), (30, 30), (10, 30))),
         ("n_1_print2", ((70, 10), (90, 10), (90, 30), (70, 30)))),
    )
    layers = {"n_1_print1": ("сторона а", ()), "n_1_print2": ("сторона а", ())}
    s = build_scheme(0, raw, layers, {})
    assert [p.name for p in s.places] == ["сторона а (деталь 1)", "сторона а (деталь 2)"]


def test_scheme_without_outlines_is_unusable():
    s = build_scheme(0, RawScheme(True, None, (10.0, 10.0), (), ()), {}, {})
    assert not s.usable and "контуров" in s.reason


def test_part_names_from_places():
    assert [p.name for p in scheme_for("177480").parts] == ["сторона а", "сторона b"]
    assert {p.name for p in scheme_for("165000").parts} == {
        "крышка, снаружи", "крышка, внутри", "светлая лента", "темная лента",
    }
    assert [p.name for p in scheme_for("172889").parts] == ["Деталь 1", "Деталь 2", "Деталь 3", "Деталь 4"]


def test_part_name_without_common_head_falls_back():
    raw = RawScheme(
        True, None, (40.0, 50.0), (square(0, 0, 40, 50),),
        (("n_1_print1", ((5, 5), (15, 5), (15, 15), (5, 15))),
         ("n_1_print2", ((20, 20), (30, 20), (30, 30), (20, 30)))),
    )
    s = build_scheme(0, raw, {"n_1_print1": ("лицо", ()), "n_1_print2": ("оборот", ())}, {})
    assert s.parts[0].name == "Деталь 1"


def test_fallback_part_names():
    raw = RawScheme(True, None, (100.0, 50.0), (square(0, 0, 40, 50), square(60, 0, 100, 50)), ())
    assert [p.name for p in build_scheme(0, raw, {}, {}).parts] == ["Деталь 1", "Деталь 2"]
