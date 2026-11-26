"""Asosiy menyu, yordam, konkurs, e'lonlarim va buyruqlar."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from ... import texts
from ...catalog import AD_STATUS_LABELS
from ...db import db
from ...services import workflows
from ...texts import fmt, h, money
from .. import keyboards as kb
from ..callbacks import AdAction, Nav
from ..ui import alert, send_main_menu, show

router = Router(name="menu")
router.message.filter(F.chat.type == "private")

STATUS_ICONS = {"pending": "⏳", "publishing": "⏳", "approved": "🟢", "rejected": "🔴", "sold": "✅",
                "expired": "⌛️", "cancelled": "⚪️"}


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, db_user: dict | None, is_admin: bool) -> None:
    await state.clear()
    await message.answer(texts.CANCELLED, reply_markup=ReplyKeyboardRemove())
    if db_user:
        await send_main_menu(message, message.from_user.id, is_admin)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP, reply_markup=kb.back_kb("main", "🏠 Asosiy menyu"))


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, db_user: dict | None, is_admin: bool) -> None:
    await state.clear()
    if not db_user:
        await message.answer(texts.NEED_REGISTER)
        return
    await send_main_menu(message, message.from_user.id, is_admin)


@router.callback_query(Nav.filter(F.to == "main"))
async def nav_main(call: CallbackQuery, state: FSMContext, db_user: dict | None, is_admin: bool) -> None:
    await state.clear()
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    await send_main_menu(call, call.from_user.id, is_admin)


@router.callback_query(Nav.filter(F.to == "help"))
async def nav_help(call: CallbackQuery) -> None:
    await show(call, texts.HELP, kb.back_kb())


@router.callback_query(Nav.filter(F.to == "about"))
async def nav_about(call: CallbackQuery) -> None:
    await show(call, fmt(texts.ABOUT), kb.back_kb())


# ---------------------------------------------------------------- Konkurs
async def konkurs_view(target: Message | CallbackQuery, bot: Bot, user: dict) -> None:
    me = await bot.me()
    link = f"https://t.me/{me.username}?start=REF{user['id']}"
    refs = await db.referral_count(user["id"])
    rank = await db.user_rank(user["id"])
    rank_line = f"📊 Reytingdagi o'rningiz: <b>{rank}</b>\n" if rank else ""
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Do'stlarga ulashish", url=kb.share(link, texts.SHARE_TEXT))],
        [InlineKeyboardButton(text="🏅 Reyting (Top 50)", callback_data=Nav(to="rating").pack())],
        kb.back("main"),
    ])
    await show(target, fmt(texts.KONKURS, score=user.get("score") or 0, refs=refs, rank=rank_line, link=link), markup)


@router.message(Command("konkurs"))
async def cmd_konkurs(message: Message, bot: Bot, db_user: dict | None) -> None:
    if not db_user:
        await message.answer(texts.NEED_REGISTER)
        return
    await konkurs_view(message, bot, db_user)


@router.callback_query(Nav.filter(F.to == "konkurs"))
async def nav_konkurs(call: CallbackQuery, bot: Bot, db_user: dict | None) -> None:
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    await konkurs_view(call, bot, db_user)


@router.callback_query(Nav.filter(F.to == "rating"))
async def nav_rating(call: CallbackQuery) -> None:
    top = await db.top_users(50)
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = ["🏅 <b>Reyting — Top 50</b>\n"]
    if not top:
        lines.append("Hozircha hech kim ball to'plamagan. Birinchi bo'ling! 🚀")
    for i, u in enumerate(top, 1):
        lines.append(f"{medals.get(i, f'{i}.')} {h(u['full_name'] or 'Foydalanuvchi')} — <b>{u['score']}</b>")
    await show(call, "\n".join(lines), kb.back_kb("konkurs"))


# ---------------------------------------------------------------- E'lonlarim
async def my_ads_view(target: Message | CallbackQuery, user_id: int) -> None:
    ads = await db.user_ads(user_id)
    if not ads:
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 E'lon joylash", callback_data=Nav(to="ad").pack())],
            kb.back("main"),
        ])
        await show(target, texts.NO_ADS, markup)
        return
    lines = [f"📋 <b>Mening e'lonlarim</b> ({len(ads)})\n"]
    rows = []
    for ad in ads[:15]:
        cats = ad.get("cats_data") or [{}]
        title = h(cats[0].get("breed") or "Mushuk")
        if len(cats) > 1:
            title += f" +{len(cats) - 1}"
        status = ad.get("status") or "pending"
        lines.append(
            f"{STATUS_ICONS.get(status, '•')} <b>#{ad['id']}</b> {title} · "
            f"{AD_STATUS_LABELS.get(status, status)} · {ad['created_at']:%d.%m.%Y}"
        )
        if status == "approved":
            label = "✅ #{} — berildi" if ad.get("ad_type") == "hadiya" else "✅ #{} — sotildi"
            rows.append([InlineKeyboardButton(text=label.format(ad["id"]),
                                              callback_data=AdAction(action="done", ad_id=ad["id"]).pack())])
        elif status == "pending":
            rows.append([InlineKeyboardButton(text=f"✖️ #{ad['id']} — bekor qilish",
                                              callback_data=AdAction(action="cancel", ad_id=ad["id"]).pack())])
    if len(ads) > 15:
        lines.append(f"\n… va yana {len(ads) - 15} ta. To'liq ro'yxat Web App'da.")
    rows.append(kb.back("main"))
    await show(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("elonlarim"))
async def cmd_my_ads(message: Message, db_user: dict | None) -> None:
    if not db_user:
        await message.answer(texts.NEED_REGISTER)
        return
    await my_ads_view(message, message.from_user.id)


@router.callback_query(Nav.filter(F.to == "myads"))
async def nav_my_ads(call: CallbackQuery, db_user: dict | None) -> None:
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    await my_ads_view(call, call.from_user.id)


@router.callback_query(AdAction.filter(F.action.in_({"done", "cancel"})))
async def on_owner_ad_action(call: CallbackQuery, callback_data: AdAction, bot: Bot) -> None:
    try:
        ad = await workflows.cancel_own_ad(bot, callback_data.ad_id, call.from_user.id)
    except workflows.WorkflowError as exc:
        await alert(call, f"⚠️ {exc}")
        return
    if ad["status"] == "cancelled":
        refund = f" {money(ad['price_paid'])} so'm qaytarildi." if (ad.get("price_paid") or 0) > 0 else ""
        await alert(call, f"E'lon bekor qilindi.{refund}")
    else:
        await alert(call, "🎉 Tabriklaymiz! E'lon yakunlandi.")
    if call.message and call.message.text and "Mening e'lonlarim" in call.message.text:
        await my_ads_view(call, call.from_user.id)
    else:
        try:
            await call.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass

