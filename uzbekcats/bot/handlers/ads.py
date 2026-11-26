"""E'lon joylash wizard'i (bot orqali)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections import defaultdict

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from ... import catalog, texts
from ...config import settings
from ...db import InsufficientBalance, db
from ...services import channel, workflows
from ...texts import fmt, money
from .. import keyboards as kb
from ..callbacks import Nav, Pick
from ..states import AdForm
from ..ui import alert, show

logger = logging.getLogger(__name__)
router = Router(name="ads")
router.message.filter(F.chat.type == "private")

_user_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
PHONE_RE = re.compile(r"^998\d{9}$")


def _cat_no(data: dict) -> int:
    return len(data.get("cats", [])) + 1


# ------------------------------------------------------------------ boshlash
async def start_ad_flow(target: Message | CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await show(target, texts.AD_TYPE, kb.ad_type())


@router.message(Command("reklama"))
async def cmd_reklama(message: Message, state: FSMContext, db_user: dict | None) -> None:
    if not db_user:
        await message.answer(texts.NEED_REGISTER)
        return
    await start_ad_flow(message, state)


@router.callback_query(Nav.filter(F.to == "ad"))
async def nav_ad(call: CallbackQuery, state: FSMContext, db_user: dict | None) -> None:
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    await start_ad_flow(call, state)


@router.callback_query(Pick.filter(F.field == "adtype"))
async def pick_ad_type(call: CallbackQuery, callback_data: Pick, state: FSMContext, db_user: dict | None) -> None:
    if not db_user:
        await alert(call, texts.NEED_REGISTER)
        return
    ad_type = "hadiya" if callback_data.value == "hadiya" else "sotish"
    await state.set_data({"ad_type": ad_type, "cats": [], "photos": []})
    await state.set_state(AdForm.cat_count)
    if ad_type == "sotish":
        prices = "\n".join(f"🐾 {n} ta mushuk — <b>{money(p)} so'm</b>" for n, p in catalog.BOT_PRICES.items())
        await show(call, fmt(texts.AD_PRICES, prices=prices, balance=money(db_user["balance"])), kb.cat_count())
    else:
        b = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"{n} ta", callback_data=Pick(field="count", value=str(n)).pack())
             for n in range(1, catalog.MAX_CATS + 1)],
            kb.back("ad"),
        ])
        await show(call, "🎁 <b>Hadiya e'loni — bepul!</b>\n\nNechta mushuk hadiya qilasiz?", b)


@router.callback_query(AdForm.cat_count, Pick.filter(F.field == "count"))
async def pick_count(call: CallbackQuery, callback_data: Pick, state: FSMContext, db_user: dict) -> None:
    count = max(1, min(catalog.MAX_CATS, int(callback_data.value)))
    data = await state.get_data()
    price = catalog.bot_price(count) if data.get("ad_type") == "sotish" else 0
    user = await db.get_user(call.from_user.id)
    if price > user["balance"]:
        await show(call, texts.AD_NOT_ENOUGH.format(price=money(price), balance=money(user["balance"]),
                                                    missing=money(price - user["balance"])),
                   kb.not_enough_money())
        return
    await state.update_data(cat_count=count, price_to_pay=price)
    await state.set_state(AdForm.media_type)
    await show(call, texts.AD_MEDIA_TYPE, kb.media_type())


@router.callback_query(AdForm.media_type, Pick.filter(F.field == "media"))
async def pick_media_type(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    media_type = "video" if callback_data.value == "video" else "photo"
    await state.update_data(media_type=media_type, photos=[])
    await state.set_state(AdForm.media)
    text = (texts.AD_SEND_VIDEO.format(sec=settings.max_video_seconds) if media_type == "video"
            else texts.AD_SEND_PHOTOS.format(max=settings.max_photos))
    await show(call, text, kb.back_kb("ad", "✖️ Bekor qilish"))


# ------------------------------------------------------------------ media
@router.message(AdForm.media, F.photo)
async def got_photo(message: Message, state: FSMContext) -> None:
    async with _user_locks[message.from_user.id]:
        data = await state.get_data()
        if data.get("media_type") != "photo":
            await message.answer(texts.AD_WRONG_MEDIA.format(kind="video"))
            return
        photos: list[str] = data.get("photos", [])
        if len(photos) >= settings.max_photos:
            if not message.media_group_id:
                await message.answer(f"ℹ️ Ko'pi bilan {settings.max_photos} ta rasm.", reply_markup=kb.media_continue())
            return
        photos.append(message.photo[-1].file_id)
        await state.update_data(photos=photos)
        await message.answer(texts.AD_PHOTO_OK.format(n=len(photos), max=settings.max_photos),
                             reply_markup=kb.media_continue())


@router.message(AdForm.media, F.video)
async def got_video(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    if data.get("media_type") != "video":
        await message.answer(texts.AD_WRONG_MEDIA.format(kind="rasm"))
        return
    if (message.video.duration or 0) > settings.max_video_seconds:
        await message.answer(texts.AD_VIDEO_LONG.format(sec=settings.max_video_seconds))
        return
    await state.update_data(photos=[message.video.file_id])
    await message.answer(texts.AD_VIDEO_OK, reply_markup=kb.media_continue())


@router.message(AdForm.media)
async def got_other_media(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await message.answer(texts.AD_WRONG_MEDIA.format(kind="video" if data.get("media_type") == "video" else "rasm"))


@router.callback_query(AdForm.media, Pick.filter(F.field == "media_done"))
async def media_done(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("photos"):
        await alert(call, "Avval kamida bitta rasm yoki video yuboring.")
        return
    await ask_breed(call, state, 0)


# ------------------------------------------------------------------ mushuk ma'lumotlari
async def ask_breed(target: Message | CallbackQuery, state: FSMContext, page: int) -> None:
    data = await state.get_data()
    await state.set_state(AdForm.breed)
    await show(target, texts.AD_BREED.format(i=_cat_no(data)), kb.breeds(page))


@router.callback_query(AdForm.breed, Pick.filter(F.field == "breed_page"))
async def breed_page(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await ask_breed(call, state, max(0, int(callback_data.value)))


@router.callback_query(AdForm.breed, Pick.filter(F.field == "breed_custom"))
async def breed_custom(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(AdForm.breed_custom)
    await show(call, texts.AD_BREED_CUSTOM.format(i=_cat_no(data)), kb.back_kb("ad", "✖️ Bekor qilish"))


@router.message(AdForm.breed_custom, F.text)
async def breed_custom_text(message: Message, state: FSMContext) -> None:
    breed = " ".join(message.text.split())[:40]
    if len(breed) < 2:
        await message.answer("⚠️ Zot nomini to'liqroq yozing.")
        return
    await state.update_data(cur_breed=breed)
    await ask_age(message, state)


@router.callback_query(AdForm.breed, Pick.filter(F.field == "breed"))
async def pick_breed(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await state.update_data(cur_breed=catalog.BREEDS[int(callback_data.value) % len(catalog.BREEDS)])
    await ask_age(call, state)


async def ask_age(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(AdForm.age)
    await show(target, texts.AD_AGE.format(i=_cat_no(data)), kb.options("age", catalog.AGES, columns=3))


@router.callback_query(AdForm.age, Pick.filter(F.field == "age"))
async def pick_age(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await state.update_data(cur_age=catalog.AGES[int(callback_data.value) % len(catalog.AGES)])
    data = await state.get_data()
    await state.set_state(AdForm.health)
    await show(call, texts.AD_HEALTH.format(i=_cat_no(data)), kb.options("health", catalog.HEALTH))


@router.callback_query(AdForm.health, Pick.filter(F.field == "health"))
async def pick_health(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await state.update_data(cur_health=catalog.HEALTH[int(callback_data.value) % len(catalog.HEALTH)])
    data = await state.get_data()
    await state.set_state(AdForm.gender)
    await show(call, texts.AD_GENDER.format(i=_cat_no(data)), kb.options("gender", catalog.GENDERS))


@router.callback_query(AdForm.gender, Pick.filter(F.field == "gender"))
async def pick_gender(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await state.update_data(cur_gender=catalog.GENDERS[int(callback_data.value) % len(catalog.GENDERS)])
    data = await state.get_data()
    await state.set_state(AdForm.breeding)
    await show(call, texts.AD_BREEDING.format(i=_cat_no(data)), kb.options("breeding", catalog.BREEDING, columns=1))


@router.callback_query(AdForm.breeding, Pick.filter(F.field == "breeding"))
async def pick_breeding(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    data = await state.get_data()
    cats = data.get("cats", [])
    cats.append({
        "breed": data.get("cur_breed"),
        "age": data.get("cur_age"),
        "health": data.get("cur_health"),
        "gender": data.get("cur_gender"),
        "sterilization": catalog.BREEDING[int(callback_data.value) % len(catalog.BREEDING)],
    })
    await state.update_data(cats=cats)
    if len(cats) < data.get("cat_count", 1):
        await ask_breed(call, state, 0)
        return
    await state.set_state(AdForm.region)
    await show(call, texts.AD_REGION, kb.options("region", catalog.REGIONS))


# ------------------------------------------------------------------ manzil, telefon, narx
@router.callback_query(AdForm.region, Pick.filter(F.field == "region"))
async def pick_region(call: CallbackQuery, callback_data: Pick, state: FSMContext, db_user: dict) -> None:
    await state.update_data(address=catalog.REGIONS[int(callback_data.value) % len(catalog.REGIONS)])
    await state.set_state(AdForm.phone)
    rows = []
    if db_user.get("phone"):
        rows.append([InlineKeyboardButton(text=f"📱 {db_user['phone']}",
                                          callback_data=Pick(field="phone_own", value="1").pack())])
    rows.append(kb.back("ad", "✖️ Bekor qilish"))
    await show(call, texts.AD_PHONE, InlineKeyboardMarkup(inline_keyboard=rows))


async def after_phone(target: Message | CallbackQuery, state: FSMContext, phone: str) -> None:
    await state.update_data(phone=phone)
    data = await state.get_data()
    if data.get("ad_type") == "hadiya":
        await state.update_data(price="0", currency="so'm")
        await send_preview(target, state)
        return
    await state.set_state(AdForm.currency)
    await show(target, texts.AD_CURRENCY, kb.options("currency", ["🇺🇿 So'm", "💵 Dollar ($)"]))


@router.callback_query(AdForm.phone, Pick.filter(F.field == "phone_own"))
async def phone_own(call: CallbackQuery, state: FSMContext, db_user: dict) -> None:
    await after_phone(call, state, db_user["phone"])


@router.message(AdForm.phone, F.text)
async def phone_text(message: Message, state: FSMContext) -> None:
    digits = re.sub(r"\D", "", message.text)
    if len(digits) == 9:
        digits = "998" + digits
    if not PHONE_RE.match(digits):
        await message.answer(texts.AD_PHONE_BAD)
        return
    await after_phone(message, state, f"+{digits}")


@router.message(AdForm.phone, F.contact)
async def phone_contact(message: Message, state: FSMContext) -> None:
    digits = re.sub(r"\D", "", message.contact.phone_number)
    await after_phone(message, state, f"+{digits}")


@router.callback_query(AdForm.currency, Pick.filter(F.field == "currency"))
async def pick_currency(call: CallbackQuery, callback_data: Pick, state: FSMContext) -> None:
    await state.update_data(currency=catalog.CURRENCIES[int(callback_data.value) % len(catalog.CURRENCIES)])
    await state.set_state(AdForm.price)
    await show(call, texts.AD_PRICE, kb.back_kb("ad", "✖️ Bekor qilish"))


@router.message(AdForm.price, F.text)
async def price_text(message: Message, state: FSMContext) -> None:
    digits = re.sub(r"[\s.,']", "", message.text)
    if not digits.isdigit() or not (0 < int(digits) < 10**12):
        await message.answer(texts.AD_PRICE_BAD)
        return
    await state.update_data(price=str(int(digits)))
    await send_preview(message, state)


# ------------------------------------------------------------------ ko'rib chiqish va tasdiqlash
def _draft(data: dict, user_id: int) -> dict:
    return {
        "id": 0,
        "user_id": user_id,
        "ad_type": data.get("ad_type", "sotish"),
        "tariff": "bot",
        "photos": data.get("photos", []),
        "media_type": data.get("media_type", "photo"),
        "cats_data": data.get("cats", []),
        "address": data.get("address"),
        "phone": data.get("phone"),
        "price": data.get("price", "0"),
        "currency": data.get("currency", "so'm"),
    }


async def send_preview(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    user_id = target.from_user.id
    user = await db.get_user(user_id)
    price = data.get("price_to_pay", 0)
    enough = user["balance"] >= price
    footer = "\n\n━━━━━━━━━━━━\n"
    if price:
        footer += f"💳 Balans: <b>{money(user['balance'])} so'm</b>\n💸 Yechiladi: <b>{money(price)} so'm</b>\n\n"
        footer += "Hammasi to'g'rimi?" if enough else "⚠️ <b>Balans yetarli emas</b> — avval hisobni to'ldiring."
    else:
        footer += "🎁 Hadiya e'loni bepul. Hammasi to'g'rimi?"
    caption = "👀 <b>Kanalda shunday ko'rinadi:</b>\n\n" + channel.build_caption(_draft(data, user_id)) + footer

    await state.set_state(AdForm.preview)
    message = target.message if isinstance(target, CallbackQuery) else target
    if isinstance(target, CallbackQuery):
        await target.answer()
    photos = data.get("photos", [])
    markup = kb.preview(enough)
    if len(caption) > 1024:
        caption = caption[:1000] + "…"
    if data.get("media_type") == "video" and photos:
        await message.answer_video(photos[0], caption=caption, reply_markup=markup)
    elif photos:
        await message.answer_photo(photos[0], caption=caption, reply_markup=markup)
    else:
        await message.answer(caption, reply_markup=markup)


@router.callback_query(AdForm.preview, Pick.filter(F.field == "confirm"))
async def confirm(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    async with _user_locks[call.from_user.id]:
        if await state.get_state() != AdForm.preview.state:
            await alert(call, "E'lon allaqachon yuborilgan.")
            return
        data = await state.get_data()
        draft = _draft(data, call.from_user.id)
        try:
            ad = await db.create_ad(
                user_id=call.from_user.id, ad_type=draft["ad_type"], tariff="bot",
                price_to_pay=data.get("price_to_pay", 0), photos=draft["photos"], cats_data=draft["cats_data"],
                media_type=draft["media_type"], address=draft["address"], phone=draft["phone"],
                price=draft["price"], currency=draft["currency"],
            )
        except InsufficientBalance as exc:
            await alert(call, f"Balans yetarli emas: {money(exc.balance)} / {money(exc.required)} so'm")
            return
        await state.clear()

    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await call.answer()
    await call.message.answer(texts.AD_SUBMITTED, reply_markup=kb.back_kb("main", "🏠 Asosiy menyu"))
    logger.info("Yangi e'lon #%s (user=%s, to'landi=%s)", ad["id"], ad["user_id"], ad["price_paid"])
    await workflows.notify_admin_new_ad(bot, ad)


@router.callback_query(AdForm.preview)
async def preview_other(call: CallbackQuery) -> None:
    await alert(call, "Tasdiqlang yoki bekor qiling.", show_alert=False)

