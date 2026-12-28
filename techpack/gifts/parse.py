from __future__ import annotations

import re
from dataclasses import dataclass

import lxml.etree
import lxml.html


class ParseError(Exception):
    """Страница gifts.ru не похожа на карточку товара; текст показывается пользователю."""


_TITLE_RE = re.compile(r"^(?P<name>.*?)\s*\(артикул\s+(?P<article>[^)]+)\)", re.S)
_SVG_RE = re.compile(r"<svg\b.*?</svg>", re.S)
_MAIN_RE = re.compile(r'<g\s+id="main"')
_DIGITS_RE = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class PageData:
    product_id: str
    article: str
    name: str
    color_raw: str | None
    svgs: tuple[str, ...]
    layers: dict[str, tuple[str | None, tuple[str, ...]]]
    methods: dict[str, str]


def parse_page(product_id: str, html_text: str) -> PageData:
    try:
        doc = lxml.html.fromstring(html_text)
    except (lxml.etree.ParserError, ValueError) as e:
        raise ParseError("Страница gifts.ru пустая или повреждена") from e
    title = " ".join((doc.findtext(".//title") or "").split())
    match = _TITLE_RE.match(title)
    if not match:
        raise ParseError(f"На странице gifts.ru не найден артикул товара (заголовок: {title[:80]!r})")
    name = match["name"].strip()
    color_raw = name.rsplit(",", 1)[1].strip() if "," in name else None

    svgs = tuple(s for s in _SVG_RE.findall(html_text) if _MAIN_RE.search(s))

    layers: dict[str, tuple[str | None, tuple[str, ...]]] = {}
    for el in doc.xpath("//*[@data-svglayerid]"):
        # ожидаем "[136,4162]", но терпим "136" и прочие вариации разметки
        method_ids = tuple(_DIGITS_RE.findall(el.get("data-drawtypeids") or ""))
        layers[el.get("data-svglayerid")] = (el.get("data-name") or None, method_ids)

    methods = {
        opt.get("value"): opt.text_content().strip()
        for opt in doc.xpath('//select[contains(@class, "j_drawplaces_types_selector")]/option[@value != ""]')
    }
    return PageData(product_id, match["article"].strip(), name, color_raw, svgs, layers, methods)
