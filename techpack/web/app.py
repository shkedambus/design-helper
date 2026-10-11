from __future__ import annotations

import base64
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from techpack.core import Assets, BuildError, NoScheme, analyze, build, load_assets
from techpack.gifts.fetch import Fetcher, FetchError, PageSource
from techpack.gifts.parse import ParseError
from techpack.models import Choices
from techpack.web.render import scheme_svg

HERE = Path(__file__).parent
_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
_USER_ERRORS = (FetchError, ParseError, NoScheme)
BUILDS_TTL_S = 3600
_DOWNLOAD_EXPIRED = "Ссылка на PDF устарела: готовые файлы хранятся 1 час. Соберите техпак заново."


_BUILD_LOCK = threading.Lock()


def _serialized_build(*args):
    # PyMuPDF не поддерживает работу из нескольких потоков одновременно
    with _BUILD_LOCK:
        return build(*args)


def parse_mm(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        number = float(value.strip().replace(",", "."))
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise BuildError(f"Размер щита должен быть числом в мм, получено {value!r}")
    return number


def remove_old_builds(builds_dir: Path, ttl_s: float = BUILDS_TTL_S) -> None:
    cutoff = time.time() - ttl_s
    for path in builds_dir.glob("*.pdf"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except FileNotFoundError:  # параллельная сборка уже удалила
            pass


def create_app(assets: Assets, fetcher: PageSource, builds_dir: Path) -> FastAPI:
    app = FastAPI(title="Техпак")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals["scheme_svg"] = scheme_svg
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    builds_dir = Path(builds_dir)
    builds_dir.mkdir(parents=True, exist_ok=True)
    config = assets.config

    def variants(color: str) -> list:
        return [(vid, config.variants[vid]) for vid in config.variants_for(None if color == "default" else color)]

    def error_page(request: Request, message: str, url: str = "", status_code: int = 400):
        return templates.TemplateResponse(
            request, "index.html", {"error": message, "url": url}, status_code=status_code
        )

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        return templates.TemplateResponse(request, "index.html", {"error": None, "url": ""})

    @app.post("/analyze")
    async def do_analyze(request: Request, url: str = Form(...)):
        try:
            product = await analyze(url, fetcher, config)
        except _USER_ERRORS as e:
            return error_page(request, str(e), url)
        return RedirectResponse(f"/product/{product.id}", status_code=303)

    @app.get("/product/{pid}", response_class=HTMLResponse)
    async def product_page(request: Request, pid: str, scheme: int | None = None):
        try:
            product = await analyze(f"https://gifts.ru/id/{pid}", fetcher, config)
        except _USER_ERRORS as e:
            return error_page(request, str(e))
        usable = [s.index for s in product.schemes if s.usable]
        index_ = scheme if scheme in usable else usable[0]
        color = product.color_hint or "default"
        return templates.TemplateResponse(request, "product.html", {
            "product": product,
            "scheme": product.schemes[index_],
            "colors": config.colors(),
            "color": color,
            "variants": variants(color),
        })

    @app.get("/variants", response_class=HTMLResponse)
    async def variants_partial(request: Request, color: str = "default"):
        return templates.TemplateResponse(request, "_variants.html", {"variants": variants(color)})

    @app.post("/build", response_class=HTMLResponse)
    async def do_build(
        request: Request,
        # поля необязательные: на ответ 422 htmx ничего не показывает, ошибку отдаём в блок результата
        pid: str = Form(""),
        scheme: str = Form(""),
        area: str = Form(""),
        color: str = Form("default"),
        variant: str = Form(""),
        width: str = Form(""),
        height: str = Form(""),
    ):
        try:
            if not pid or not scheme.isascii() or not scheme.isdigit() or not variant:
                raise BuildError("Форма сборки повреждена, обновите страницу")
            place_id, _, area_index = area.partition(":")
            if not area_index.isdigit():
                raise BuildError("Выберите место нанесения на схеме")
            choices = Choices(
                scheme_index=int(scheme),
                place_id=place_id,
                area_index=int(area_index),
                product_color=None if color == "default" else color,
                variant_id=variant,
                width_mm=parse_mm(width),
                height_mm=parse_mm(height),
            )
            product = await analyze(f"https://gifts.ru/id/{pid}", fetcher, config)
            result = await run_in_threadpool(_serialized_build, product, choices, assets)
        except (BuildError, *_USER_ERRORS) as e:
            return templates.TemplateResponse(request, "_result.html", {"error": str(e)})
        remove_old_builds(builds_dir)
        token = uuid.uuid4().hex
        article = re.sub(r"[^\w.-]", "_", product.article)
        (builds_dir / f"{token}__{article}.pdf").write_bytes(result.pdf)
        return templates.TemplateResponse(request, "_result.html", {
            "error": None,
            "token": token,
            "warnings": result.warnings,
            "preview": base64.b64encode(result.preview_png).decode(),
        })

    @app.get("/download/{token}")
    async def download(request: Request, token: str):
        files = sorted(builds_dir.glob(f"{token}__*.pdf")) if _TOKEN_RE.match(token) else []
        # очистка ленивая, поэтому файл старше часа мог ещё не удалиться — срок проверяем сами
        if not files or time.time() - files[0].stat().st_mtime > BUILDS_TTL_S:
            return error_page(request, _DOWNLOAD_EXPIRED, status_code=404)
        article = files[0].stem.split("__", 1)[1]
        return FileResponse(files[0], media_type="application/pdf", filename=f"Техпак_{article}.pdf")

    @app.get("/health")
    async def health():
        return {"status": "ok", "template": str(assets.template.path), "variants": len(config.variants)}

    return app


def create_app_from_env() -> FastAPI:
    assets = load_assets(
        Path(os.environ.get("TECHPACK_CONFIG", "config/techpack.yaml")),
        Path(os.environ.get("TECHPACK_TEMPLATE", "template/template.pdf")),
        Path(os.environ.get("TECHPACK_FONTS", "assets/fonts")),
    )
    cache = Path(os.environ.get("TECHPACK_CACHE", "cache"))
    return create_app(assets, Fetcher(cache), cache / "builds")
