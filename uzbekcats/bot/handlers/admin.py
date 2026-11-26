"""Admin funksiyalari: statistika, e'lon va to'lovlarni ko'rib chiqish, balans, ball, bot holati."""

from __future__ import annotations

import logging
import re
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command, Filter, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    TelegramObject,
)

from ...config import settings
from ...db import InsufficientBalance, db
from ...services import channel, workflows
from ...services.userbot import userbot
from ...texts import h, money
from .. import keyboards as kb
from ..callbacks import AdAction, Admin, PayAction
from ..middlewares import bot_enabled_cache
from ..states import AdminForm
from ..ui import alert, show

logger = logging.getLogger(__name__)


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, is_admin: bool = False, **_: Any) -> bool:
        return is_admin


router = Router(name="admin")
router.message.filter(F.chat.type == "private", IsAdmin())
router.callback_query.filter(IsAdmin())

QUICK_REASONS = ["Rasm sifati past", "Ma'lumotlar to'liq emas", "Qoidalarga zid", "Takroriy e'lon"]


def _status_markup(text: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=text, callback_data=Admin(action="noop").pack())]])


async def _mark_reviewed(call: CallbackQuery, text: str) -> None:
    try:
        await call.message.edit_reply_markup(reply_markup=_status_markup(text))
    except Exception:
        pass


# ------------------------------------------------------------------ panel
async def panel_text() -> str:
    s = await db.statistics()
    enabled = await db.is_bot_enabled()
    return (
        "🛡 <b>Admin panel</b>\n\n"
        f"👥 Foydalanuvchilar: <b>{s['total_users']}</b> (bugun +{s['today_users']})\n"
        f"📢 E'lonlar: <b>{s['total_ads']}</b> · faol {s['active_ads']}\n"
        f"⏳ Tekshiruvda: <b>{s['pending_ads']}</b> e'lon · <b>{s['pending_payments']}</b> chek\n\n"
        f"💰 Bugun: <b>{money(s['today_income'])}</b> so'm\n"
        f"📅 Kecha: {money(s['yesterday_income'])} so'm\n"
        f"📈 7 kun: {money(s['week_income'])} so'm\n"
        f"🗓 30 kun: {money(s['month_income'])} so'm\n"
        f"🏦 Jami tushum: {money(s['total_income'])} so'm\n"
        f"💳 Jami to'ldirishlar: {money(s['total_topups'])} so'm\n\n"
        f"🤖 Bot: {'🟢 yoqilgan' if enabled else '🔴 o' + chr(39) + 'chirilgan'} · "
        f"Userbot: {'🟢 ulangan' if userbot.connected else '⚪️ ulanmagan'}"
    )


async def show_panel(target: Message | CallbackQuery, user_id: int) -> None:
    await show(target, await panel_text(),
               kb.admin_panel(await db.is_bot_enabled(), user_id == settings.tech_admin_id))


@router.message(Command("admin", "stats"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await show_panel(message, message.from_user.id)


@router.callback_query(Admin.filter(F.action == "panel"))
async def cb_panel(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await show_panel(call, call.from_user.id)


@router.callback_query(Admin.filter(F.action == "noop"))
async def cb_noop(call: CallbackQuery) -> None:
    await alert(call, "Bu so'rov allaqachon ko'rib chiqilgan.", show_alert=False)


@router.callback_query(Admin.filter(F.action == "close"))
async def cb_close(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    try:
        await call.message.delete()
    except Exception:
        await call.answer()


@router.callback_query(Admin.filter(F.action == "toggle"))
async def cb_toggle(call: CallbackQuery) -> None:
    enabled = await db.is_bot_enabled()
    await db.set_setting("bot_enabled", "0" if enabled else "1")
    bot_enabled_cache.invalidate()
    await alert(call, "🔴 Bot foydalanuvchilar uchun o'chirildi" if enabled else "🟢 Bot yoqildi", show_alert=False)
    await show_panel(call, call.from_user.id)


@router.callback_query(Admin.filter(F.action == "pending_ads"))
async def cb_pending_ads(call: CallbackQuery, bot: Bot) -> None:
    ads = await db.list_ads("pending", limit=5)
    if not ads:
        await alert(call, "✅ Tekshiruvda e'lon yo'q", show_alert=False)
        return
    await call.answer()
    for ad in ads:
        await channel.send_ad(bot, call.from_user.id, ad, workflows.admin_ad_caption(ad, ad), kb.admin_ad_review(ad["id"]))


@router.callback_query(Admin.filter(F.action == "pending_pay"))
async def cb_pending_payments(call: CallbackQuery, bot: Bot) -> None:
    payments = [p for p in await db.list_payments("pending", limit=30) if p.get("receipt_file_id")][:5]
    if not payments:
        await alert(call, "✅ Tekshiruvda chek yo'q", show_alert=False)
        return
    await call.answer()
    for payment in payments:
        await workflows.notify_admin_receipt(bot, payment) if call.from_user.id == settings.tech_admin_id else \
            await call.message.answer(workflows.admin_payment_caption(payment, payment),
                                      reply_markup=kb.admin_payment_review(payment["id"]))


# ------------------------------------------------------------------ e'lonlarni ko'rib chiqish
@router.callback_query(AdAction.filter(F.action == "approve"))
async def cb_approve_ad(call: CallbackQuery, callback_data: AdAction, bot: Bot) -> None:
    await call.answer("⏳ Joylanmoqda...")
    try:
        ad = await workflows.approve_ad(bot, callback_data.ad_id)
    except workflows.WorkflowError as exc:
        await alert(call, f"⚠️ {exc}")
        await call.message.answer(f"⚠️ E'lon #{callback_data.ad_id}: {h(exc)}")
        return
    await _mark_reviewed(call, f"✅ Tasdiqlandi #{ad['id']}")
    url = channel.post_url(ad)
    await call.message.answer(f"✅ E'lon #{ad['id']} tasdiqlandi." + (f'\n<a href="{url}">Postni ko\'rish</a>' if url else ""))


@router.callback_query(AdAction.filter(F.action == "reject"))
async def cb_reject_ad(call: CallbackQuery, callback_data: AdAction, state: FSMContext) -> None:
    await state.set_state(AdminForm.reject_ad_reason)
    await state.update_data(target_id=callback_data.ad_id, review_chat=call.message.chat.id,
                            review_message=call.message.message_id)
    b = [[InlineKeyboardButton(text=r, callback_data=Admin(action="reason", value=str(i)).pack())]
         for i, r in enumerate(QUICK_REASONS)]
    b.append([InlineKeyboardButton(text="✖️ Bekor qilish", callback_data=Admin(action="close").pack())])
    await call.answer()
    await call.message.answer(f"❌ E'lon #{callback_data.ad_id} — rad etish sababini yozing yoki tanlang:",
                              reply_markup=InlineKeyboardMarkup(inline_keyboard=b))


async def _finish_reject(target: Message | CallbackQuery, state: FSMContext, bot: Bot, reason: str) -> None:
    data = await state.get_data()
    current = await state.get_state()
    await state.clear()
    reply = target.message if isinstance(target, CallbackQuery) else target
    try:
        if current == AdminForm.reject_payment_reason.state:
            await workflows.reject_payment(bot, data["target_id"], target.from_user.id, reason)
            done = f"❌ To'lov #{data['target_id']} rad etildi"
        else:
            ad = await workflows.reject_ad(bot, data["target_id"], reason)
            refund = f", {money(ad['price_paid'])} so'm qaytarildi" if ad.get("price_paid") else ""
            done = f"❌ E'lon #{ad['id']} rad etildi{refund}"
    except workflows.WorkflowError as exc:
        await reply.answer(f"⚠️ {h(exc)}")
        return
    try:
        await bot.edit_message_reply_markup(chat_id=data["review_chat"], message_id=data["review_message"],
                                            reply_markup=_status_markup(done[:60]))
    except Exception:
        pass
    if isinstance(target, CallbackQuery):
        await target.answer()
        await show(target, f"{done}.\nSabab: {h(reason)}")
    else:
        await reply.answer(f"{done}.\nSabab: {h(reason)}")


@router.callback_query(Admin.filter(F.action == "reason"),
                       StateFilter(AdminForm.reject_ad_reason, AdminForm.reject_payment_reason))
async def cb_quick_reason(call: CallbackQuery, callback_data: Admin, state: FSMContext, bot: Bot) -> None:
    reasons = QUICK_REASONS if await state.get_state() == AdminForm.reject_ad_reason.state else PAYMENT_REASONS
    await _finish_reject(call, state, bot, reasons[int(callback_data.value) % len(reasons)])


@router.message(AdminForm.reject_ad_reason, F.text)
@router.message(AdminForm.reject_payment_reason, F.text)
async def msg_reason(message: Message, state: FSMContext, bot: Bot) -> None:
    await _finish_reject(message, state, bot, message.text)


# ------------------------------------------------------------------ e'lonni tahrirlash
@router.callback_query(AdAction.filter(F.action == "edit"))
async def cb_edit_ad(call: CallbackQuery, callback_data: AdAction) -> None:
    await call.answer()
    await call.message.answer(f"✏️ E'lon #{callback_data.ad_id} — qaysi maydonni o'zgartiramiz?",
                              reply_markup=kb.admin_edit_fields(callback_data.ad_id))


@router.callback_query(Admin.filter(F.action == "edit"))
async def cb_edit_field(call: CallbackQuery, callback_data: Admin, state: FSMContext) -> None:
    ad_id, field = callback_data.value.split(":", 1)
    await state.set_state(AdminForm.edit_value)
    await state.update_data(ad_id=int(ad_id), field=field)
    names = {"address": "manzilni", "phone": "telefon raqamni", "price": "narxni"}
    await show(call, f"✏️ E'lon #{ad_id}: yangi {names.get(field, 'qiymat')} yozing:",
               InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                   text="✖️ Bekor qilish", callback_data=Admin(action="close").pack())]]))


@router.message(AdminForm.edit_value, F.text)
async def msg_edit_value(message: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    value = message.text.strip()[:100]
    if data["field"] == "price":
        value = re.sub(r"\D", "", value) or "0"
    ad = await db.update_ad_fields(data["ad_id"], **{data["field"]: value})
    if ad is None:
        await message.answer("⚠️ E'lon topilmadi.")
        return
    markup = kb.admin_ad_review(ad["id"]) if ad["status"] == "pending" else None
    await message.answer("✅ Saqlandi. Yangilangan ko'rinish:")
    await channel.send_ad(bot, message.chat.id, ad, workflows.admin_ad_caption(ad, ad, title="✏️ YANGILANGAN"),
                          markup)


# ------------------------------------------------------------------ to'lovlar
PAYMENT_REASONS = ["To'lov topilmadi", "Summa mos emas", "Chek o'qilmaydi"]


@router.callback_query(PayAction.filter(F.action == "approve"))
async def cb_approve_payment(call: CallbackQuery, callback_data: PayAction, bot: Bot) -> None:
    try:
        payment = await workflows.approve_payment(bot, callback_data.payment_id, call.from_user.id)
    except workflows.WorkflowError as exc:
        await alert(call, f"⚠️ {exc}")
        await _mark_reviewed(call, "Ko'rib chiqilgan")
        return
    await alert(call, f"✅ {money(payment['amount'])} so'm qo'shildi", show_alert=False)
    await _mark_reviewed(call, f"✅ Tasdiqlandi · {money(payment['amount'])} so'm")


@router.callback_query(PayAction.filter(F.action == "reject"))
async def cb_reject_payment(call: CallbackQuery, callback_data: PayAction, state: FSMContext) -> None:
    await state.set_state(AdminForm.reject_payment_reason)
    await state.update_data(target_id=callback_data.payment_id, review_chat=call.message.chat.id,
                            review_message=call.message.message_id)
    b = [[InlineKeyboardButton(text=r, callback_data=Admin(action="reason", value=str(i)).pack())]
         for i, r in enumerate(PAYMENT_REASONS)]
    b.append([InlineKeyboardButton(text="✖️ Bekor qilish", callback_data=Admin(action="close").pack())])
    await call.answer()
    await call.message.answer(f"❌ To'lov #{callback_data.payment_id} — sababini yozing yoki tanlang:",
                              reply_markup=InlineKeyboardMarkup(inline_keyboard=b))


# ------------------------------------------------------------------ balans va ball
@router.callback_query(Admin.filter(F.action == "balance"))
async def cb_balance(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminForm.balance_user)
    await show(call, "💰 <b>Balans o'zgartirish</b>\n\nFoydalanuvchi Telegram ID, #raqami yoki telefonini yozing:",
               kb.back_kb("main", "✖️ Bekor qilish"))


@router.message(AdminForm.balance_user, F.text)
async def msg_balance_user(message: Message, state: FSMContext) -> None:
    found = await db.list_users(message.text.strip(), limit=2)
    if len(found) != 1:
        await message.answer("⚠️ Topilmadi yoki bir nechta mos keldi. Aniqroq yozing (ID yoki #raqam):")
        return
    user = found[0]
    await state.update_data(target_id=user["id"])
    await state.set_state(AdminForm.balance_amount)
    await message.answer(
        f"👤 #{user['user_number']} · {h(user['full_name'])}\n💰 Balans: <b>{money(user['balance'])} so'm</b>\n\n"
        "Summani yozing (ayirish uchun minus bilan, masalan <code>-5000</code>):"
    )


@router.message(AdminForm.balance_amount, F.text)
async def msg_balance_amount(message: Message, state: FSMContext, bot: Bot) -> None:
    raw = message.text.replace(" ", "")
    if not re.fullmatch(r"[+-]?\d{1,10}", raw) or int(raw) == 0:
        await message.answer("⚠️ Butun son kiriting, masalan <code>50000</code> yoki <code>-5000</code>.")
        return
    delta = int(raw)
    data = await state.get_data()
    try:
        balance = await db.change_balance(data["target_id"], delta)
    except InsufficientBalance as exc:
        await message.answer(f"⚠️ Balansda faqat {money(exc.balance)} so'm bor.")
        return
    await state.clear()
    verb = "qo'shildi" if delta > 0 else "yechildi"
    await message.answer(f"✅ {money(abs(delta))} so'm {verb}. Yangi balans: <b>{money(balance)} so'm</b>",
                         reply_markup=kb.back_kb("main", "🏠 Menyu"))
    await workflows.safe_send(bot, data["target_id"],
                              f"💰 Hisobingizdan {money(abs(delta))} so'm {verb}.\nJoriy balans: <b>{money(balance)} so'm</b>"
                              if delta < 0 else
                              f"💰 Hisobingizga <b>{money(delta)} so'm</b> qo'shildi.\nJoriy balans: <b>{money(balance)} so'm</b>")


@router.callback_query(Admin.filter(F.action == "score"))
async def cb_score(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminForm.score)
    await show(call, "⭐️ <b>Ball qo'shish</b>\n\nHar qatorda: <code>+998901234567 - 17</code>\n"
                     "Bir nechta qator yuborish mumkin.", kb.back_kb("main", "✖️ Bekor qilish"))


@router.message(AdminForm.score, F.text)
async def msg_score(message: Message, state: FSMContext) -> None:
    results = []
    for line in message.text.splitlines():
        m = re.search(r"(\+?\d[\d\s]{8,16})\s*[-–—:]\s*(-?\d+)", line)
        if not m:
            continue
        updated = await db.add_score_by_phone(m.group(1), int(m.group(2)))
        results.append(f"{'✅' if updated else '❌'} {h(m.group(1).strip())} → {m.group(2)}")
    if not results:
        await message.answer("⚠️ Format: <code>+998901234567 - 17</code>")
        return
    await state.clear()
    await message.answer("\n".join(results), reply_markup=kb.back_kb("main", "🏠 Menyu"))


# ------------------------------------------------------------------ userbot
@router.callback_query(Admin.filter(F.action == "userbot"))
async def cb_userbot(call: CallbackQuery) -> None:
    status = "🟢 ulangan" if userbot.connected else "⚪️ ulanmagan"
    hint = "" if settings.userbot_configured else "\n\n⚠️ TELEGRAM_API_ID / TELEGRAM_API_HASH o'rnatilmagan."
    await show(call, f"🤖 <b>Userbot</b>: {status}\n\nUlash/almashtirish Web App admin panelida.{hint}",
               InlineKeyboardMarkup(inline_keyboard=[
                   [InlineKeyboardButton(text="🔄 Qayta ulash", callback_data=Admin(action="userbot_restart").pack())],
                   kb.back("main"),
               ]))


@router.callback_query(Admin.filter(F.action == "userbot_restart"))
async def cb_userbot_restart(call: CallbackQuery, bot: Bot) -> None:
    await userbot.start_from_db(bot)
    await alert(call, "🟢 Userbot ulandi" if userbot.connected else "⚠️ Faol sessiya yo'q yoki yaroqsiz")
