import httpx
import pytest
from aiolimiter import AsyncLimiter

from techpack.gifts.fetch import (
    FetchError, Fetcher, InvalidUrl, ProductNotFound, RateLimited, product_id_from_url,
)


def make_fetcher(tmp_path, responder):
    calls, sleeps = [], []

    def handler(request):
        calls.append(str(request.url))
        return responder(request, len(calls))

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    fetcher = Fetcher(
        tmp_path,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        limiter=AsyncLimiter(1000, 1),
        sleep=fake_sleep,
    )
    return fetcher, calls, sleeps


@pytest.mark.parametrize("url,pid", [
    ("https://gifts.ru/id/177480", "177480"),
    ("http://www.gifts.ru/id/177480/", "177480"),
    ("  https://gifts.ru/id/177480?utm=1 ", "177480"),
])
def test_product_id_from_valid_url(url, pid):
    assert product_id_from_url(url) == pid


@pytest.mark.parametrize("url", [
    "https://evil.example/gifts.ru/id/1",
    "https://gifts.ru.evil.example/id/1",
    "https://gifts.ru/catalog/1",
    "gifts.ru/id/abc",
])
def test_product_id_rejects_other_urls(url):
    with pytest.raises(InvalidUrl):
        product_id_from_url(url)


async def test_ok_page_is_cached(tmp_path):
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(200, text="<html>ok</html>"))
    assert await fetcher.get_page("177480") == "<html>ok</html>"
    assert await fetcher.get_page("177480") == "<html>ok</html>"
    assert calls == ["https://gifts.ru/id/177480"]
    assert (tmp_path / "pages" / "177480.html").exists()


async def test_404_is_not_found(tmp_path):
    fetcher, _, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(404))
    with pytest.raises(ProductNotFound):
        await fetcher.get_page("1")


async def test_429_retries_with_backoff_then_gives_up(tmp_path):
    fetcher, calls, sleeps = make_fetcher(tmp_path, lambda r, n: httpx.Response(429))
    with pytest.raises(RateLimited, match="попробуйте через минуту"):
        await fetcher.get_page("1")
    assert len(calls) == 4
    assert sleeps == [2.0, 4.0, 8.0]


async def test_429_then_ok(tmp_path):
    fetcher, calls, _ = make_fetcher(
        tmp_path, lambda r, n: httpx.Response(429) if n == 1 else httpx.Response(200, text="ok")
    )
    assert await fetcher.get_page("1") == "ok"
    assert len(calls) == 2


async def test_timeout_is_retried(tmp_path):
    def responder(request, n):
        if n < 3:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, text="ok")

    fetcher, calls, _ = make_fetcher(tmp_path, responder)
    assert await fetcher.get_page("1") == "ok"
    assert len(calls) == 3


async def test_other_client_error_is_not_retried(tmp_path):
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(403))
    with pytest.raises(FetchError, match="403"):
        await fetcher.get_page("1")
    assert len(calls) == 1


async def test_non_digit_id_is_rejected(tmp_path):
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(200, text="ok"))
    with pytest.raises(InvalidUrl):
        await fetcher.get_page("../etc")
    assert calls == []
