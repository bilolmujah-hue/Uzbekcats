"""Middleware'lar: foydalanuvchi konteksti, ban va texnik rejim tekshiruvi."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from .. import texts
from ..config import settings
from ..db import db
from ..texts import fmt

logger = logging.getLogger(__name__)

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


class _BotEnabledCache:
    ttl = 15.0

    def __init__(self) -> None:
        self.value = True
        self.expires = 0.0

    async def get(self) -> bool:
        if time.monotonic() >= self.expires:
            try:
                self.value = await db.is_bot_enabled()
            except Exception:
                logger.exception("bot_enabled o'qilmadi")
            self.expires = time.monotonic() + self.ttl
        return self.value

    def invalidate(self) -> None:
        self.expires = 0.0


bot_enabled_cache = _BotEnabledCache()


class UserContextMiddleware(BaseMiddleware):
    """Shaxsiy chatdagi har bir xabar/tugma uchun: db_user va is_admin ni beradi,
    bloklangan foydalanuvchi va texnik rejimni tekshiradi."""

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        if isinstance(event, Message):
            chat = event.chat
        elif isinstance(event, CallbackQuery):
            chat = event.message.chat if event.message else None
        else:
            return await handler(event, data)

        user = event.from_user
        if user is None or user.is_bot:
            return None
        # Guruh xabarlari (moderatsiya) alohida router'da, bu tekshiruvlarsiz
        if chat is not None and chat.type != "private":
            data["db_user"] = None
            data["is_admin"] = settings.is_admin(user.id)
            return await handler(event, data)

        is_admin = settings.is_admin(user.id)
        db_user = await db.get_user(user.id)
        if db_user and db_user.get("is_admin"):
            is_admin = True
        data["db_user"] = db_user
        data["is_admin"] = is_admin

        if not is_admin:
            block_text = None
            if db_user and db_user.get("is_banned"):
                block_text = fmt(texts.USER_BANNED)
            elif not await bot_enabled_cache.get():
                block_text = fmt(texts.BOT_DISABLED)
            if block_text:
                if isinstance(event, CallbackQuery):
                    await event.answer(block_text.replace("<b>", "").replace("</b>", "")[:200], show_alert=True)
                else:
                    await event.answer(block_text)
                return None

        if db_user:
            full_name = user.full_name
            username = f"@{user.username}" if user.username else None
            if db_user.get("full_name") != full_name or (username and db_user.get("username") != username):
                try:
                    await db.touch_user(user.id, username or db_user.get("username"), full_name)
                except Exception:
                    logger.debug("touch_user xatosi", exc_info=True)
        return await handler(event, data)
