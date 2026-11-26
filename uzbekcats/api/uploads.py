"""Fayl yuklashlarni tekshirish (hajm va haqiqiy format — magic bytes bo'yicha)."""

from __future__ import annotations

from fastapi import HTTPException, UploadFile, status

MB = 1024 * 1024
LIMITS = {"photo": 8 * MB, "video": 20 * MB, "receipt": 8 * MB}


def sniff_mime(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1"):
            return None  # HEIC Telegramda ko'rinmaydi — Web App JPEG ga o'giradi
        return "video/quicktime" if brand == b"qt  " else "video/mp4"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video/webm"
    if head.startswith(b"%PDF"):
        return "application/pdf"
    return None


async def read_upload(file: UploadFile, kind: str) -> tuple[bytes, str]:
    limit = LIMITS[kind]
    data = await file.read(limit + 1)
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Fayl bo'sh")
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Fayl {limit // MB} MB dan oshmasin")
    mime = sniff_mime(data[:16])
    allowed = {
        "photo": ("image/",),
        "video": ("video/",),
        "receipt": ("image/", "application/pdf"),
    }[kind]
    if mime is None or not mime.startswith(allowed):
        names = {"photo": "JPG, PNG yoki WEBP rasm", "video": "MP4 video", "receipt": "rasm yoki PDF"}
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Faqat {names[kind]} yuklang")
    return data, mime
