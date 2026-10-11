from __future__ import annotations

from collections.abc import Callable

import pymupdf

from techpack.models import PathMM, Point


def trace(shape: pymupdf.Shape, path: PathMM, to_pt: Callable[[Point], pymupdf.Point]) -> None:
    """Добавляет путь в Shape; заливку и обводку задаёт последующий shape.finish()."""
    cur = start = None
    for seg in path:
        kind = seg[0]
        if kind == "M":
            cur = start = to_pt(seg[1])
        elif kind == "L":
            point = to_pt(seg[1])
            shape.draw_line(cur, point)
            cur = point
        elif kind == "C":
            c1, c2, point = (to_pt(p) for p in seg[1:])
            shape.draw_bezier(cur, c1, c2, point)
            cur = point
        elif kind == "Z":
            if cur is not None and start is not None and cur != start:
                shape.draw_line(cur, start)
            cur = start
