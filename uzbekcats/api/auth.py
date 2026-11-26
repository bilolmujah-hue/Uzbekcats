"""Telegram WebApp initData tekshiruvi (HMAC-SHA256, rasmiy algoritm)."""

from __future__ import annotations

import time

from aiogram.utils.web_app import WebAppInitData, safe_parse_webapp_init_data
from fastapi import Depends, Header, HTTPException, status

from ..config import settings
from ..db import db


def verify_init_data(init_data: str) -> WebAppInitData:
    if not init_data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ilovani Telegram ichida oching")
    try:
        data = safe_parse_webapp_init_data(settings.bot_token, init_data)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessiya tasdiqlanmadi. Ilovani qayta oching") from None
    auth_ts = data.auth_date.timestamp()
    if time.time() - auth_ts > settings.init_data_max_age:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessiya muddati tugagan. Ilovani qayta oching")
    if data.user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Foydalanuvchi ma'lumoti yo'q")
    return data


async def current_user(x_telegram_init_data: str = Header(default="")) -> dict:
    data = verify_init_data(x_telegram_init_data)
    user = await db.get_user(data.user.id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Avval botda ro'yxatdan o'ting: /start")
    if user.get("is_banned"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Hisobingiz bloklangan")
    user["is_admin"] = settings.is_admin(user["id"]) or bool(user.get("is_admin"))
    user["tg_username"] = data.user.username
    return user


async def admin_user(user: dict = Depends(current_user)) -> dict:
    if not user["is_admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Faqat adminlar uchun")
    return user
