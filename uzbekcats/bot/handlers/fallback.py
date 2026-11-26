"""Hech bir handler ushlamagan xabar va tugmalar — bot hech qachon jim qolmaydi."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ... import texts
from .. import keyboards as kb
from ..ui import alert

router = Router(name="fallback")


@router.message(F.chat.type == "private")
async def unknown_message(message: Message, state: FSMContext, db_user: dict | None, is_admin: bool) -> None:
    if not db_user:
        await message.answer(texts.NEED_REGISTER)
        return
    if await state.get_state():
        await message.answer(
            "👆 Iltimos, yuqoridagi tugmalardan birini tanlang yoki kerakli ma'lumotni yuboring.\n"
            "Bekor qilish: /cancel"
        )
        return
    await message.answer(texts.UNKNOWN_MESSAGE, reply_markup=kb.main_menu(is_admin))


@router.callback_query()
async def unknown_callback(call: CallbackQuery) -> None:
    await alert(call, texts.STALE_BUTTON)
