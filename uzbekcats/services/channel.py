"""E'lonlarni Telegram kanallarga joylash va yopish (bot va API uchun umumiy)."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)

from ..catalog import CHANNEL_TARIFFS
from ..config import settings
from ..texts import h, money
from . import media

logger = logging.getLogger(__name__)


def channel_for(ad: dict) -> tuple[int, str]:
    if ad.get("ad_type") == "hadiya":
        return settings.channel_hadiya_id, settings.channel_hadiya_username
    return settings.channel_sotish_id, settings.channel_sotish_username


def post_url(ad: dict) -> str | None:
    if not ad.get("channel_message_id"):
        return None
    _, username = channel_for(ad)
    return f"https://t.me/{username}/{ad['channel_message_id']}"


def needs_channel(ad: dict) -> bool:
    return (ad.get("tariff") or "bot") in CHANNEL_TARIFFS


def _cats_block(ad: dict) -> str:
    lines = []
    cats = ad.get("cats_data") or []
    many = len(cats) > 1
    for i, cat in enumerate(cats, 1):
        title = f"🐱 <b>{i}-mushuk · {h(cat.get('breed'))}</b>" if many else f"🐱 <b>{h(cat.get('breed'))}</b>"
        details = " · ".join(
            h(cat[key]) for key in ("age", "gender", "health", "sterilization") if cat.get(key)
        )
        lines.append(f"{title}\n{details}" if details else title)
    return "\n\n".join(lines) or "🐱 <b>Mushuk</b>"


def build_caption(ad: dict, *, closed: bool = False) -> str:
    is_gift = ad.get("ad_type") == "hadiya"
    if closed:
        tag = "#BERILDI 🎁" if is_gift else "#SOTILDI ✅"
    else:
        tag = "#HADIYA 🎁" if is_gift else "#SOTILADI 💰"
    parts = [f"<b>{tag}</b>", _cats_block(ad), f"📍 <b>Manzil:</b> {h(ad.get('address'))}"]
    if not is_gift:
        price = ad.get("price") or "0"
        price_text = money(price) if str(price).isdigit() else h(price)
        currency = h(ad.get("currency") or "so'm")
        parts.append(f"💵 <b>Narxi:</b> {price_text} {currency}")
    if closed:
        parts.append("📞 <i>Aloqa yopilgan — e'lon yakunlandi</i>")
    else:
        parts.append(f"📞 <b>Tel:</b> {h(ad.get('phone'))}")
    footer = (
        f'👤 <a href="https://t.me/{settings.main_admin_username}">Admin</a> · '
        f'📢 <a href="{settings.bot_link}?start=reklama">Reklama berish</a>\n'
        f'<a href="{settings.youtube_link}">YouTube</a> · <a href="{settings.instagram_link}">Instagram</a> · '
        f'<a href="{settings.channel_sotish_link}">Telegram</a>'
    )
    return "\n\n".join([parts[0], parts[1], "\n".join(parts[2:]), footer])


def _post_keyboard(ad: dict) -> InlineKeyboardMarkup:
    if ad.get("ad_type") == "hadiya":
        other = InlineKeyboardButton(text="💰 Sotish kanali", url=settings.channel_sotish_link)
    else:
        other = InlineKeyboardButton(text="🎁 Hadiya kanali", url=settings.channel_hadiya_link)
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 E'lon berish", url=f"{settings.bot_link}?start=reklama"), other],
    ])


async def send_ad(bot: Bot, chat_id: int, ad: dict, caption: str,
                  reply_markup: InlineKeyboardMarkup | None = None) -> Message:
    """E'lonni istalgan chatga yuborish (kanal yoki admin). Birinchi xabarni qaytaradi."""
    refs: list[str] = ad.get("photos") or []
    is_video = ad.get("media_type") == "video"

    if not refs:
        return await bot.send_message(chat_id, caption, reply_markup=reply_markup,
                                      disable_web_page_preview=True)

    if is_video:
        sent = await bot.send_video(chat_id, video=await media.as_input(refs[0], video=True), caption=caption,
                                    reply_markup=reply_markup, supports_streaming=True)
        await media.remember_file_id(refs[0], sent)
        return sent

    if len(refs) == 1:
        sent = await bot.send_photo(chat_id, photo=await media.as_input(refs[0]), caption=caption,
                                    reply_markup=reply_markup)
        await media.remember_file_id(refs[0], sent)
        return sent

    group = []
    for i, ref in enumerate(refs[:10]):
        group.append(InputMediaPhoto(media=await media.as_input(ref), caption=caption if i == 0 else None))
    messages = await bot.send_media_group(chat_id, media=group)
    for ref, msg in zip(refs, messages, strict=False):
        await media.remember_file_id(ref, msg)
    if reply_markup is not None:
        # Albomga tugma biriktirib bo'lmaydi — tugmalarni alohida xabar qilib yuboramiz
        await bot.send_message(chat_id, "👆 E'lon bo'yicha amal tanlang:", reply_markup=reply_markup,
                               reply_to_message_id=messages[0].message_id)
    return messages[0]


async def publish(bot: Bot, ad: dict) -> int:
    chat_id, _ = channel_for(ad)
    keyboard = None if len(ad.get("photos") or []) > 1 and ad.get("media_type") != "video" else _post_keyboard(ad)
    message = await send_ad(bot, chat_id, ad, build_caption(ad), keyboard)
    logger.info("E'lon #%s kanalga joylandi (chat=%s, msg=%s)", ad["id"], chat_id, message.message_id)
    return message.message_id


async def mark_closed(bot: Bot, ad: dict) -> None:
    """Kanal postini 'Sotildi/Berildi' ga o'zgartirish (telefon raqam yashiriladi)."""
    if not ad.get("channel_message_id"):
        return
    chat_id, _ = channel_for(ad)
    caption = build_caption(ad, closed=True)
    try:
        if ad.get("photos"):
            await bot.edit_message_caption(chat_id=chat_id, message_id=ad["channel_message_id"], caption=caption)
        else:
            await bot.edit_message_text(caption, chat_id=chat_id, message_id=ad["channel_message_id"],
                                        disable_web_page_preview=True)
    except TelegramBadRequest as exc:
        logger.warning("Kanal postini yangilab bo'lmadi (ad=%s): %s", ad["id"], exc)


async def delete_post(bot: Bot, ad: dict) -> None:
    if not ad.get("channel_message_id"):
        return
    chat_id, _ = channel_for(ad)
    try:
        await bot.delete_message(chat_id, ad["channel_message_id"])
    except TelegramBadRequest as exc:
        logger.warning("Kanal postini o'chirib bo'lmadi (ad=%s): %s", ad["id"], exc)

