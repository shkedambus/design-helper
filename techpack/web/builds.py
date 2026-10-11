"""Готовые PDF: лежат на диске между POST /build (превью) и GET /download/<token>."""

from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

TTL_S = 3600
_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")


class BuildStore:
    def __init__(self, directory: Path, ttl_s: float = TTL_S):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.ttl_s = ttl_s

    def save(self, pdf: bytes, article: str) -> str:
        """Сохраняет PDF и возвращает токен для ссылки на скачивание."""
        self.remove_old()
        token = uuid.uuid4().hex
        safe_article = re.sub(r"[^\w.-]", "_", article)
        (self.directory / f"{token}__{safe_article}.pdf").write_bytes(pdf)
        return token

    def find(self, token: str) -> tuple[Path, str] | None:
        """Путь к PDF и имя файла для скачивания; None, если токен неизвестен или ссылка устарела."""
        if not _TOKEN_RE.match(token):
            return None
        files = sorted(self.directory.glob(f"{token}__*.pdf"))
        # очистка ленивая, поэтому файл старше TTL мог ещё не удалиться — срок проверяем сами
        if not files or time.time() - files[0].stat().st_mtime > self.ttl_s:
            return None
        article = files[0].stem.split("__", 1)[1]
        return files[0], f"Техпак_{article}.pdf"

    def remove_old(self) -> None:
        cutoff = time.time() - self.ttl_s
        for path in self.directory.glob("*.pdf"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except FileNotFoundError:  # параллельная сборка уже удалила
                pass
