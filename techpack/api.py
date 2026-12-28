from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from techpack.pdf.sheet import Fonts, compose, resolve_fonts
from techpack.config import Config, load_config, normalize_color
from techpack.scheme.parts import build_scheme
from techpack.gifts.fetch import PageSource, product_id_from_url
from techpack.gifts.parse import PageData, ParseError, parse_page
from techpack.models import BuildResult, Choices, Header, Product, Scheme
from techpack.pdf.shield import ShieldGeometry, default_shield_size_mm, load_shield, shield_size_mm
from techpack.scheme.svg import parse_scheme
from techpack.pdf.template import TemplateInfo, load_template
from techpack.pdf.visual import VisualError


class NoScheme(Exception):
    """У товара нет пригодной схемы нанесения; текст показывается пользователю."""


class BuildError(ValueError):
    """Выбор пользователя не подходит для сборки; текст показывается пользователю."""


@dataclass(frozen=True)
class Assets:
    config: Config
    template: TemplateInfo
    fonts: Fonts
    shield: ShieldGeometry


def load_assets(config_path: Path, template_path: Path, fonts_dir: Path, shield_path: Path) -> Assets:
    return Assets(
        load_config(config_path), load_template(template_path), resolve_fonts(fonts_dir), load_shield(shield_path)
    )


def color_hint(color_raw: str | None, config: Config) -> str | None:
    if not color_raw:
        return None
    key = normalize_color(color_raw)
    return key if key in config.colors() else None


def product_from_page(page: PageData, config: Config) -> Product:
    schemes = []
    for i, svg in enumerate(page.svgs):
        try:
            schemes.append(build_scheme(i, parse_scheme(svg), page.layers, page.methods))
        except Exception as e:  # чужая разметка: одна битая схема не должна ронять весь товар
            schemes.append(Scheme(i, False, f"не удалось разобрать схему: {e}", (0.0, 0.0), (), ()))
    return Product(page.product_id, page.article, page.name, color_hint(page.color_raw, config), tuple(schemes))


async def analyze(url: str, fetcher: PageSource, config: Config) -> Product:
    product_id = product_id_from_url(url)
    html_text = await fetcher.get_page(product_id)
    try:
        page = parse_page(product_id, html_text)
    except ParseError:
        fetcher.forget(product_id)  # заглушку снятого товара не держим в кэше сутки
        raise
    product = product_from_page(page, config)
    if not product.schemes:
        raise NoScheme("У товара нет схемы нанесения")
    if not any(s.usable for s in product.schemes):
        reasons = "; ".join(s.reason or "" for s in product.schemes)
        raise NoScheme(f"Ни одна схема товара не подходит: {reasons}")
    return product


def build(product: Product, choices: Choices, assets: Assets) -> BuildResult:
    if not 0 <= choices.scheme_index < len(product.schemes):
        raise BuildError("Нет такой схемы у товара")
    scheme = product.schemes[choices.scheme_index]
    if not scheme.usable:
        raise BuildError(f"Схема не подходит: {scheme.reason}")
    place = next((p for p in scheme.places if p.id == choices.place_id), None)
    if place is None:
        raise BuildError("Выберите место нанесения на схеме")
    if not 0 <= choices.area_index < len(place.areas):
        raise BuildError("Нет такой области в выбранном месте нанесения")
    area = place.areas[choices.area_index]

    config = assets.config
    if choices.variant_id not in config.variants_for(choices.product_color):
        raise BuildError(
            f"Вариант {choices.variant_id!r} недоступен для цвета изделия {choices.product_color or 'default'!r}"
        )
    variant = config.variants[choices.variant_id]
    aspect = assets.shield.aspect
    try:
        if choices.width_mm is None and choices.height_mm is None:
            size = default_shield_size_mm(aspect, area.bbox.width, area.bbox.height)
        else:
            size = shield_size_mm(aspect, choices.width_mm, choices.height_mm)
    except ValueError as e:
        raise BuildError(str(e)) from e
    header = Header(product.article, choices.title_task, choices.title_merch)
    try:
        return compose(assets.template, assets.shield, scheme, place, area, variant, size, assets.fonts,
                       header=header, visual=choices.visual)
    except VisualError as e:
        raise BuildError(str(e)) from e
