"""FastAPI ilovasi."""

from __future__ import annotations

import logging
from pathlib import Path

from aiogram import Bot
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .. import __version__
from . import routes_admin, routes_public, routes_user

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
INDEX_HTML = ROOT / "index.html"


def create_app(bot: Bot, runtime: object | None = None) -> FastAPI:
    app = FastAPI(title="UzbekCats API", version=__version__, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.state.bot = bot
    app.state.runtime = runtime

    # Autentifikatsiya cookie emas, header orqali — shuning uchun credentials kerak emas
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                       allow_credentials=False, max_age=86400)
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    app.include_router(routes_public.router)
    app.include_router(routes_user.router)
    app.include_router(routes_admin.router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        message = str(first.get("msg", "Ma'lumot noto'g'ri")).removeprefix("Value error, ")
        return JSONResponse({"detail": message}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("API xatosi: %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Serverda kutilmagan xatolik. Birozdan so'ng urinib ko'ring."},
                            status_code=500)

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(INDEX_HTML, media_type="text/html", headers={"Cache-Control": "no-cache"})

    return app
