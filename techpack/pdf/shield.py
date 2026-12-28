from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf
from svgelements import SVG

from techpack.config import Variant
from techpack.models import PathMM
from techpack.pdf.draw import trace
from techpack.scheme.svg import shape_path

DEFAULT_HEIGHT_MM = 20.0
WHITE_OUTLINE = (0, 0, 0, 0.3)
SHIELD_ID, LETTER_ID = "shield", "letter"


class ShieldError(Exception):
    """Файл щита не подходит; текст объясняет, что исправить."""


@dataclass(frozen=True)
class ShieldGeometry:
    aspect: float  # ширина / высота
    shield: PathMM  # координаты 0..1 внутри bbox щита
    letter: PathMM


def load_shield(path: Path) -> ShieldGeometry:
    """Форма щита из SVG: контуры id="shield" и id="letter"; единицы и масштаб файла не важны."""
    try:
        svg = SVG.parse(str(path))
    except Exception as e:
        raise ShieldError(f"не удалось открыть файл щита {path}: {e}") from e
    shapes = {}
    for el_id in (SHIELD_ID, LETTER_ID):
        el = svg.get_element_by_id(el_id)
        path_ = shape_path(el) if el is not None else ()
        if not path_:
            raise ShieldError(f'в файле щита {path} нет контура с id="{el_id}"')
        shapes[el_id] = path_

    def bbox(p: PathMM) -> tuple[float, float, float, float]:
        xs, ys = zip(*(pt for seg in p for pt in seg[1:]))
        return min(xs), min(ys), max(xs), max(ys)

    x0, y0, x1, y1 = bbox(shapes[SHIELD_ID])
    lx0, ly0, lx1, ly1 = bbox(shapes[LETTER_ID])
    eps = 1e-6 * max(x1 - x0, y1 - y0)
    if lx0 < x0 - eps or ly0 < y0 - eps or lx1 > x1 + eps or ly1 > y1 + eps:
        raise ShieldError(f'в файле щита {path} контур id="{LETTER_ID}" должен лежать внутри id="{SHIELD_ID}"')

    def norm(p: PathMM) -> PathMM:
        return tuple(
            (seg[0], *(((x - x0) / (x1 - x0), (y - y0) / (y1 - y0)) for x, y in seg[1:])) for seg in p
        )

    return ShieldGeometry((x1 - x0) / (y1 - y0), norm(shapes[SHIELD_ID]), norm(shapes[LETTER_ID]))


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


def default_shield_size_mm(aspect: float, area_w: float, area_h: float) -> tuple[float, float]:
    """Размер, когда пользователь его не задал: 20 мм по высоте, но не больше области нанесения."""
    w, h = shield_size_mm(aspect, None, None)
    k = min(1.0, area_w / w, area_h / h)
    return (w * k, h * k)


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
