from __future__ import annotations

import io
import re
from dataclasses import dataclass

from svgelements import SVG, Close, CubicBezier, Group, Line, Move, Path, QuadraticBezier, Shape

from techpack.models import BBox, PathMM, Point

MM_PER_PX = 25.4 / 96  # svgelements приводит все координаты к px при 96 dpi
_WIDTH_RE = re.compile(r'<svg\b[^>]*?\swidth="\s*([\d.]+)\s*([a-zA-Z%]*)\s*"', re.S)
_PRINT_ID_RE = re.compile(r"^n_\d+_print\d+$")


@dataclass(frozen=True)
class RawScheme:
    usable: bool
    reason: str | None
    size_mm: tuple[float, float]
    outlines: tuple[tuple[PathMM, BBox], ...]
    prints: tuple[tuple[str, tuple[Point, ...]], ...]


def _unusable(reason: str) -> RawScheme:
    return RawScheme(False, reason, (0.0, 0.0), (), ())


def _mm(point) -> Point:
    return (float(point.x) * MM_PER_PX, float(point.y) * MM_PER_PX)


def _segments(shape) -> PathMM:
    path = Path(shape)
    path.approximate_arcs_with_cubics()
    out = []
    for seg in path:
        if isinstance(seg, Move):
            out.append(("M", _mm(seg.end)))
        elif isinstance(seg, Close):
            out.append(("Z",))
        elif isinstance(seg, Line):
            out.append(("L", _mm(seg.end)))
        elif isinstance(seg, CubicBezier):
            out.append(("C", _mm(seg.control1), _mm(seg.control2), _mm(seg.end)))
        elif isinstance(seg, QuadraticBezier):
            s, c, e = seg.start, seg.control, seg.end
            out.append(("C", _mm(s + (c - s) * (2 / 3)), _mm(e + (c - e) * (2 / 3)), _mm(e)))
    return tuple(out)


def parse_scheme(svg_text: str) -> RawScheme:
    match = _WIDTH_RE.search(svg_text)
    unit = (match.group(2) or "px") if match else None
    if unit != "mm":
        return _unusable(f"размеры схемы заданы не в мм ({unit or 'размер не указан'})")

    svg = SVG.parse(io.StringIO(svg_text))
    main = svg.get_element_by_id("main")
    if main is None:
        return _unusable("в схеме нет группы main с контурами изделия")

    outlines = []
    for el in main.select():
        if isinstance(el, Shape):
            bb = el.bbox()
            segs = _segments(el)
            if bb is not None and segs:
                outlines.append((segs, BBox(*(v * MM_PER_PX for v in bb))))

    prints = []
    for el in svg.select():
        if isinstance(el, Group) and el.id and _PRINT_ID_RE.match(str(el.id)):
            points = [
                seg[1]
                for shape in el.select()
                if isinstance(shape, Shape)
                for seg in _segments(shape)
                if seg[0] in ("M", "L")
            ]
            if len(points) >= 3:
                prints.append((str(el.id), tuple(points)))

    size = (float(svg.width) * MM_PER_PX, float(svg.height) * MM_PER_PX)
    return RawScheme(True, None, size, tuple(outlines), tuple(prints))
