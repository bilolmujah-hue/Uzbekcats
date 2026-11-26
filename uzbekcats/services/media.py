"""Media havolalari (ref) bilan ishlash.

E'lon rasmlari bazada uch xil ko'rinishda saqlanadi:
* ``m:<id>``        — Web App'dan yuklangan, ``media`` jadvalida (doimiy saqlanadi)
* ``http(s)://...`` — eski versiyadagi URL'lar
* boshqa qatorlar   — bot orqali yuborilgan Telegram ``file_id``
"""

from __future__ import annotations

from urllib.parse import quote

from aiogram.types import BufferedInputFile, Message

from ..db import db

MEDIA_PREFIX = "m:"


def is_db_media(ref: str) -> bool:
    return ref.startswith(MEDIA_PREFIX)


def public_url(ref: str) -> str:
    """Web App ko'rsatishi mumkin bo'lgan URL (nisbiy yo'l API serverga nisbatan)."""
    if is_db_media(ref):
        return f"/api/media/{ref[len(MEDIA_PREFIX):]}"
    if ref.startswith(("http://", "https://")):
        return ref
    return f"/api/tg-file/{quote(ref, safe='')}"


def public_urls(refs: list[str]) -> list[str]:
    return [public_url(r) for r in refs or []]


async def as_input(ref: str, *, video: bool = False) -> str | BufferedInputFile:
    """Telegramga yuborish uchun tayyor obyekt."""
    if not is_db_media(ref):
        return ref
    media = await db.get_media(ref[len(MEDIA_PREFIX):])
    if media is None:
        raise LookupError(f"Media topilmadi: {ref}")
    if media.get("tg_file_id"):
        return media["tg_file_id"]
    ext = "mp4" if video or media["mime"].startswith("video/") else "jpg"
    return BufferedInputFile(bytes(media["data"]), filename=f"{media['id']}.{ext}")


async def remember_file_id(ref: str, message: Message) -> None:
    """Birinchi yuborishdan keyin Telegram file_id ni keshlaymiz — keyingisi tezroq."""
    if not is_db_media(ref):
        return
    file_id = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.video:
        file_id = message.video.file_id
    elif message.document:
        file_id = message.document.file_id
    if file_id:
        await db.set_media_file_id(ref[len(MEDIA_PREFIX):], file_id)
