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


def test_product_id_rejects_non_ascii_digits():
    with pytest.raises(InvalidUrl):
        product_id_from_url("https://gifts.ru/id/١٢٣")


async def test_non_ascii_digit_id_is_rejected(tmp_path):
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(200, text="ok"))
    with pytest.raises(InvalidUrl):
        await fetcher.get_page("١٢٣")
    assert calls == []


async def test_5xx_after_retries_is_unavailable_not_rate_limited(tmp_path):
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(503))
    with pytest.raises(FetchError, match="недоступен") as info:
        await fetcher.get_page("1")
    assert not isinstance(info.value, RateLimited)
    assert len(calls) == 4


async def test_forget_drops_cached_page(tmp_path):
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(200, text="ok"))
    await fetcher.get_page("1")
    fetcher.forget("1")
    await fetcher.get_page("1")
    assert len(calls) == 2


HOUR = 3600


def _age(path, seconds):
    import os
    import time

    t = time.time() - seconds
    os.utime(path, (t, t))


def _cache_page(tmp_path, pid, text, age_s):
    path = tmp_path / "pages" / f"{pid}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _age(path, age_s)
    return path


async def test_page_older_than_hour_is_refetched(tmp_path):
    _cache_page(tmp_path, "1", "old", 2 * HOUR)
    fetcher, calls, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(200, text="new"))
    assert await fetcher.get_page("1") == "new"
    assert len(calls) == 1


@pytest.mark.parametrize("fail", [
    lambda r: httpx.Response(429),
    lambda r: httpx.Response(503),
    lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("timeout", request=r)),
])
async def test_stale_page_is_served_at_once_when_gifts_fails(tmp_path, fail):
    _cache_page(tmp_path, "1", "old", 2 * HOUR)
    fetcher, calls, sleeps = make_fetcher(tmp_path, lambda r, n: fail(r))
    assert await fetcher.get_page("1") == "old"
    assert len(calls) == 1 and sleeps == []  # копия есть — не ждём ретраев


async def test_page_older_than_day_is_not_served(tmp_path):
    _cache_page(tmp_path, "1", "old", 25 * HOUR)
    fetcher, _, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(429))
    with pytest.raises(RateLimited):
        await fetcher.get_page("1")


async def test_404_drops_stale_page(tmp_path):
    path = _cache_page(tmp_path, "1", "old", 2 * HOUR)
    fetcher, _, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(404))
    with pytest.raises(ProductNotFound):
        await fetcher.get_page("1")
    assert not path.exists()


async def test_pages_older_than_day_are_swept_on_write(tmp_path):
    dead = _cache_page(tmp_path, "2", "dead", 25 * HOUR)
    stale = _cache_page(tmp_path, "3", "stale", 2 * HOUR)
    fetcher, _, _ = make_fetcher(tmp_path, lambda r, n: httpx.Response(200, text="ok"))
    await fetcher.get_page("1")
    assert not dead.exists() and stale.exists()
