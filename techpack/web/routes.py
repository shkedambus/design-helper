"""HTTP-маршруты: страницы, сборка техпака, скачивание PDF."""

from __future__ import annotations

import base64
import math
import threading
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from techpack.api import Assets, BuildError, NoScheme, analyze, build
from techpack.gifts.fetch import FetchError, PageSource
from techpack.gifts.parse import ParseError
from techpack.models import Choices, PrintArea, Visual, fmt_mm
from techpack.pdf.shield import default_shield_size_mm
from techpack.web.builds import BuildStore

_USER_ERRORS = (FetchError, ParseError, NoScheme)
_DOWNLOAD_EXPIRED = "Ссылка на PDF устарела: готовые файлы хранятся 1 час. Соберите техпак заново."

MAX_VISUAL_BYTES = 20 * 1024 * 1024
ILLUSTRATOR_SCRIPT = Path(__file__).parent / "static" / "techpack-layers.jsx"
ILLUSTRATOR_SCRIPT_NAME = "Техпак — слои.jsx"  # имя файла становится пунктом меню «Файл → Сценарии»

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


async def read_visual(upload: UploadFile | None) -> Visual | None:
    if upload is None or not upload.filename:  # файл не выбран: браузер шлёт пустую часть без имени
        return None
    data = await upload.read(MAX_VISUAL_BYTES + 1)
    if len(data) > MAX_VISUAL_BYTES:
        raise BuildError(f"Файл визуализации больше {MAX_VISUAL_BYTES // (1024 * 1024)} МБ")
    return Visual(data, upload.filename)


def make_router(assets: Assets, fetcher: PageSource, builds: BuildStore, templates: Jinja2Templates) -> APIRouter:
    router = APIRouter()
    config = assets.config

    def variants(color: str) -> list:
        return [(vid, config.variants[vid]) for vid in config.variants_for(None if color == "default" else color)]

    def shield_size(area: PrintArea) -> tuple[str, str]:
        w, h = default_shield_size_mm(assets.shield.aspect, area.bbox.width, area.bbox.height)
        return fmt_mm(w), fmt_mm(h)

    def error_page(request: Request, message: str, url: str = "", status_code: int = 400):
        return templates.TemplateResponse(
            request, "index.html", {"error": message, "url": url}, status_code=status_code
        )

    @router.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        return templates.TemplateResponse(request, "index.html", {"error": None, "url": ""})

    @router.post("/analyze")
    async def do_analyze(request: Request, url: str = Form(...)):
        try:
            product = await analyze(url, fetcher, config)
        except _USER_ERRORS as e:
            return error_page(request, str(e), url)
        return RedirectResponse(f"/product/{product.id}", status_code=303)

    @router.get("/product/{pid}", response_class=HTMLResponse)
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
            "aspect": f"{assets.shield.aspect:.4f}".rstrip("0").rstrip("."),
            "shield_size": shield_size,
        })

    @router.get("/variants", response_class=HTMLResponse)
    async def variants_partial(request: Request, color: str = "default"):
        return templates.TemplateResponse(request, "_variants.html", {"variants": variants(color)})

    @router.post("/build", response_class=HTMLResponse)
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
        title_task: str = Form(""),
        title_merch: str = Form(""),
        visual: UploadFile | None = File(None),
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
                title_task=title_task,
                title_merch=title_merch,
                visual=await read_visual(visual),
            )
            product = await analyze(f"https://gifts.ru/id/{pid}", fetcher, config)
            result = await run_in_threadpool(_serialized_build, product, choices, assets)
        except (BuildError, *_USER_ERRORS) as e:
            return templates.TemplateResponse(request, "_result.html", {"error": str(e)})
        token = builds.save(result.pdf, result.layers_pdf, product.article)
        return templates.TemplateResponse(request, "_result.html", {
            "error": None,
            "token": token,
            "warnings": result.warnings,
            "preview": base64.b64encode(result.preview_png).decode(),
        })

    def send_build(request: Request, token: str, layers: bool):
        found = builds.find(token, layers=layers)
        if found is None:
            return error_page(request, _DOWNLOAD_EXPIRED, status_code=404)
        path, filename = found
        return FileResponse(path, media_type="application/pdf", filename=filename)

    @router.get("/download/{token}")
    async def download(request: Request, token: str):
        return send_build(request, token, layers=False)

    @router.get("/download/{token}/layers")
    async def download_layers(request: Request, token: str):
        return send_build(request, token, layers=True)

    @router.get("/illustrator-script")
    async def illustrator_script():
        return FileResponse(ILLUSTRATOR_SCRIPT, media_type="application/javascript", filename=ILLUSTRATOR_SCRIPT_NAME)

    @router.get("/health")
    async def health():
        return {"status": "ok", "template": str(assets.template.path), "variants": len(config.variants)}

    return router
