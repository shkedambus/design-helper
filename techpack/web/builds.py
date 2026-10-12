"""Готовые PDF: лежат на диске между POST /build (превью) и GET /download/<token>."""

from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

TTL_S = 3600
# Имена: <token>__<артикул>.pdf и <token>-layers__<артикул>.pdf (PDF для скрипта Illustrator).
# Вид файла стоит сразу за токеном фиксированной длины, поэтому артикул его не подделает.
_KINDS = {False: "__", True: "-layers__"}
_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")


class BuildStore:
    def __init__(self, directory: Path, ttl_s: float = TTL_S):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.ttl_s = ttl_s

    def save(self, pdf: bytes, layers_pdf: bytes, article: str) -> str:
        """Сохраняет обычный PDF и PDF для слоёв; возвращает токен для ссылок на скачивание."""
        self.remove_old()
        token = uuid.uuid4().hex
        safe_article = re.sub(r"[^\w.-]", "_", article)
        for layers, data in ((True, layers_pdf), (False, pdf)):
            (self.directory / f"{token}{_KINDS[layers]}{safe_article}.pdf").write_bytes(data)
        return token

    def find(self, token: str, layers: bool = False) -> tuple[Path, str] | None:
        """Путь к PDF и имя файла для скачивания; None, если токен неизвестен или ссылка устарела."""
        if not _TOKEN_RE.match(token):
            return None
        files = sorted(self.directory.glob(f"{token}{_KINDS[layers]}*.pdf"))
        # очистка ленивая, поэтому файл старше TTL мог ещё не удалиться — срок проверяем сами
        if not files or time.time() - files[0].stat().st_mtime > self.ttl_s:
            return None
        article = files[0].stem.split("__", 1)[1]
        return files[0], f"Техпак_{article}_слои.pdf" if layers else f"Техпак_{article}.pdf"

    def remove_old(self) -> None:
        cutoff = time.time() - self.ttl_s
        for path in self.directory.glob("*.pdf"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except FileNotFoundError:  # параллельная сборка уже удалила
                pass
