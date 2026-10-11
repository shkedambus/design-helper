from __future__ import annotations

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Protocol

import httpx
from aiolimiter import AsyncLimiter

_URL_RE = re.compile(r"^https?://(?:www\.)?gifts\.ru/id/([0-9]+)/?(?:[?#].*)?$")
_ID_RE = re.compile(r"^[0-9]+$")
USER_AGENT = "Mozilla/5.0 (compatible; techpack-helper/0.1)"


class FetchError(Exception):
    """Не удалось получить страницу товара; текст показывается пользователю."""


class InvalidUrl(FetchError):
    pass


class ProductNotFound(FetchError):
    pass


class RateLimited(FetchError):
    pass


class Unavailable(FetchError):
    pass


def product_id_from_url(url: str) -> str:
    match = _URL_RE.match(url.strip())
    if not match:
        raise InvalidUrl("Нужна ссылка вида https://gifts.ru/id/177480")
    return match.group(1)


class PageSource(Protocol):
    async def get_page(self, product_id: str) -> str: ...

    def forget(self, product_id: str) -> None: ...


class Fetcher:
    def __init__(
        self,
        cache_dir: Path,
        *,
        client: httpx.AsyncClient | None = None,
        limiter: AsyncLimiter | None = None,
        ttl_s: float = 3600,
        max_stale_s: float = 24 * 3600,
        retries: int = 3,
        backoff_s: float = 2.0,
        sleep=asyncio.sleep,
    ):
        self.pages_dir = Path(cache_dir) / "pages"
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        self.client = client or httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
        self.limiter = limiter or AsyncLimiter(1, 2)
        self.ttl_s = ttl_s
        self.max_stale_s = max_stale_s
        self.retries = retries
        self.backoff_s = backoff_s
        self.sleep = sleep

    async def get_page(self, product_id: str) -> str:
        if not _ID_RE.match(product_id):
            raise InvalidUrl("Нужна ссылка вида https://gifts.ru/id/177480")
        cached = self.pages_dir / f"{product_id}.html"
        age = time.time() - cached.stat().st_mtime if cached.exists() else None
        if age is not None and age < self.ttl_s:
            return cached.read_text(encoding="utf-8")
        has_stale = age is not None and age < self.max_stale_s

        url = f"https://gifts.ru/id/{product_id}"
        server_error = False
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
                    self._sweep()
                    return response.text
                if response.status_code == 404:
                    self.forget(product_id)
                    raise ProductNotFound("Товар не найден на gifts.ru")
                if response.status_code != 429 and response.status_code < 500:
                    raise FetchError(f"gifts.ru ответил кодом {response.status_code}")
            # схемы меняются редко: вчерашняя копия лучше, чем ждать ретраев и злить gifts.ru
            if has_stale:
                return cached.read_text(encoding="utf-8")
            # таймауты после 429 — тоже признак ограничения, поэтому смотрим только на последний ответ
            server_error = response is not None and response.status_code >= 500
            if attempt < self.retries:
                await self.sleep(self.backoff_s * 2**attempt)
        if server_error:
            raise Unavailable("gifts.ru сейчас недоступен, попробуйте позже")
        raise RateLimited("gifts.ru ограничил запросы, попробуйте через минуту")

    def _sweep(self) -> None:
        cutoff = time.time() - self.max_stale_s
        for path in self.pages_dir.glob("*.html"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except FileNotFoundError:
                pass

    def forget(self, product_id: str) -> None:
        if _ID_RE.match(product_id):
            (self.pages_dir / f"{product_id}.html").unlink(missing_ok=True)

    async def aclose(self) -> None:
        await self.client.aclose()
