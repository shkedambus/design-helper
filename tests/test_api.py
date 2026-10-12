import pytest

from techpack.config import Config
from techpack.api import BuildError, NoScheme, analyze, build
from techpack.gifts.fetch import InvalidUrl
from techpack.gifts.parse import ParseError
from techpack.models import Choices
from tests.helpers import StubFetcher

ZIPPA = "https://gifts.ru/id/177480"


async def test_analyze_zippa(config):
    product = await analyze(ZIPPA, StubFetcher(), config)
    assert product.id == "177480" and product.article == "13996.00"
    assert len(product.schemes) == 1 and product.schemes[0].usable
    assert product.color_hint is None  # «полупрозрачный матовый» нет в стартовых правилах


async def test_color_hint_matches_normalized_rule(config):
    data = config.model_dump()
    data["rules"]["Полупрозрачный  матовый"] = ["yellow"]
    product = await analyze(ZIPPA, StubFetcher(), Config.model_validate(data))
    assert product.color_hint == "полупрозрачный матовый"


async def test_analyze_rejects_foreign_url_without_fetching(config):
    stub = StubFetcher()
    with pytest.raises(InvalidUrl):
        await analyze("https://evil.example/id/1", stub, config)
    assert stub.calls == []


async def test_product_without_scheme(config):
    with pytest.raises(NoScheme, match="нет схемы"):
        await analyze("https://gifts.ru/id/140000", StubFetcher(), config)


async def test_set_keeps_unusable_scheme_with_reason(config):
    product = await analyze("https://gifts.ru/id/164402", StubFetcher(), config)
    assert [s.usable for s in product.schemes] == [True, True, False]
    assert "px" in product.schemes[2].reason


async def test_all_schemes_unusable(config):
    html = (
        "<html><head><title>Кружка, белая (артикул 1.00) оптом</title></head><body>"
        '<svg width="100px" height="10px" viewBox="0 0 10 10"><g id="main"></g></svg></body></html>'
    )
    with pytest.raises(NoScheme, match="не подходит"):
        await analyze("https://gifts.ru/id/5", StubFetcher({"5": html}), config)


async def test_generic_page_is_parse_error(config):
    stub = StubFetcher({"9": "<html><head><title>Проект 111</title></head></html>"})
    with pytest.raises(ParseError, match="артикул"):
        await analyze("https://gifts.ru/id/9", stub, config)


async def _zippa(config):
    return await analyze(ZIPPA, StubFetcher(), config)


def _choices(**kw):
    base = dict(scheme_index=0, place_id="place1", area_index=0, product_color=None, variant_id="yellow")
    base.update(kw)
    return Choices(**base)


async def test_build_zippa(assets):
    result = build(await _zippa(assets.config), _choices(height_mm=15), assets)
    assert result.pdf.startswith(b"%PDF")


async def test_build_without_size_fits_shield_into_small_area(assets):
    import pymupdf

    flash = await analyze("https://gifts.ru/id/172889", StubFetcher(), assets.config)
    result = build(flash, _choices(place_id="place1"), assets)  # область 10×15 мм
    assert not any("больше области" in w for w in result.warnings)
    assert pymupdf.open("pdf", result.pdf)[0].get_text().count("10 мм") == 2


async def test_explicit_size_may_exceed_area_with_warning(assets):
    flash = await analyze("https://gifts.ru/id/172889", StubFetcher(), assets.config)
    result = build(flash, _choices(place_id="place1", height_mm=20), assets)
    assert result.pdf.startswith(b"%PDF")
    assert any("больше области" in w for w in result.warnings)


async def test_build_uses_real_article_and_user_title(assets):
    import pymupdf

    result = build(await _zippa(assets.config), _choices(title_task="Новый год", title_merch="Пакет"), assets)
    text = pymupdf.open("pdf", result.pdf)[0].get_text()
    assert "Арт. 13996.00" in text and "Техпак: Новый год — Пакет" in text


async def test_broken_visual_is_build_error(assets):
    from techpack.models import Visual

    with pytest.raises(BuildError, match="визуализац"):
        build(await _zippa(assets.config), _choices(visual=Visual(b"nope", "v.png")), assets)


@pytest.mark.parametrize("kw,message", [
    (dict(product_color="черный", variant_id="black"), "недоступен"),
    (dict(place_id="place9"), "место"),
    (dict(area_index=5), "области"),
    (dict(scheme_index=3), "схем"),
    (dict(height_mm=0), "больше 0"),
])
async def test_build_rejects_bad_choices(assets, kw, message):
    with pytest.raises(BuildError, match=message):
        build(await _zippa(assets.config), _choices(**kw), assets)


async def test_unparsed_page_is_dropped_from_cache(config, tmp_path):
    import httpx
    from aiolimiter import AsyncLimiter

    from techpack.gifts.fetch import Fetcher

    page = "<html><head><title>Товар снят с продажи</title></head></html>"
    fetcher = Fetcher(
        tmp_path,
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=page))),
        limiter=AsyncLimiter(1000, 1),
    )
    with pytest.raises(ParseError):
        await analyze("https://gifts.ru/id/9", fetcher, config)
    assert not (tmp_path / "pages" / "9.html").exists()
