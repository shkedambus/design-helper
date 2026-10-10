from __future__ import annotations

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Protocol

import httpx
from aiolimiter import AsyncLimiter

_URL_RE = re.compile(r"^https?://(?:www\.)?gifts\.ru/id/(\d+)/?(?:[?#].*)?$")
USER_AGENT = "Mozilla/5.0 (compatible; techpack-helper/0.1)"


class FetchError(Exception):
    """Не удалось получить страницу товара; текст показывается пользователю."""


class InvalidUrl(FetchError):
    pass


class ProductNotFound(FetchError):
    pass


class RateLimited(FetchError):
    pass


def product_id_from_url(url: str) -> str:
    match = _URL_RE.match(url.strip())
    if not match:
        raise InvalidUrl("Нужна ссылка вида https://gifts.ru/id/177480")
    return match.group(1)


class PageSource(Protocol):
    async def get_page(self, product_id: str) -> str: ...


class Fetcher:
    def __init__(
        self,
        cache_dir: Path,
        *,
        client: httpx.AsyncClient | None = None,
        limiter: AsyncLimiter | None = None,
        ttl_s: float = 24 * 3600,
        retries: int = 3,
        backoff_s: float = 2.0,
        sleep=asyncio.sleep,
    ):
        self.pages_dir = Path(cache_dir) / "pages"
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        self.client = client or httpx.AsyncClient(
            timeout=20.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        self.limiter = limiter or AsyncLimiter(1, 2)
        self.ttl_s = ttl_s
        self.retries = retries
        self.backoff_s = backoff_s
        self.sleep = sleep

    async def get_page(self, product_id: str) -> str:
        if not product_id.isdigit():
            raise InvalidUrl("Нужна ссылка вида https://gifts.ru/id/177480")
        cached = self.pages_dir / f"{product_id}.html"
        if cached.exists() and time.time() - cached.stat().st_mtime < self.ttl_s:
            return cached.read_text(encoding="utf-8")

        url = f"https://gifts.ru/id/{product_id}"
        for attempt in range(self.retries + 1):
            response = None
            try:
                async with self.limiter:
                    response = await self.client.get(url)
            except httpx.TransportError:
                pass
            if response is not None:
                if response.status_code == 200:
                    tmp = cached.with_suffix(".tmp")
                    tmp.write_text(response.text, encoding="utf-8")
                    os.replace(tmp, cached)
                    return response.text
                if response.status_code == 404:
                    raise ProductNotFound("Товар не найден на gifts.ru")
                if response.status_code != 429 and response.status_code < 500:
                    raise FetchError(f"gifts.ru ответил кодом {response.status_code}")
            if attempt < self.retries:
                await self.sleep(self.backoff_s * 2**attempt)
        raise RateLimited("gifts.ru ограничил запросы, попробуйте через минуту")

    async def aclose(self) -> None:
        await self.client.aclose()
