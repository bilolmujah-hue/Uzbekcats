"""Bot va Dispatcher yaratish, global xato ushlagich, buyruqlar menyusi."""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    ErrorEvent,
    MenuButtonWebApp,
    WebAppInfo,
)

from .. import texts
from ..config import settings
from ..db import db
from .handlers import build_router
from .middlewares import UserContextMiddleware
from .storage import PostgresStorage

logger = logging.getLogger(__name__)

USER_COMMANDS = [
    BotCommand(command="start", description="Asosiy menyu"),
    BotCommand(command="reklama", description="Yangi e'lon joylash"),
    BotCommand(command="elonlarim", description="Mening e'lonlarim"),
    BotCommand(command="balans", description="Balans va to'ldirish"),
    BotCommand(command="konkurs", description="Konkurs va reyting"),
    BotCommand(command="help", description="Yordam"),
    BotCommand(command="cancel", description="Amalni bekor qilish"),
]
ADMIN_COMMANDS = USER_COMMANDS + [BotCommand(command="admin", description="Admin panel va statistika")]


def create_bot() -> Bot:
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )


def create_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=PostgresStorage(db))
    middleware = UserContextMiddleware()
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)
    dp.include_router(build_router())

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        logger.error("Handler xatosi (update=%s): %s", event.update.update_id, event.exception,
                     exc_info=event.exception)
        update = event.update
        try:
            if update.callback_query:
                await update.callback_query.answer("⚠️ Xatolik yuz berdi. Qayta urinib ko'ring.", show_alert=True)
            elif update.message and update.message.chat.type == "private":
                await update.message.answer(texts.GENERIC_ERROR)
        except TelegramAPIError:
            pass
        return True

    return dp


async def configure_bot(bot: Bot) -> None:
    """Buyruqlar va «Bozor» menyu tugmasini sozlash (xatolar ishga tushishni to'xtatmaydi)."""
    try:
        await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeDefault())
        for admin_id in settings.admin_ids:
            try:
                await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))
            except TelegramAPIError:
                logger.info("Admin %s uchun buyruqlar o'rnatilmadi (botni /start qilmagan bo'lishi mumkin)", admin_id)
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Bozor", web_app=WebAppInfo(url=settings.webapp_url))
        )
        await bot.set_my_short_description("🐾 Mushuklar bozori: soting, hadiya qiling, yangi do'st toping.")
    except TelegramAPIError as exc:
        logger.warning("Bot sozlamalarini o'rnatib bo'lmadi: %s", exc)
