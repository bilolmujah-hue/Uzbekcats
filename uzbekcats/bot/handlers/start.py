"""/start, majburiy obuna va ro'yxatdan o'tish."""

from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from ... import texts
from ...config import settings
from ...db import db
from ...services.workflows import safe_send
from ...texts import fmt
from .. import keyboards as kb
from ..callbacks import Nav
from ..states import Reg
from ..ui import alert, send_main_menu, show
from .ads import start_ad_flow

logger = logging.getLogger(__name__)
router = Router(name="start")
router.message.filter(F.chat.type == "private")

PHONE_RE = re.compile(r"^\+?998\d{9}$")
MEMBER_STATUSES = {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}


async def check_subscription(bot: Bot, user_id: int) -> tuple[bool, bool]:
    """Obunani tekshirish. Bot kanalda admin bo'lmasa (xato) — foydalanuvchini to'xtatmaymiz."""

    async def is_member(chat_id: int) -> bool:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
        except TelegramAPIError as exc:
            logger.warning("Obunani tekshirib bo'lmadi (chat=%s): %s — o'tkazib yuborildi", chat_id, exc)
            return True
        if member.status in MEMBER_STATUSES:
            return True
        return member.status == ChatMemberStatus.RESTRICTED and bool(getattr(member, "is_member", False))

    return await is_member(settings.channel_sotish_id), await is_member(settings.channel_hadiya_id)


def subscription_text(sotish_ok: bool, hadiya_ok: bool) -> str:
    return fmt(
        texts.SUBSCRIBE,
        sotish="✅" if sotish_ok else "▫️",
        hadiya="✅" if hadiya_ok else "▫️",
        sotish_username=settings.channel_sotish_username,
        hadiya_username=settings.channel_hadiya_username,
    )


async def ask_phone(message: Message, state: FSMContext) -> None:
    await state.set_state(Reg.phone)
    await message.answer(texts.WELCOME_NEW)
    await message.answer(texts.ASK_PHONE_HINT, reply_markup=kb.phone_request())


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext, bot: Bot,
                    db_user: dict | None, is_admin: bool) -> None:
    payload = (command.args or "").strip()
    previous = await state.get_data()
    await state.clear()

    if db_user:
        if payload == "reklama":
            await start_ad_flow(message, state)
            return
        await send_main_menu(message, message.from_user.id, is_admin)
        return

    data = {"deep_link": payload or previous.get("deep_link")}
    if payload.startswith("REF") and payload[3:].isdigit():
        data["referrer_id"] = int(payload[3:])
    elif previous.get("referrer_id"):
        data["referrer_id"] = previous["referrer_id"]
    await state.update_data(**data)

    if settings.require_subscription:
        sotish_ok, hadiya_ok = await check_subscription(bot, message.from_user.id)
        if not (sotish_ok and hadiya_ok):
            await state.set_state(Reg.subscription)
            await message.answer(subscription_text(sotish_ok, hadiya_ok),
                                 reply_markup=kb.subscription(sotish_ok, hadiya_ok))
            return
    await ask_phone(message, state)


@router.callback_query(Nav.filter(F.to == "checksub"))
async def on_check_subscription(call: CallbackQuery, state: FSMContext, bot: Bot, db_user: dict | None) -> None:
    sotish_ok, hadiya_ok = await check_subscription(bot, call.from_user.id)
    if not (sotish_ok and hadiya_ok):
        await alert(call, texts.SUBSCRIBE_MISSING)
        await show(call, subscription_text(sotish_ok, hadiya_ok), kb.subscription(sotish_ok, hadiya_ok))
        return
    await alert(call, "✅ Rahmat! Obuna tasdiqlandi", show_alert=False)
    try:
        await call.message.delete()
    except TelegramAPIError:
        pass
    if db_user:
        await send_main_menu(call.message, call.from_user.id, settings.is_admin(call.from_user.id))
        return
    await ask_phone(call.message, state)


@router.message(Reg.subscription)
async def subscription_reminder(message: Message, bot: Bot) -> None:
    sotish_ok, hadiya_ok = await check_subscription(bot, message.from_user.id)
    await message.answer(subscription_text(sotish_ok, hadiya_ok), reply_markup=kb.subscription(sotish_ok, hadiya_ok))


@router.message(Reg.phone, F.contact)
async def on_contact(message: Message, state: FSMContext, is_admin: bool) -> None:
    if message.contact.user_id and message.contact.user_id != message.from_user.id:
        await message.answer(texts.PHONE_NOT_OWN, reply_markup=kb.phone_request())
        return
    await register(message, state, message.contact.phone_number, is_admin)


@router.message(Reg.phone, F.text)
async def on_phone_text(message: Message, state: FSMContext, is_admin: bool) -> None:
    phone = re.sub(r"[\s\-()]", "", message.text or "")
    if not PHONE_RE.match(phone):
        await message.answer(texts.ASK_PHONE_HINT, reply_markup=kb.phone_request())
        return
    await register(message, state, phone, is_admin)


@router.message(Reg.phone)
async def on_phone_other(message: Message) -> None:
    await message.answer(texts.ASK_PHONE_HINT, reply_markup=kb.phone_request())


async def register(message: Message, state: FSMContext, phone: str, is_admin: bool) -> None:
    data = await state.get_data()
    user = message.from_user
    try:
        created = await db.create_user(
            user.id,
            f"@{user.username}" if user.username else None,
            user.full_name,
            phone,
            data.get("referrer_id"),
        )
    except ValueError:
        await message.answer(fmt(texts.PHONE_TAKEN), reply_markup=ReplyKeyboardRemove())
        return

    await state.clear()
    await message.answer(fmt(texts.REGISTERED, number=created["user_number"]), reply_markup=ReplyKeyboardRemove())
    logger.info("Yangi foydalanuvchi: id=%s #%s", user.id, created["user_number"])

    if data.get("referrer_id") and created.get("referred_by"):
        await safe_send(message.bot, created["referred_by"],
                        "🎉 Sizning havolangiz orqali yangi a'zo qo'shildi! <b>+1 ball</b>")

    if data.get("deep_link") == "reklama":
        await start_ad_flow(message, state)
        return
    await send_main_menu(message, user.id, is_admin)
