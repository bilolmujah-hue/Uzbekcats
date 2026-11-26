"""Hisobni to'ldirish (karta + chek)."""

from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ... import texts
from ...config import settings
from ...db import db
from ...services import workflows
from ...texts import fmt, h, money
from .. import keyboards as kb
from ..callbacks import Nav, Pick
from ..states import Topup
from ..ui import alert, show

logger = logging.getLogger(__name__)
router = Router(name="topup")
router.message.filter(F.chat.type == "private")


async def topup_menu(target: Message | CallbackQuery, state: FSMContext, user: dict) -> None:
    await state.clear()
    await show(target, fmt(texts.TOPUP_MENU, balance=money(user["balance"])), kb.topup_menu())


@router.message(Command("balans"))
async def cmd_balance(message: Message, state: FSMContext, db_user: dict | None) -> None:
    if not db_user:
        await message.answer(texts.NEED_REGISTER)
        return
    await topup_menu(message, state, db_user)


@router.callback_query(Nav.filter(F.to == "topup"))
async def nav_topup(call: CallbackQuery, state: FSMContext, db_user: dict | None) -> None:
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    await topup_menu(call, state, db_user)


@router.callback_query(Nav.filter(F.to == "topup_card"))
async def topup_card(call: CallbackQuery, state: FSMContext, db_user: dict | None) -> None:
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    await state.set_state(Topup.amount)
    await show(call, texts.TOPUP_AMOUNT.format(min=money(settings.min_topup_amount)), kb.topup_amounts())


async def create_request(target: Message | CallbackQuery, state: FSMContext, amount: int) -> None:
    if not settings.min_topup_amount <= amount <= settings.max_topup_amount:
        await show(target, texts.TOPUP_AMOUNT_BAD.format(min=money(settings.min_topup_amount),
                                                         max=money(settings.max_topup_amount)), kb.topup_amounts())
        return
    card = await db.active_card()
    if not card:
        await state.clear()
        await show(target, fmt(texts.TOPUP_NO_CARD), kb.back_kb("topup"))
        return
    payment = await db.create_payment(target.from_user.id, amount, card, source="bot")
    await state.set_state(Topup.receipt)
    await state.update_data(payment_id=payment["id"])
    number = " ".join(re.findall(r".{1,4}", str(card["number"])))
    await show(target, texts.TOPUP_INSTRUCTIONS.format(card=number, holder=h(card["holder"]), amount=money(amount),
                                                       minutes=settings.topup_timer_minutes),
               kb.back_kb("topup", "✖️ Bekor qilish"))


@router.callback_query(Topup.amount, Pick.filter(F.field == "topup"))
async def pick_amount(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await create_request(call, state, int(callback_data.value))


@router.message(Topup.amount, F.text)
async def amount_text(message: Message, state: FSMContext) -> None:
    digits = re.sub(r"[\s.,']", "", message.text)
    if not digits.isdigit():
        await message.answer(texts.TOPUP_AMOUNT_BAD.format(min=money(settings.min_topup_amount),
                                                           max=money(settings.max_topup_amount)))
        return
    await create_request(message, state, int(digits))


@router.message(Topup.receipt, F.photo | F.document)
async def got_receipt(message: Message, state: FSMContext, bot: Bot) -> None:
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.document and (message.document.mime_type or "").startswith(("image/", "application/pdf")):
        file_id = message.document.file_id
    else:
        await message.answer(texts.TOPUP_SEND_RECEIPT)
        return
    data = await state.get_data()
    payment = await db.attach_receipt(data.get("payment_id", 0), message.from_user.id, file_id)
    await state.clear()
    if payment is None:
        await message.answer("⚠️ To'lov so'rovi topilmadi yoki yopilgan. Qaytadan boshlang.",
                             reply_markup=kb.back_kb("topup"))
        return
    await message.answer(fmt(texts.TOPUP_RECEIPT_OK), reply_markup=kb.back_kb("main", "🏠 Asosiy menyu"))
    if message.document:
        payment["receipt_file_id"] = None  # hujjatni alohida yuboramiz
        await workflows.notify_admin_receipt(bot, payment)
        try:
            await bot.send_document(settings.tech_admin_id, file_id, caption=f"🧾 Chek #{payment['id']}")
        except Exception:
            logger.exception("Chek hujjati yuborilmadi")
    else:
        await workflows.notify_admin_receipt(bot, payment)


@router.message(Topup.receipt)
async def receipt_other(message: Message) -> None:
    await message.answer(texts.TOPUP_SEND_RECEIPT)
