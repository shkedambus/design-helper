import pytest

from techpack.gifts.parse import parse_page
from techpack.models import BBox
from techpack.scheme.svg import parse_scheme
from tests.helpers import page_html


def _raw(pid, index=0):
    return parse_scheme(parse_page(pid, page_html(pid)).svgs[index])


def test_zippa_scheme_geometry():
    raw = _raw("177480")
    assert raw.usable and raw.reason is None
    assert raw.size_mm == pytest.approx((220.2, 150.2), abs=0.01)
    assert len(raw.outlines) == 22
    prints = dict(raw.prints)
    assert set(prints) == {f"n_177480_print{i}" for i in range(1, 5)}
    bb = BBox.of_points(prints["n_177480_print1"])
    assert (bb.x0, bb.y0, bb.x1, bb.y1) == pytest.approx((137.6, 50.1, 197.6, 125.1), abs=0.01)


def test_outline_paths_are_mm_segments():
    raw = _raw("177480")
    kinds = {seg[0] for path, _ in raw.outlines for seg in path}
    assert kinds <= {"M", "L", "C", "Z"}
    assert "C" in kinds
    for path, bbox in raw.outlines:
        assert path[0][0] == "M"
        assert -0.01 <= bbox.x0 <= bbox.x1 <= 220.3
        assert -0.01 <= bbox.y0 <= bbox.y1 <= 150.3


def test_box_scheme_size():
    raw = _raw("165000")
    assert raw.usable
    assert raw.size_mm == pytest.approx((690.21, 508.85), abs=0.01)
    assert len(raw.prints) == 6


def test_px_scheme_is_unusable():
    raw = _raw("164402", 2)
    assert not raw.usable
    assert "px" in raw.reason


def test_scheme_without_main_group_is_unusable():
    raw = parse_scheme(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" viewBox="0 0 1000 1000">'
        '<g id="other"/></svg>'
    )
    assert not raw.usable
    assert "main" in raw.reason


def test_curved_print_area_is_kept():
    raw = parse_scheme(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 10000 10000">'
        '<g id="main"><rect x="0" y="0" width="10000" height="10000"/></g>'
        '<g id="n_1_print1"><circle cx="5000" cy="5000" r="2000"/></g></svg>'
    )
    ((layer_id, polygon),) = raw.prints
    bb = BBox.of_points(polygon)
    assert layer_id == "n_1_print1"
    assert (bb.x0, bb.y0, bb.x1, bb.y1) == pytest.approx((30, 30, 70, 70), abs=0.5)
