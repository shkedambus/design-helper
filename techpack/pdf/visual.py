"""Картинка пользователя в разделе «Визуализация»: PNG/JPG — как изображение, PDF/SVG — вектором."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from techpack.models import Visual

RASTER = {".png", ".jpg", ".jpeg"}
VECTOR = {".pdf": "pdf", ".svg": "svg"}


class VisualError(Exception):
    """Файл визуализации не подходит; текст показывается пользователю."""


def _fit(box: pymupdf.Rect, width: float, height: float) -> pymupdf.Rect:
    """Вписывает width×height в box с сохранением пропорций, по центру."""
    k = min(box.width / width, box.height / height)
    w, h = width * k, height * k
    x0, y0 = box.x0 + (box.width - w) / 2, box.y0 + (box.height - h) / 2
    return pymupdf.Rect(x0, y0, x0 + w, y0 + h)


def place_visual(page: pymupdf.Page, box: pymupdf.Rect, visual: Visual) -> list[str]:
    """Вставляет визуализацию в box; возвращает предупреждения."""
    ext = Path(visual.filename).suffix.lower()
    if ext not in RASTER and ext not in VECTOR:
        raise VisualError("Для визуализации подходят файлы PNG, JPG, PDF и SVG")
    cant_open = f"Не удалось открыть файл визуализации {visual.filename}"
    try:
        if ext in RASTER:
            pix = pymupdf.Pixmap(visual.data)
            # исходный поток (в т.ч. JPEG) встраивается без перекодирования
            page.insert_image(_fit(box, pix.width, pix.height), stream=visual.data)
            return []
        src = pymupdf.open(stream=visual.data, filetype=VECTOR[ext])
        if not src.is_pdf:
            src = pymupdf.open("pdf", src.convert_to_pdf())  # SVG → PDF, контуры остаются векторами
        source = src[0].rect
        page.show_pdf_page(_fit(box, source.width, source.height), src, 0)
    except VisualError:
        raise
    except Exception as e:
        raise VisualError(cant_open) from e
    if src.page_count > 1:
        return [f"В PDF визуализации {src.page_count} стр. — взята первая"]
    return []
