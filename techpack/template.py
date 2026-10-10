from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from techpack.models import PathMM, Point

PT_PER_MM = 72 / 25.4
ZONE_PAD = 10.0
MAKET_TEXT = "Макет"
SCALE_TEXT = "M1:1"  # латинская M
FOOTER_TEXT = "Цвета для печати:"

# Геометрия плашек «Цвета для печати», снята с template.pdf (pt, от подписи «Цвета для печати:»).
SWATCH_SIZE = 38.51
SWATCH_RADIUS = 9.14 / 38.51  # доля стороны, как ожидает Shape.draw_rect(radius=...)
SWATCH_TOP_GAP = 14.78
SWATCH_STEP_X = 192.08
SWATCH_TEXT_DX = 13.28
SWATCH_TEXT_BASELINES = (15.7, 30.1)
SWATCH_FONT_SIZE = 12.0
SCALE_FONT_SIZE = 16.0


class TemplateError(Exception):
    """Шаблон не соответствует контракту; текст объясняет, чего не хватает."""


@dataclass(frozen=True)
class ShieldGeometry:
    aspect: float  # ширина / высота
    shield: PathMM  # координаты 0..1 внутри bbox щита
    letter: PathMM


@dataclass(frozen=True)
class TemplateInfo:
    path: Path
    page_size: tuple[float, float]
    zone: pymupdf.Rect
    scale_label: pymupdf.Rect
    scale_origin: Point
    scale_color: tuple[float, float, float]
    footer_label: pymupdf.Rect
    placeholder: pymupdf.Rect
    shield: ShieldGeometry


def _span(page: pymupdf.Page, text: str) -> dict | None:
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["text"].strip() == text:
                    return span
    return None


def _items_to_path(items, rect: pymupdf.Rect) -> PathMM:
    def norm(p) -> Point:
        return ((p.x - rect.x0) / rect.width, (p.y - rect.y0) / rect.height)

    out: list[tuple] = []
    cur = None
    for item in items:
        kind = item[0]
        if kind == "l":
            p1, p2 = item[1], item[2]
            if cur is None or cur != p1:
                out.append(("M", norm(p1)))
            out.append(("L", norm(p2)))
            cur = p2
        elif kind == "c":
            p1, c1, c2, p2 = item[1], item[2], item[3], item[4]
            if cur is None or cur != p1:
                out.append(("M", norm(p1)))
            out.append(("C", norm(c1), norm(c2), norm(p2)))
            cur = p2
        elif kind == "re":
            r = item[1]
            out += [("M", norm(r.tl)), ("L", norm(r.tr)), ("L", norm(r.br)), ("L", norm(r.bl)), ("Z",)]
            cur = None
        elif kind == "qu":
            q = item[1]
            out += [("M", norm(q.ul)), ("L", norm(q.ur)), ("L", norm(q.lr)), ("L", norm(q.ll)), ("Z",)]
            cur = None
    out.append(("Z",))
    return tuple(out)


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
    scale = _span(page, SCALE_TEXT)
    missing = [t for t, found in ((MAKET_TEXT, maket), (SCALE_TEXT, scale), (FOOTER_TEXT, footer)) if not found]
    if missing:
        raise TemplateError(f"в шаблоне {path} нет подписей: {', '.join(missing)}")

    width, height = page.rect.width, page.rect.height
    m, f = maket[0], footer[0]
    zone = pymupdf.Rect(m.x0, m.y1 + ZONE_PAD, width - m.x0, f.y0 - ZONE_PAD)
    if zone.is_empty:
        raise TemplateError("подпись «Цвета для печати:» должна быть ниже подписи «Макет»")

    inside = sorted(
        (d for d in page.get_drawings() if d["rect"] in zone),
        key=lambda d: d["rect"].width * d["rect"].height,
        reverse=True,
    )
    if len(inside) < 2:
        raise TemplateError("в зоне макета не найден щит-заглушка (контур щита и буква)")
    shield_d = inside[0]
    rect = shield_d["rect"]
    letters = [d for d in inside[1:] if d["rect"] in rect]
    if not letters:
        raise TemplateError("в щите-заглушке не найдена буква")

    geometry = ShieldGeometry(
        rect.width / rect.height,
        _items_to_path(shield_d["items"], rect),
        _items_to_path(letters[0]["items"], rect),
    )
    placeholder = pymupdf.Rect(rect)
    for d in letters:
        placeholder |= d["rect"]
    c = scale["color"]
    color = ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255)
    return TemplateInfo(
        Path(path), (width, height), zone, pymupdf.Rect(scale["bbox"]), tuple(scale["origin"]),
        color, pymupdf.Rect(f), placeholder, geometry,
    )


def prepare_page(info: TemplateInfo, scale: int) -> pymupdf.Document:
    doc = pymupdf.open(info.path)
    page = doc[0]
    width, height = info.page_size
    page.add_redact_annot(info.placeholder + (-1, -1, 1, 1), fill=False)
    page.add_redact_annot(pymupdf.Rect(0, info.footer_label.y1 + 1, width, height), fill=False)
    if scale != 1:
        page.add_redact_annot(info.scale_label, fill=False)
    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
    )
    return doc
