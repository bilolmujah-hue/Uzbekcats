"""Ochiq endpoint'lar: konfiguratsiya, bozor, reyting, media."""

from __future__ import annotations

import io
import logging
from datetime import UTC, datetime

from aiogram.exceptions import TelegramAPIError
from fastapi import APIRouter, HTTPException, Request, Response

from .. import catalog
from ..config import settings
from ..db import db
from ..services.userbot import userbot
from .serializers import initials, public_ad

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}


@router.get("/health")
async def health(request: Request) -> dict:
    db_ok = await db.ping()
    runtime = getattr(request.app.state, "runtime", None)
    return {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "bot_polling": bool(runtime and runtime.polling),
        "userbot": userbot.connected,
        "time": datetime.now(UTC).isoformat(),
    }


@router.get("/config")
async def config() -> dict:
    return {
        "bot_username": settings.bot_username,
        "bot_link": settings.bot_link,
        "channels": {
            "sotish": {"username": settings.channel_sotish_username, "link": settings.channel_sotish_link},
            "hadiya": {"username": settings.channel_hadiya_username, "link": settings.channel_hadiya_link},
        },
        "tariffs": [
            {**{k: v for k, v in t.items() if k != "prices"}, "prices": {str(n): p for n, p in t["prices"].items()}}
            for t in catalog.TARIFFS.values()
        ],
        "max_cats": catalog.MAX_CATS,
        "max_photos": settings.max_photos,
        "max_video_seconds": settings.max_video_seconds,
        "min_topup": settings.min_topup_amount,
        "max_topup": settings.max_topup_amount,
        "topup_minutes": settings.topup_timer_minutes,
        "web_ad_days": await db.ad_duration_days(),
        "regions": catalog.REGIONS,
        "ages": catalog.AGES,
        "breeds": catalog.BREEDS,
        "genders": catalog.GENDERS,
        "health": catalog.HEALTH,
        "breeding": catalog.BREEDING,
        "currencies": catalog.CURRENCIES,
        "support": {"tech": settings.tech_admin_username, "main": settings.main_admin_username},
    }


@router.get("/ads")
async def list_ads() -> list[dict]:
    return [public_ad(ad) for ad in await db.active_web_ads()]


@router.get("/ads/{ad_id}")
async def get_ad(ad_id: int) -> dict:
    ad = await db.public_ad(ad_id)
    if ad is None:
        raise HTTPException(404, "E'lon topilmadi yoki yopilgan")
    return public_ad(ad)


@router.get("/rating")
async def rating() -> list[dict]:
    return [
        {"rank": i, "name": u["full_name"] or "Foydalanuvchi", "score": u["score"], "initials": initials(u["full_name"])}
        for i, u in enumerate(await db.top_users(50), 1)
    ]


@router.get("/media/{media_id}")
async def get_media(media_id: str) -> Response:
    if not media_id.isalnum() or len(media_id) != 32:
        raise HTTPException(404, "Topilmadi")
    item = await db.get_media(media_id)
    if item is None or item["kind"] == "receipt":
        raise HTTPException(404, "Topilmadi")
    return Response(bytes(item["data"]), media_type=item["mime"], headers=IMMUTABLE)


async def download_telegram_file(request: Request, file_id: str) -> tuple[bytes, str]:
    bot = request.app.state.bot
    try:
        file = await bot.get_file(file_id)
        buffer = io.BytesIO()
        await bot.download_file(file.file_path, destination=buffer)
    except TelegramAPIError as exc:
        logger.info("Telegram faylini yuklab bo'lmadi: %s", exc)
        raise HTTPException(404, "Fayl topilmadi") from None
    path = (file.file_path or "").lower()
    if path.endswith((".mp4", ".mov")):
        mime = "video/mp4"
    elif path.endswith(".pdf"):
        mime = "application/pdf"
    elif path.endswith(".png"):
        mime = "image/png"
    else:
        mime = "image/jpeg"
    return buffer.getvalue(), mime


@router.get("/tg-file/{file_id:path}")
async def telegram_file(file_id: str, request: Request) -> Response:
    """Bot orqali yuklangan e'lon rasmlarini Web App'da ko'rsatish (faqat e'londagi fayllar)."""
    if len(file_id) > 255 or not await db.photo_ref_exists(file_id):
        raise HTTPException(404, "Topilmadi")
    data, mime = await download_telegram_file(request, file_id)
    return Response(data, media_type=mime, headers={"Cache-Control": "public, max-age=604800"})
