from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from techpack.config import Swatch, Variant
from techpack.models import BuildResult, Point, PrintArea, Scheme, fmt_mm
from techpack.pdfdraw import trace
from techpack.shield import draw_shield
from techpack.template import (
    PT_PER_MM, SCALE_FONT_SIZE, SWATCH_FONT_SIZE, SWATCH_RADIUS, SWATCH_SIZE, SWATCH_STEP_X,
    SWATCH_TEXT_BASELINES, SWATCH_TEXT_DX, SWATCH_TOP_GAP, TemplateInfo, prepare_page,
)

OUTLINE_CMYK = (0, 0, 0, 1)
OUTLINE_WIDTH = 0.3
AREA_CMYK = (0, 1, 0, 0)
AREA_WIDTH = 0.5
AREA_LABEL_SIZE = 7.0
TEXT_CMYK = (0, 0, 0, 1)
WHITE_SWATCH_STROKE = (0, 0, 0, 0.3)
PREVIEW_DPI = 50


@dataclass(frozen=True)
class Fonts:
    regular: str
    bold: str
    regular_file: Path | None
    bold_file: Path | None
    fallback: bool


def resolve_fonts(fonts_dir: Path) -> Fonts:
    def find(stem: str) -> Path | None:
        for ext in (".otf", ".ttf"):
            candidate = Path(fonts_dir) / f"{stem}{ext}"
            if candidate.exists():
                return candidate
        return None

    regular, bold = find("TSans-Regular"), find("TSans-Bold")
    if regular and bold:
        return Fonts("tsans", "tsansbo", regular, bold, False)
    return Fonts("notos", "notosbo", None, None, True)


@dataclass(frozen=True)
class Layout:
    scale: int  # N в «M1:N»
    delta: float  # на сколько pt вырос лист по высоте
    origin: pymupdf.Point  # левый верхний угол схемы на листе
    k: float  # pt на 1 мм схемы с учётом масштаба

    def to_pt(self, p: Point) -> pymupdf.Point:
        return pymupdf.Point(self.origin.x + p[0] * self.k, self.origin.y + p[1] * self.k)


def compute_layout(t: TemplateInfo, size_mm: tuple[float, float]) -> Layout:
    w, h = size_mm[0] * PT_PER_MM, size_mm[1] * PT_PER_MM
    scale = max(1, math.ceil(w / t.zone.width - 1e-9))
    w, h = w / scale, h / scale
    delta = max(0.0, h - t.zone.height)
    origin = pymupdf.Point(t.zone.x0 + (t.zone.width - w) / 2, t.zone.y0 + (t.zone.height + delta - h) / 2)
    return Layout(scale, delta, origin, PT_PER_MM / scale)


def _text(page, pos, text, fonts: Fonts, *, bold: bool, size: float, color) -> None:
    name, file = (fonts.bold, fonts.bold_file) if bold else (fonts.regular, fonts.regular_file)
    page.insert_text(pos, text, fontsize=size, fontname=name, fontfile=str(file) if file else None, color=color)


def _draw_scheme(page, scheme: Scheme, area: PrintArea, layout: Layout, fonts: Fonts) -> None:
    shape = page.new_shape()
    for part in scheme.parts:
        for path in part.paths:
            trace(shape, path, layout.to_pt)
    shape.finish(color=OUTLINE_CMYK, fill=None, width=OUTLINE_WIDTH, closePath=False)
    shape.draw_polyline([layout.to_pt(p) for p in area.polygon])
    shape.finish(color=AREA_CMYK, fill=None, width=AREA_WIDTH, dashes="[3 3] 0", closePath=True)
    shape.commit()


def _draw_area_label(page, area: PrintArea, layout: Layout, fonts: Fonts) -> None:
    top_left = layout.to_pt((area.bbox.x0, area.bbox.y0))
    _text(page, (top_left.x, top_left.y - 3), area.label(), fonts, bold=False, size=AREA_LABEL_SIZE, color=AREA_CMYK)


def _draw_swatches(page, footer_label: pymupdf.Rect, swatches: list[Swatch], fonts: Fonts) -> None:
    shape = page.new_shape()
    boxes = []
    for i, swatch in enumerate(swatches):
        x0 = footer_label.x0 + i * SWATCH_STEP_X
        y0 = footer_label.y1 + SWATCH_TOP_GAP
        rect = pymupdf.Rect(x0, y0, x0 + SWATCH_SIZE, y0 + SWATCH_SIZE)
        shape.draw_rect(rect, radius=SWATCH_RADIUS)
        is_white = not any(swatch.cmyk)
        shape.finish(fill=swatch.pdf(), color=WHITE_SWATCH_STROKE if is_white else None, width=0.5)
        boxes.append((rect, swatch))
    shape.commit()
    for rect, swatch in boxes:
        for line, dy in zip(swatch.label, SWATCH_TEXT_BASELINES):
            _text(page, (rect.x1 + SWATCH_TEXT_DX, rect.y0 + dy), line, fonts,
                  bold=False, size=SWATCH_FONT_SIZE, color=TEXT_CMYK)


def compose(
    t: TemplateInfo,
    scheme: Scheme,
    area: PrintArea,
    variant: Variant,
    shield_mm: tuple[float, float],
    fonts: Fonts,
) -> BuildResult:
    layout = compute_layout(t, scheme.size_mm)
    width, height = t.page_size
    work = prepare_page(t, layout.scale)

    out = pymupdf.open()
    page = out.new_page(width=width, height=height + layout.delta)
    split = t.zone.y1
    page.show_pdf_page(pymupdf.Rect(0, 0, width, split), work, 0, clip=pymupdf.Rect(0, 0, width, split))
    page.show_pdf_page(
        pymupdf.Rect(0, split + layout.delta, width, height + layout.delta),
        work, 0, clip=pymupdf.Rect(0, split, width, height),
    )

    _draw_scheme(page, scheme, area, layout, fonts)
    cx, cy = layout.to_pt(area.bbox.center)
    sw, sh = shield_mm[0] * layout.k, shield_mm[1] * layout.k
    draw_shield(page, t.shield, pymupdf.Rect(cx - sw / 2, cy - sh / 2, cx + sw / 2, cy + sh / 2), variant)
    _draw_area_label(page, area, layout, fonts)  # после щита: крупный щит не должен закрывать подпись
    if layout.scale > 1:
        _text(page, t.scale_origin, f"M1:{layout.scale}", fonts, bold=True, size=SCALE_FONT_SIZE, color=t.scale_color)
    _draw_swatches(page, t.footer_label + (0, layout.delta, 0, layout.delta), variant.swatches, fonts)

    warnings = []
    if layout.scale > 1:
        warnings.append(f"Макет не помещается по ширине и уменьшен: масштаб 1:{layout.scale}")
    if shield_mm[0] > area.bbox.width + 1e-6 or shield_mm[1] > area.bbox.height + 1e-6:
        warnings.append(
            f"Щит {fmt_mm(shield_mm[0])}×{fmt_mm(shield_mm[1])} мм больше области нанесения "
            f"{fmt_mm(area.bbox.width)}×{fmt_mm(area.bbox.height)} мм"
        )
    if fonts.fallback:
        warnings.append("Шрифты TSans не найдены в assets/fonts — подписи набраны Noto Sans")

    preview = page.get_pixmap(dpi=PREVIEW_DPI).tobytes("png")
    return BuildResult(out.tobytes(garbage=3, deflate=True), preview, tuple(warnings), layout.scale)
