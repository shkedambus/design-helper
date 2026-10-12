import re

import pytest
from fastapi.testclient import TestClient

from techpack.api import BuildError
from techpack.web.app import create_app
from techpack.web.routes import parse_mm
from tests.helpers import StubFetcher


@pytest.fixture
def stub():
    return StubFetcher()


@pytest.fixture
def client(assets, stub, tmp_path):
    return TestClient(create_app(assets, stub, tmp_path / "builds"))


def _build_form(**kw):
    data = {"pid": "177480", "scheme": "0", "area": "place1:0", "color": "default",
            "variant": "yellow", "width": "", "height": "20"}
    data.update(kw)
    return data


def test_parse_mm_accepts_comma():
    assert parse_mm("15,5") == 15.5
    assert parse_mm(" 20 ") == 20.0
    assert parse_mm("") is None and parse_mm(None) is None
    with pytest.raises(BuildError, match="числом"):
        parse_mm("abc")


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e999"])
def test_parse_mm_rejects_non_finite(value):
    with pytest.raises(BuildError, match="числом"):
        parse_mm(value)


def test_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "gifts.ru/id/177480" in r.text


def test_analyze_rejects_foreign_url(client, stub):
    r = client.post("/analyze", data={"url": "https://evil.example/id/1"})
    assert r.status_code == 400 and "Нужна ссылка" in r.text
    assert stub.calls == []


def test_analyze_redirects_to_product_page(client):
    r = client.post("/analyze", data={"url": "https://gifts.ru/id/177480"})
    assert r.status_code == 200 and r.url.path == "/product/177480"
    assert "сторона а" in r.text and "13996.00" in r.text
    assert 'data-value="place1:0"' in r.text and 'value="place1:0"' in r.text
    assert "n_177480_print1" not in r.text  # разметку gifts.ru не вставляем


def test_product_without_scheme(client):
    r = client.post("/analyze", data={"url": "https://gifts.ru/id/140000"})
    assert r.status_code == 400 and "нет схемы" in r.text


def test_generic_page_shows_message_not_500(client, stub):
    stub.pages["999"] = "<html><head><title>Проект 111</title></head></html>"
    r = client.post("/analyze", data={"url": "https://gifts.ru/id/999"})
    assert r.status_code == 400 and "артикул" in r.text


def test_set_lists_unusable_scheme(client):
    r = client.get("/product/164402")
    assert r.status_code == 200 and "не подходит" in r.text and "px" in r.text


def test_variants_partial(client):
    r = client.get("/variants", params={"color": "черный"})
    assert "Белый (монохром)" in r.text and "Гравировка" in r.text
    assert "Чёрный (монохром)" not in r.text


def test_build_and_download(client):
    r = client.post("/build", data=_build_form(height="15,5"))
    assert r.status_code == 200 and "data:image/png;base64," in r.text
    token = re.search(r"/download/([0-9a-f]{32})", r.text).group(1)
    d = client.get(f"/download/{token}")
    assert d.status_code == 200
    assert d.headers["content-type"] == "application/pdf"
    assert d.content.startswith(b"%PDF")
    assert "filename*=utf-8''" in d.headers["content-disposition"]


def test_build_rejects_disallowed_variant(client):
    r = client.post("/build", data=_build_form(color="черный", variant="black"))
    assert "недоступен" in r.text and "/download/" not in r.text


def test_build_rejects_bad_size(client):
    r = client.post("/build", data=_build_form(height="abc"))
    assert "числом" in r.text


@pytest.mark.parametrize("field,value", [("scheme", "abc"), ("scheme", ""), ("variant", None), ("pid", None)])
def test_broken_build_form_shows_error(client, field, value):
    form = _build_form()
    if value is None:
        del form[field]
    else:
        form[field] = value
    r = client.post("/build", data=form)
    assert r.status_code == 200 and 'class="error"' in r.text


def test_old_builds_are_removed(client, tmp_path):
    import os
    import time

    builds = tmp_path / "builds"
    old, fresh = builds / f"{'a' * 32}__old.pdf", builds / f"{'b' * 32}__fresh.pdf"
    old.write_bytes(b"%PDF")
    fresh.write_bytes(b"%PDF")
    two_hours_ago = time.time() - 2 * 3600
    os.utime(old, (two_hours_ago, two_hours_ago))
    r = client.post("/build", data=_build_form())
    assert "/download/" in r.text
    assert not old.exists() and fresh.exists()


@pytest.mark.parametrize("token", ["..%2F..%2Fetc%2Fpasswd", "0" * 32, "xyz"])
def test_download_rejects_unknown_tokens(client, token):
    assert client.get(f"/download/{token}").status_code == 404


@pytest.mark.parametrize("token", ["0" * 32, "xyz"])
def test_unknown_download_explains_what_to_do(client, token):
    assert "Соберите техпак заново" in client.get(f"/download/{token}").text


def test_download_older_than_hour_is_expired(client, tmp_path):
    import os
    import time

    r = client.post("/build", data=_build_form())
    token = re.search(r"/download/([0-9a-f]{32})", r.text).group(1)
    (pdf,) = (tmp_path / "builds").glob(f"{token}__*.pdf")
    two_hours_ago = time.time() - 2 * 3600
    os.utime(pdf, (two_hours_ago, two_hours_ago))
    d = client.get(f"/download/{token}")
    assert d.status_code == 404 and "устарела" in d.text and "text/html" in d.headers["content-type"]


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_size_inputs_are_prefilled_with_size_fitted_to_first_area(client):
    r = client.get("/product/172889")  # первое место 10×15 мм
    assert 'value="10"' in re.search(r'<input name="width"[^>]*>', r.text).group(0)
    assert 'value="10"' in re.search(r'<input name="height"[^>]*>', r.text).group(0)
    assert 'data-aspect="1"' in r.text


def test_each_area_carries_its_fitted_shield_size(client):
    r = client.get("/product/165000")
    ribbon = re.search(r'<input type="radio" name="area" value="place3:0"[^>]*>', r.text).group(0)
    assert 'data-width="15"' in ribbon and 'data-height="15"' in ribbon
    lid = re.search(r'<input type="radio" name="area" value="place1:0"[^>]*>', r.text).group(0)
    assert 'data-width="20"' in lid and 'data-height="20"' in lid


async def test_builds_are_serialized(assets, tmp_path, monkeypatch):
    import asyncio
    import time

    import httpx

    import techpack.web.routes as web

    active = {"now": 0, "max": 0}
    real_build = web.build

    def slow_build(*args, **kwargs):
        active["now"] += 1
        active["max"] = max(active["max"], active["now"])
        time.sleep(0.05)
        try:
            return real_build(*args, **kwargs)
        finally:
            active["now"] -= 1

    monkeypatch.setattr(web, "build", slow_build)
    app = create_app(assets, StubFetcher(), tmp_path / "builds")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        responses = await asyncio.gather(*(c.post("/build", data=_build_form()) for _ in range(3)))
    assert all("/download/" in r.text for r in responses)
    assert active["max"] == 1  # PyMuPDF не потокобезопасен


def _png_bytes():
    import pymupdf

    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 20), False)
    pix.clear_with(90)
    return pix.tobytes("png")


def _downloaded_page(client, html):
    import pymupdf

    token = re.search(r"/download/([0-9a-f]{32})", html).group(1)
    return pymupdf.open("pdf", client.get(f"/download/{token}").content)[0]


def test_build_with_title_and_visual(client):
    form = _build_form(title_task="Новый год", title_merch="Пакет")
    r = client.post("/build", data=form, files={"visual": ("v.png", _png_bytes(), "image/png")})
    assert "/download/" in r.text
    page = _downloaded_page(client, r.text)
    assert "Техпак: Новый год — Пакет" in page.get_text() and len(page.get_image_info()) == 1


def test_empty_file_field_means_no_visual(client):
    r = client.post("/build", data=_build_form(), files={"visual": ("", b"", "application/octet-stream")})
    assert "/download/" in r.text
    assert _downloaded_page(client, r.text).get_image_info() == []


def test_too_big_visual_is_rejected(client, monkeypatch):
    import techpack.web.routes as routes

    monkeypatch.setattr(routes, "MAX_VISUAL_BYTES", 10)
    r = client.post("/build", data=_build_form(), files={"visual": ("v.png", _png_bytes(), "image/png")})
    assert "/download/" not in r.text and "МБ" in r.text


def test_product_page_has_title_fields_and_file_input(client):
    r = client.get("/product/177480")
    assert 'name="title_task"' in r.text and 'name="title_merch"' in r.text
    assert 'type="file" name="visual"' in r.text and 'hx-encoding="multipart/form-data"' in r.text


def _disposition_name(response):
    from urllib.parse import unquote

    return unquote(response.headers["content-disposition"])


def test_layers_pdf_download(client):
    import pymupdf

    r = client.post("/build", data=_build_form())
    token = re.search(r"/download/([0-9a-f]{32})", r.text).group(1)
    assert f"/download/{token}/layers" in r.text and "/illustrator-script" in r.text
    d = client.get(f"/download/{token}/layers")
    assert d.status_code == 200 and d.headers["content-type"] == "application/pdf"
    assert "Техпак_13996.00_слои.pdf" in _disposition_name(d)
    assert pymupdf.open("pdf", d.content).page_count == 3


def test_unknown_layers_download_explains_what_to_do(client):
    r = client.get(f"/download/{'0' * 32}/layers")
    assert r.status_code == 404 and "Соберите техпак заново" in r.text


def test_illustrator_script_download(client):
    r = client.get("/illustrator-script")
    assert r.status_code == 200 and "@target illustrator" in r.text
    assert "Техпак — слои.jsx" in _disposition_name(r)
