"""Handler'lar uchun umumiy yordamchilar."""

from __future__ import annotations

import logging

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from .. import texts
from ..db import db
from ..texts import fmt, money
from . import keyboards as kb

logger = logging.getLogger(__name__)


async def show(target: Message | CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> Message:
    """Callback bo'lsa — xabarni tahrirlaydi (iloji bo'lmasa yangisini yuboradi), aks holda yangi xabar."""
    if isinstance(target, CallbackQuery):
        message = target.message
        try:
            await target.answer()
        except TelegramBadRequest:
            pass
        if isinstance(message, Message) and message.text is not None:
            try:
                return await message.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
            except TelegramBadRequest as exc:
                if "message is not modified" in str(exc):
                    return message
        if isinstance(message, Message):
            try:
                await message.delete()
            except TelegramBadRequest:
                pass
            return await message.answer(text, reply_markup=markup, disable_web_page_preview=True)
        return await target.bot.send_message(target.from_user.id, text, reply_markup=markup)
    return await target.answer(text, reply_markup=markup, disable_web_page_preview=True)


async def alert(call: CallbackQuery, text: str, show_alert: bool = True) -> None:
    try:
        await call.answer(text[:200], show_alert=show_alert)
    except TelegramBadRequest:
        pass


async def send_main_menu(target: Message | CallbackQuery, user_id: int, is_admin: bool) -> None:
    user = await db.get_user(user_id) or {}
    await show(
        target,
        fmt(texts.MAIN_MENU, balance=money(user.get("balance")), score=user.get("score") or 0),
        kb.main_menu(is_admin),
    )
