from __future__ import annotations

import io
import re
from dataclasses import dataclass

from svgelements import SVG, Close, CubicBezier, Group, Line, Move, Path, QuadraticBezier, Shape

from techpack.models import BBox, PathMM, Point

MM_PER_PX = 25.4 / 96  # svgelements приводит все координаты к px при 96 dpi
_WIDTH_RE = re.compile(r'<svg\b[^>]*?\swidth="\s*([\d.]+)\s*([a-zA-Z%]*)\s*"', re.S)
_PRINT_ID_RE = re.compile(r"^n_\d+_print\d+$")
CURVE_SAMPLES = 8  # точек на одну кривую Безье в контуре области нанесения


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


def shape_path(shape) -> PathMM:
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


def _outline_points(shape) -> list[Point]:
    """Точки контура области нанесения; кривые (круг, скругления) сэмплируются."""
    points: list[Point] = []
    for seg in shape_path(shape):
        if seg[0] in ("M", "L"):
            points.append(seg[1])
        elif seg[0] == "C" and points:
            (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points[-1], seg[1], seg[2], seg[3]
            for i in range(1, CURVE_SAMPLES + 1):
                t = i / CURVE_SAMPLES
                a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3
                points.append((a * x0 + b * x1 + c * x2 + d * x3, a * y0 + b * y1 + c * y2 + d * y3))
    return points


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
            segs = shape_path(el)
            if bb is not None and segs:
                outlines.append((segs, BBox(*(v * MM_PER_PX for v in bb))))

    prints = []
    for el in svg.select():
        if isinstance(el, Group) and el.id and _PRINT_ID_RE.match(str(el.id)):
            points = [p for shape in el.select() if isinstance(shape, Shape) for p in _outline_points(shape)]
            if len(points) >= 3:
                prints.append((str(el.id), tuple(points)))

    size = (float(svg.width) * MM_PER_PX, float(svg.height) * MM_PER_PX)
    return RawScheme(True, None, size, tuple(outlines), tuple(prints))
