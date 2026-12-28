from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

Point = tuple[float, float]
# Сегменты пути: ("M", p) | ("L", p) | ("C", c1, c2, p) | ("Z",); координаты в мм.
PathMM = tuple[tuple, ...]


def fmt_mm(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")


@dataclass(frozen=True)
class BBox:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def center(self) -> Point:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def intersects(self, other: BBox, tol: float = 0.0) -> bool:
        return (
            self.x0 - tol <= other.x1
            and other.x0 - tol <= self.x1
            and self.y0 - tol <= other.y1
            and other.y0 - tol <= self.y1
        )

    def contains(self, point: Point) -> bool:
        return self.x0 <= point[0] <= self.x1 and self.y0 <= point[1] <= self.y1

    def union(self, other: BBox) -> BBox:
        return BBox(min(self.x0, other.x0), min(self.y0, other.y0), max(self.x1, other.x1), max(self.y1, other.y1))

    @staticmethod
    def of_points(points: Iterable[Point]) -> BBox:
        xs, ys = zip(*points)
        return BBox(min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class Method:
    id: str
    title: str


@dataclass(frozen=True)
class PrintArea:
    layer_id: str
    polygon: tuple[Point, ...]
    bbox: BBox
    methods: tuple[Method, ...]

    def label(self) -> str:
        size = f"{fmt_mm(self.bbox.width)}×{fmt_mm(self.bbox.height)} мм"
        if self.methods:
            return f"{', '.join(m.title for m in self.methods)} {size}"
        return f"Область {size}"

    def method_label(self) -> str:
        return ", ".join(m.title for m in self.methods) or "Область нанесения"


@dataclass(frozen=True)
class Part:
    id: str
    bbox: BBox
    paths: tuple[PathMM, ...]
    name: str = ""  # «сторона b», «светлая лента»; подпись детали в техпаке


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    part_id: str
    areas: tuple[PrintArea, ...]  # по возрастанию площади: areas[0] — выбор по умолчанию


@dataclass(frozen=True)
class Scheme:
    index: int
    usable: bool
    reason: str | None
    size_mm: tuple[float, float]
    parts: tuple[Part, ...]
    places: tuple[Place, ...]


@dataclass(frozen=True)
class Product:
    id: str
    article: str
    name: str
    color_hint: str | None
    schemes: tuple[Scheme, ...]


@dataclass(frozen=True)
class Visual:
    """Файл пользователя для раздела «Визуализация»; формат определяется по расширению имени."""

    data: bytes
    filename: str


@dataclass(frozen=True)
class Header:
    """Текст шапки листа: артикул под «Визуализацией» и заголовок «Техпак: <задача> — <мерч>»."""

    article: str = ""
    title_task: str = ""
    title_merch: str = ""

    def title(self) -> str | None:
        """Заголовок для шапки; None — оставить заголовок шаблона."""
        parts = [p.strip() for p in (self.title_task, self.title_merch) if p.strip()]
        return f"Техпак: {' — '.join(parts)}" if parts else None


@dataclass(frozen=True)
class Choices:
    scheme_index: int
    place_id: str
    area_index: int
    product_color: str | None
    variant_id: str
    width_mm: float | None = None
    height_mm: float | None = None
    title_task: str = ""
    title_merch: str = ""
    visual: Visual | None = None


@dataclass(frozen=True)
class BuildResult:
    pdf: bytes
    preview_png: bytes
    warnings: tuple[str, ...]
    layers_pdf: bytes = b""  # страница на слой (LAYERS в pdf/sheet.py), для скрипта Illustrator
