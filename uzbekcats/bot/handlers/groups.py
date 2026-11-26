"""Guruhlarda reklama tarqatishga qarshi moderatsiya."""

from __future__ import annotations

import logging
import re
from datetime import timedelta

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from ...catalog import BANNED_PHRASES
from ...config import settings
from ...db import db, utcnow
from ...texts import h

logger = logging.getLogger(__name__)
router = Router(name="groups")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))

MAX_WARNINGS = 3
MUTE_HOURS = 24
# Har bir ibora to'liq so'z sifatida qidiriladi: "бор" so'zi "борди" ichida ushlanmaydi
BANNED_RE = re.compile(
    "|".join(rf"(?<!\w){re.escape(p.lower())}(?!\w)" for p in sorted(BANNED_PHRASES, key=len, reverse=True)),
    re.IGNORECASE,
)
ANONYMOUS_ADMIN_ID = 1087968824


@router.message(F.text | F.caption)
async def moderate(message: Message, bot: Bot) -> None:
    user = message.from_user
    if user is None or user.is_bot or user.id == ANONYMOUS_ADMIN_ID or message.sender_chat:
        return
    if settings.is_admin(user.id):
        return
    text = (message.text or message.caption or "").lower()
    if not BANNED_RE.search(text):
        return
    try:
        member = await bot.get_chat_member(message.chat.id, user.id)
        if member.status in ("administrator", "creator"):
            return
    except TelegramAPIError:
        pass

    try:
        await message.delete()
    except TelegramAPIError as exc:
        logger.warning("Guruh xabarini o'chirib bo'lmadi (bot admin emasmi?): %s", exc)

    count = await db.add_warning(user.id)
    mention = f'<a href="tg://user?id={user.id}">{h(user.first_name)}</a>'
    if count >= MAX_WARNINGS:
        await db.reset_warnings(user.id, MUTE_HOURS)
        try:
            await bot.restrict_chat_member(
                message.chat.id, user.id, permissions=ChatPermissions(can_send_messages=False),
                until_date=utcnow() + timedelta(hours=MUTE_HOURS),
            )
        except TelegramAPIError as exc:
            logger.warning("Foydalanuvchini cheklab bo'lmadi: %s", exc)
        text = (f"🚫 {mention}, siz {MAX_WARNINGS} marta qoidani buzdingiz — "
                f"{MUTE_HOURS} soatga yozish cheklandi.\n\nE'lonni bot orqali joylang 👇")
    else:
        left = MAX_WARNINGS - count
        text = (f"⚠️ {mention}, guruhda reklama tarqatish taqiqlangan.\n"
                f"Ogohlantirish: <b>{count}/{MAX_WARNINGS}</b>. Yana {left} marta — {MUTE_HOURS} soatlik cheklov.\n\n"
                "E'lonni bot orqali joylang 👇")
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📢 E'lon joylash", url=f"{settings.bot_link}?start=reklama")
    ]])
    try:
        await bot.send_message(message.chat.id, text, reply_markup=markup)
    except TelegramAPIError as exc:
        logger.warning("Guruhga ogohlantirish yuborilmadi: %s", exc)
