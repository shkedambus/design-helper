from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from techpack.config import Swatch, Variant
from techpack.models import BBox, BuildResult, Header, Part, Place, Point, PrintArea, Scheme, Visual, fmt_mm
from techpack.pdf.draw import trace
from techpack.pdf.shield import ShieldGeometry, draw_shield
from techpack.pdf.visual import place_visual
from techpack.pdf.template import (
    PT_PER_MM, SWATCH_FONT_SIZE, SWATCH_RADIUS, SWATCH_SIZE, SWATCH_STEP_X,
    SWATCH_TEXT_BASELINES, SWATCH_TEXT_DX, SWATCH_TOP_GAP, TemplateInfo, prepare_page,
)

OUTLINE_CMYK = (0, 0, 0, 1)
OUTLINE_WIDTH = 0.3
AREA_CMYK = (0, 1, 0, 0)
AREA_WIDTH = 0.5
AREA_LABEL_SIZE = 7.0
TEXT_CMYK = (0, 0, 0, 1)
WHITE_SWATCH_STROKE = (0, 0, 0, 0.3)
DIM_CMYK = (0, 0.95, 1, 0)
DIM_WIDTH = 0.5
DIM_GAP_MM = 4.0  # отступ размерной линии от щита
DIM_ARROW = 2.5  # pt
DIM_LABEL_SIZE = 7.0
DIM_MARGIN_MM = 9.0  # место под размерную линию и её подпись
AREA_LABEL_MARGIN_MM = 4.0  # место под подпись области над ней
CAPTION_GAP_MM = 6.0  # от низа содержимого до базовой линии подписи детали
CAPTION_MARGIN_MM = 9.0
CAPTION_SIZE = 10.0
PREVIEW_DPI = 50
TITLE_CMYK = (0, 0, 0, 0)  # белый текст на тёмной плашке шапки
TITLE_LOGO_GAP = 24.0  # pt между логотипом и заголовком: ближе длинный заголовок уменьшается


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
    dw: float  # на сколько pt лист вырос по ширине
    dh: float  # на сколько pt лист вырос по высоте
    origin: pymupdf.Point  # где на листе окажется точка (0, 0) схемы, мм → pt в масштабе 1:1
    content: BBox  # всё, что рисуем, в мм схемы: деталь, область, размеры, подписи

    def to_pt(self, p: Point) -> pymupdf.Point:
        return pymupdf.Point(self.origin.x + p[0] * PT_PER_MM, self.origin.y + p[1] * PT_PER_MM)


def _shield_box(area: PrintArea, shield_mm: tuple[float, float]) -> BBox:
    cx, cy = area.bbox.center
    w, h = shield_mm
    return BBox(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def plan_layout(t: TemplateInfo, part: Part, area: PrintArea, shield_mm: tuple[float, float]) -> Layout:
    shield = _shield_box(area, shield_mm)
    core = part.bbox.union(area.bbox).union(
        BBox(shield.x0 - DIM_MARGIN_MM, shield.y0, shield.x1, shield.y1 + DIM_MARGIN_MM)
    ).union(BBox(area.bbox.x0, area.bbox.y0 - AREA_LABEL_MARGIN_MM, area.bbox.x1, area.bbox.y0))
    content = BBox(core.x0, core.y0, core.x1, core.y1 + CAPTION_MARGIN_MM)
    w, h = content.width * PT_PER_MM, content.height * PT_PER_MM
    dw = max(0.0, w - t.zone.width)
    dh = max(0.0, h - t.zone.height)
    origin = pymupdf.Point(
        t.zone.x0 + (t.zone.width + dw - w) / 2 - content.x0 * PT_PER_MM,
        t.zone.y0 + (t.zone.height + dh - h) / 2 - content.y0 * PT_PER_MM,
    )
    return Layout(dw, dh, origin, content)


def _place_template(page: pymupdf.Page, t: TemplateInfo, work: pymupdf.Document, layout: Layout) -> None:
    """Раскладывает шаблон кусками: правая половина уезжает на dw, подвал — на dh.

    Без роста по ширине лист по вертикали не режется: стык кусков даёт шов на плашке шапки.
    """
    width, height = t.page_size
    xs, ys = width / 2, t.zone.y1
    columns = [(0, width, 0)] if not layout.dw else [(0, xs, 0), (xs, width, layout.dw)]
    for x0, x1, dx in columns:
        for y0, y1, dy in ((0, ys, 0), (ys, height, layout.dh)):
            clip = pymupdf.Rect(x0, y0, x1, y1)
            page.show_pdf_page(clip + (dx, dy, dx, dy), work, 0, clip=clip)
    if layout.dw and t.header_band is not None:
        band = t.header_band
        strip = pymupdf.Rect(xs - 2, band.y0, xs, band.y1)  # узкая полоска плашки, растягивается по ширине
        # заходит на полпункта на оба куска, чтобы закрыть стыки
        page.show_pdf_page(pymupdf.Rect(xs - 0.5, band.y0, xs + layout.dw + 0.5, band.y1), work, 0,
                           clip=strip, keep_proportion=False)


def _font(fonts: Fonts, bold: bool) -> pymupdf.Font:
    file = fonts.bold_file if bold else fonts.regular_file
    return pymupdf.Font(fontfile=str(file)) if file else pymupdf.Font(fonts.bold if bold else fonts.regular)


def _text(page, pos, text, fonts: Fonts, *, bold: bool = False, size: float, color, rotate: int = 0) -> None:
    name, file = (fonts.bold, fonts.bold_file) if bold else (fonts.regular, fonts.regular_file)
    page.insert_text(pos, text, fontsize=size, fontname=name, fontfile=str(file) if file else None,
                     color=color, rotate=rotate)


def _draw_part(page, part: Part, area: PrintArea, layout: Layout) -> None:
    shape = page.new_shape()
    for path in part.paths:
        trace(shape, path, layout.to_pt)
    shape.finish(color=OUTLINE_CMYK, fill=None, width=OUTLINE_WIDTH, closePath=False)
    shape.draw_polyline([layout.to_pt(p) for p in area.polygon])
    shape.finish(color=AREA_CMYK, fill=None, width=AREA_WIDTH, dashes="[3 3] 0", closePath=True)
    shape.commit()


def _arrow(shape, tip: pymupdf.Point, dx: float, dy: float) -> None:
    """Залитый наконечник стрелки с остриём в tip, направленный по (dx, dy)."""
    a, b = DIM_ARROW, DIM_ARROW / 2.5
    base = pymupdf.Point(tip.x - dx * a, tip.y - dy * a)
    shape.draw_polyline([tip, (base.x - dy * b, base.y + dx * b), (base.x + dy * b, base.y - dx * b)])
    shape.finish(fill=DIM_CMYK, color=None, closePath=True)


def _draw_dimensions(page, rect: pymupdf.Rect, shield_mm: tuple[float, float], fonts: Fonts) -> None:
    gap = DIM_GAP_MM * PT_PER_MM
    shape = page.new_shape()
    yd = rect.y1 + gap  # ширина — снизу
    shape.draw_line((rect.x0, rect.y1 + 1), (rect.x0, yd + 2))
    shape.draw_line((rect.x1, rect.y1 + 1), (rect.x1, yd + 2))
    shape.draw_line((rect.x0, yd), (rect.x1, yd))
    xd = rect.x0 - gap  # высота — слева
    shape.draw_line((rect.x0 - 1, rect.y0), (xd - 2, rect.y0))
    shape.draw_line((rect.x0 - 1, rect.y1), (xd - 2, rect.y1))
    shape.draw_line((xd, rect.y0), (xd, rect.y1))
    shape.finish(color=DIM_CMYK, fill=None, width=DIM_WIDTH)
    _arrow(shape, pymupdf.Point(rect.x0, yd), -1, 0)
    _arrow(shape, pymupdf.Point(rect.x1, yd), 1, 0)
    _arrow(shape, pymupdf.Point(xd, rect.y0), 0, -1)
    _arrow(shape, pymupdf.Point(xd, rect.y1), 0, 1)
    shape.commit()

    font = _font(fonts, False)
    w_label, h_label = f"{fmt_mm(shield_mm[0])} мм", f"{fmt_mm(shield_mm[1])} мм"
    w_len = font.text_length(w_label, DIM_LABEL_SIZE)
    _text(page, ((rect.x0 + rect.x1 - w_len) / 2, yd + DIM_LABEL_SIZE + 2), w_label, fonts,
          size=DIM_LABEL_SIZE, color=DIM_CMYK)
    h_len = font.text_length(h_label, DIM_LABEL_SIZE)
    _text(page, (xd - 3, (rect.y0 + rect.y1 + h_len) / 2), h_label, fonts,
          size=DIM_LABEL_SIZE, color=DIM_CMYK, rotate=90)


def _draw_area_label(page, area: PrintArea, layout: Layout, fonts: Fonts) -> None:
    top_left = layout.to_pt((area.bbox.x0, area.bbox.y0))
    _text(page, (top_left.x, top_left.y - 3), area.method_label(), fonts, size=AREA_LABEL_SIZE, color=AREA_CMYK)


def _draw_caption(page, part: Part, layout: Layout, fonts: Fonts) -> None:
    caption = part.name[:1].upper() + part.name[1:]
    width = _font(fonts, False).text_length(caption, CAPTION_SIZE)
    x = layout.to_pt(part.bbox.center).x - width / 2
    y = layout.to_pt((0, layout.content.y1 - CAPTION_MARGIN_MM + CAPTION_GAP_MM)).y
    _text(page, (x, y), caption, fonts, size=CAPTION_SIZE, color=TEXT_CMYK)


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
                  size=SWATCH_FONT_SIZE, color=TEXT_CMYK)


def _draw_header(page, t: TemplateInfo, header: Header, layout: Layout, fonts: Fonts) -> list[str]:
    warnings = []
    if t.article is not None and header.article:
        _text(page, t.article.origin, f"Арт. {header.article}", fonts, size=t.article.size, color=TEXT_CMYK)
    title = header.title()
    if title is None:
        return warnings
    if t.title is None:
        return ["В шаблоне нет заголовка «Техпак: …» — заголовок не изменён"]
    # правая половина шаблона при росте листа уезжает на dw, заголовок вместе с ней
    right = t.title.rect.x1 + (layout.dw if t.title.rect.x0 >= t.page_size[0] / 2 else 0)
    size = t.title.size
    width = _font(fonts, True).text_length(title, size)
    room = right - (t.logo_right + TITLE_LOGO_GAP)
    if width > room:
        size, width = size * room / width, room
    _text(page, (right - width, t.title.origin.y), title, fonts, bold=True, size=size, color=TITLE_CMYK)
    return warnings


LAYERS = ("Шаблон и макет", "Щит Т-Банка", "Размеры и подписи")  # снизу вверх, как в скрипте для Illustrator
LAYERS_MARKER = "techpack-layers-v1"  # в Keywords PDF для слоёв; по нему скрипт отличает наш файл


def compose(
    t: TemplateInfo,
    shield: ShieldGeometry,
    scheme: Scheme,
    place: Place,
    area: PrintArea,
    variant: Variant,
    shield_mm: tuple[float, float],
    fonts: Fonts,
    *,
    header: Header = Header(),
    visual: Visual | None = None,
) -> BuildResult:
    part = next(p for p in scheme.parts if p.id == place.part_id)
    layout = plan_layout(t, part, area, shield_mm)
    width, height = t.page_size
    work = prepare_page(t, erase_title=header.title() is not None)
    s = _shield_box(area, shield_mm)
    shield_rect = pymupdf.Rect(layout.to_pt((s.x0, s.y0)), layout.to_pt((s.x1, s.y1)))

    def draw_base(page) -> list[str]:
        _place_template(page, t, work, layout)
        warnings = _draw_header(page, t, header, layout, fonts)
        if visual is not None:
            if t.visual_zone is None:
                warnings.append("В шаблоне нет раздела «Визуализация» — картинка не вставлена")
            else:
                warnings += place_visual(page, t.visual_zone + (0, 0, layout.dw, 0), visual)
        _draw_part(page, part, area, layout)
        _draw_swatches(page, t.footer_label + (0, layout.dh, 0, layout.dh), variant.swatches, fonts)
        return warnings

    def draw_shield_layer(page) -> list[str]:
        draw_shield(page, shield, shield_rect, variant)
        return []

    def draw_labels(page) -> list[str]:
        _draw_dimensions(page, shield_rect, shield_mm, fonts)
        _draw_area_label(page, area, layout, fonts)  # над щитом: крупный щит не должен закрывать подпись
        _draw_caption(page, part, layout, fonts)
        return []

    layers = (draw_base, draw_shield_layer, draw_labels)

    out = pymupdf.open()
    page = out.new_page(width=width + layout.dw, height=height + layout.dh)
    warnings = [w for draw in layers for w in draw(page)]

    # Illustrator не превращает слои PDF в свои: каждый слой — отдельная страница, слои собирает скрипт
    layered = pymupdf.open()
    for draw in layers:
        draw(layered.new_page(width=page.rect.width, height=page.rect.height))
    layered.set_metadata({"keywords": LAYERS_MARKER, "title": " / ".join(LAYERS)})

    if layout.dw or layout.dh:
        warnings.append(
            f"Лист увеличен до {fmt_mm(page.rect.width / PT_PER_MM)}×{fmt_mm(page.rect.height / PT_PER_MM)} мм, "
            "чтобы макет поместился в масштабе 1:1"
        )
    if shield_mm[0] > area.bbox.width + 1e-6 or shield_mm[1] > area.bbox.height + 1e-6:
        warnings.append(
            f"Щит {fmt_mm(shield_mm[0])}×{fmt_mm(shield_mm[1])} мм больше области нанесения "
            f"{fmt_mm(area.bbox.width)}×{fmt_mm(area.bbox.height)} мм"
        )
    if fonts.fallback:
        warnings.append("Шрифты TSans не найдены в assets/fonts — подписи набраны Noto Sans")

    preview = page.get_pixmap(dpi=PREVIEW_DPI).tobytes("png")
    return BuildResult(
        out.tobytes(garbage=3, deflate=True), preview, tuple(warnings), layered.tobytes(garbage=3, deflate=True)
    )
