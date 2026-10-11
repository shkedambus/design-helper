from __future__ import annotations

import pymupdf

from techpack.config import Variant
from techpack.pdf.draw import trace
from techpack.pdf.template import ShieldGeometry

DEFAULT_HEIGHT_MM = 20.0
WHITE_OUTLINE = (0, 0, 0, 0.3)


def shield_size_mm(aspect: float, width_mm: float | None, height_mm: float | None) -> tuple[float, float]:
    for value in (width_mm, height_mm):
        if value is not None and value <= 0:
            raise ValueError("Размер щита должен быть больше 0 мм")
    if width_mm is None and height_mm is None:
        height_mm = DEFAULT_HEIGHT_MM
    if width_mm is None:
        return (height_mm * aspect, height_mm)
    if height_mm is None:
        return (width_mm, width_mm / aspect)
    if width_mm / height_mm > aspect:
        return (height_mm * aspect, height_mm)
    return (width_mm, width_mm / aspect)


def draw_shield(page: pymupdf.Page, geom: ShieldGeometry, rect: pymupdf.Rect, variant: Variant) -> None:
    def to_pt(p):
        return pymupdf.Point(rect.x0 + p[0] * rect.width, rect.y0 + p[1] * rect.height)

    # белый щит на белом листе не виден — обводим его тонкой серой линией
    outline = WHITE_OUTLINE if not any(variant.shield.cmyk) else None
    shape = page.new_shape()
    if variant.letter == "knockout":
        trace(shape, geom.shield, to_pt)
        trace(shape, geom.letter, to_pt)
        shape.finish(fill=variant.shield.pdf(), color=outline, width=0.3, even_odd=True, closePath=False)
    else:
        trace(shape, geom.shield, to_pt)
        shape.finish(fill=variant.shield.pdf(), color=outline, width=0.3, closePath=False)
        trace(shape, geom.letter, to_pt)
        shape.finish(fill=variant.letter.pdf(), color=None, closePath=False)
    shape.commit()
