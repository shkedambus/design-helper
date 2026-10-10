from __future__ import annotations

import base64
import os
import re
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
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


_BUILD_LOCK = threading.Lock()


def _serialized_build(*args):
    # PyMuPDF не поддерживает работу из нескольких потоков одновременно
    with _BUILD_LOCK:
        return build(*args)


def parse_mm(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value.strip().replace(",", "."))
    except ValueError:
        raise BuildError(f"Размер щита должен быть числом в мм, получено {value!r}") from None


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

    def error_page(request: Request, message: str, url: str = ""):
        return templates.TemplateResponse(request, "index.html", {"error": message, "url": url}, status_code=400)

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
        pid: str = Form(...),
        scheme: int = Form(...),
        area: str = Form(""),
        color: str = Form("default"),
        variant: str = Form(...),
        width: str = Form(""),
        height: str = Form(""),
    ):
        try:
            place_id, _, area_index = area.partition(":")
            if not area_index.isdigit():
                raise BuildError("Выберите место нанесения на схеме")
            choices = Choices(
                scheme_index=scheme,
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
    async def download(token: str):
        if not _TOKEN_RE.match(token):
            return JSONResponse({"detail": "not found"}, status_code=404)
        files = sorted(builds_dir.glob(f"{token}__*.pdf"))
        if not files:
            return JSONResponse({"detail": "not found"}, status_code=404)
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
