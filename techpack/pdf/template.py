from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

PT_PER_MM = 72 / 25.4
ZONE_PAD = 10.0
MAKET_TEXT = "Макет"
FOOTER_TEXT = "Цвета для печати:"

# Геометрия плашек «Цвета для печати», снята с template.pdf (pt, от подписи «Цвета для печати:»).
SWATCH_SIZE = 38.51
SWATCH_RADIUS = 9.14 / 38.51  # доля стороны, как ожидает Shape.draw_rect(radius=...)
SWATCH_TOP_GAP = 14.78
SWATCH_STEP_X = 192.08
SWATCH_TEXT_DX = 13.28
SWATCH_TEXT_BASELINES = (15.7, 30.1)
SWATCH_FONT_SIZE = 12.0


class TemplateError(Exception):
    """Шаблон не соответствует контракту; текст объясняет, чего не хватает."""


@dataclass(frozen=True)
class TemplateInfo:
    path: Path
    page_size: tuple[float, float]
    zone: pymupdf.Rect  # зона макета: всё внутри стирается и рисуется заново
    footer_label: pymupdf.Rect
    header_band: pymupdf.Rect | None  # плашка шапки на всю ширину; дотягивается при росте листа


def load_template(path: Path) -> TemplateInfo:
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise TemplateError(f"не удалось открыть шаблон {path}: {e}") from e
    if doc.page_count < 1:
        raise TemplateError(f"в шаблоне {path} нет страниц")
    page = doc[0]

    maket = page.search_for(MAKET_TEXT)
    footer = page.search_for(FOOTER_TEXT)
    missing = [t for t, found in ((MAKET_TEXT, maket), (FOOTER_TEXT, footer)) if not found]
    if missing:
        raise TemplateError(f"в шаблоне {path} нет подписей: {', '.join(missing)}")

    width, height = page.rect.width, page.rect.height
    m, f = maket[0], footer[0]
    zone = pymupdf.Rect(m.x0, m.y1 + ZONE_PAD, width - m.x0, f.y0 - ZONE_PAD)
    if zone.is_empty:
        raise TemplateError("подпись «Цвета для печати:» должна быть ниже подписи «Макет»")

    bands = [d["rect"] for d in page.get_drawings() if d["rect"].y0 <= 0.5 and d["rect"].width >= width - 1]
    header_band = max(bands, key=lambda r: r.height) if bands else None
    return TemplateInfo(Path(path), (width, height), zone, pymupdf.Rect(f), header_band)


def prepare_page(info: TemplateInfo) -> pymupdf.Document:
    doc = pymupdf.open(info.path)
    page = doc[0]
    width, height = info.page_size
    page.add_redact_annot(info.zone, fill=False)  # щит-заглушка и любые примеры макета
    page.add_redact_annot(pymupdf.Rect(0, info.footer_label.y1 + 1, width, height), fill=False)
    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
    )
    return doc
