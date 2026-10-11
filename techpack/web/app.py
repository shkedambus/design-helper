"""Сборка FastAPI-приложения: шаблоны, статика, маршруты, настройки из окружения."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from techpack.api import Assets, load_assets
from techpack.gifts.fetch import Fetcher, PageSource
from techpack.web.builds import BuildStore
from techpack.web.render import scheme_svg
from techpack.web.routes import make_router

HERE = Path(__file__).parent


def create_app(assets: Assets, fetcher: PageSource, builds_dir: Path) -> FastAPI:
    app = FastAPI(title="Техпак")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals["scheme_svg"] = scheme_svg
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.include_router(make_router(assets, fetcher, BuildStore(builds_dir), templates))
    return app


def create_app_from_env() -> FastAPI:
    assets = load_assets(
        Path(os.environ.get("TECHPACK_CONFIG", "config/techpack.yaml")),
        Path(os.environ.get("TECHPACK_TEMPLATE", "template/template.pdf")),
        Path(os.environ.get("TECHPACK_FONTS", "assets/fonts")),
        Path(os.environ.get("TECHPACK_SHIELD", "assets/shield.svg")),
    )
    cache = Path(os.environ.get("TECHPACK_CACHE", "cache"))
    return create_app(assets, Fetcher(cache), cache / "builds")
