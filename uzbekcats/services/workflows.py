"""Bot va API uchun umumiy biznes jarayonlari.

Har bir amal bazada atomar bajariladi, keyin Telegram xabarnomalar yuboriladi.
Xabar yuborilmasa (foydalanuvchi botni bloklagan va h.k.) amal bekor qilinmaydi.
"""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from .. import texts
from ..bot import keyboards as kb
from ..config import settings
from ..db import db
from ..texts import fmt, h, money
from . import channel, media

logger = logging.getLogger(__name__)


class WorkflowError(Exception):
    """Foydalanuvchiga ko'rsatsa bo'ladigan xato."""


async def safe_send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    try:
        await bot.send_message(chat_id, text, disable_web_page_preview=True, **kwargs)
        return True
    except TelegramAPIError as exc:
        logger.info("Xabar yuborilmadi (chat=%s): %s", chat_id, exc)
        return False


# ------------------------------------------------------------------
# E'lonlar
# ------------------------------------------------------------------
def admin_ad_caption(ad: dict, user: dict | None, *, title: str = "🆕 YANGI E'LON") -> str:
    user = user or {}
    username = user.get("username") or ""
    who = f"#{user.get('user_number', '—')} · {h(user.get('full_name'))}"
    if username and username != "Noma'lum":
        who += f" ({h(username)})"
    tariff_names = {"bot": "Bot → kanal", "web_only": "Web App", "channel_only": "Kanal",
                    "web_and_channel": "Web + Kanal"}
    head = (
        f"<b>{title} #{ad['id']}</b>\n\n"
        f"👤 {who}\n"
        f"🆔 <code>{ad['user_id']}</code>\n"
        f"📋 Turi: <b>{'Hadiya' if ad.get('ad_type') == 'hadiya' else 'Sotish'}</b> · "
        f"{tariff_names.get(ad.get('tariff') or 'bot', ad.get('tariff'))}\n"
        f"💳 To'landi: <b>{money(ad.get('price_paid'))} so'm</b>\n"
        "━━━━━━━━━━━━\n"
    )
    return head + channel.build_caption(ad).split("\n\n👤")[0]


async def notify_admin_new_ad(bot: Bot, ad: dict, chat_id: int | None = None) -> None:
    chat_id = chat_id or settings.tech_admin_id
    user = await db.get_user(ad["user_id"])
    caption = admin_ad_caption(ad, user)
    try:
        await channel.send_ad(bot, chat_id, ad, caption, kb.admin_ad_review(ad["id"]))
    except Exception:
        logger.exception("Adminga yangi e'lon yuborilmadi (ad=%s)", ad["id"])
        await safe_send(bot, chat_id, caption, reply_markup=kb.admin_ad_review(ad["id"]))


async def approve_ad(bot: Bot, ad_id: int) -> dict:
    ad = await db.claim_ad_for_publishing(ad_id)
    if ad is None:
        existing = await db.get_ad(ad_id)
        if existing is None:
            raise WorkflowError("E'lon topilmadi")
        raise WorkflowError(f"E'lon allaqachon ko'rib chiqilgan ({existing['status']})")

    message_id = None
    if channel.needs_channel(ad):
        try:
            message_id = await channel.publish(bot, ad)
        except Exception as exc:
            await db.revert_publishing(ad_id)
            logger.exception("Kanalga joylashda xato (ad=%s)", ad_id)
            raise WorkflowError(f"Kanalga joylab bo'lmadi: {exc}") from exc
    await db.finish_publishing(ad_id, message_id)
    ad["status"] = "approved"
    ad["channel_message_id"] = message_id

    action = "berib bo'lingach" if ad.get("ad_type") == "hadiya" else "sotilgach"
    await safe_send(bot, ad["user_id"], fmt(texts.AD_APPROVED, action=action),
                    reply_markup=kb.ad_owner(ad_id, ad.get("ad_type"), channel.post_url(ad)))
    return ad


async def reject_ad(bot: Bot, ad_id: int, reason: str) -> dict:
    reason = (reason or "Sabab ko'rsatilmagan").strip()[:500]
    ad = await db.reject_ad(ad_id, reason, refund=True)
    if ad is None:
        raise WorkflowError("E'lon topilmadi yoki allaqachon ko'rib chiqilgan")
    message = fmt(texts.AD_REJECTED, reason=h(reason))
    if (ad.get("price_paid") or 0) > 0:
        message += fmt(texts.AD_REFUNDED, amount=money(ad["price_paid"]))
    await safe_send(bot, ad["user_id"], message)
    return ad


async def cancel_own_ad(bot: Bot, ad_id: int, user_id: int) -> dict:
    """Foydalanuvchi o'zi: kutilayotgan e'lonni bekor qilish (pul qaytadi) yoki faolini yopish."""
    ad = await db.get_ad(ad_id)
    if ad is None or ad["user_id"] != user_id:
        raise WorkflowError("E'lon topilmadi")
    if ad["status"] == "pending":
        result = await db.reject_ad(ad_id, "Foydalanuvchi bekor qildi", refund=True, status="cancelled")
        if result is None:
            raise WorkflowError("E'lon holati o'zgargan, sahifani yangilang")
        return result
    return await close_ad(bot, ad_id, user_id)


async def close_ad(bot: Bot, ad_id: int, user_id: int | None) -> dict:
    ad = await db.close_ad(ad_id, user_id)
    if ad is None:
        raise WorkflowError("Faqat faol e'lonni yopish mumkin")
    await channel.mark_closed(bot, ad)
    return ad


# ------------------------------------------------------------------
# To'lovlar
# ------------------------------------------------------------------
def admin_payment_caption(payment: dict, user: dict | None) -> str:
    user = user or {}
    return (
        f"🧾 <b>YANGI TO'LOV CHEKI #{payment['id']}</b>\n\n"
        f"👤 #{user.get('user_number', '—')} · {h(user.get('full_name'))} ({h(user.get('username') or '—')})\n"
        f"🆔 <code>{payment['user_id']}</code>\n"
        f"📞 {h(user.get('phone'))}\n"
        f"💰 Summa: <b>{money(payment['amount'])} so'm</b>\n"
        f"💳 Karta: ****{h(payment.get('card_last4'))}\n"
        f"🌐 Manba: {'Web App' if payment.get('source') == 'web' else 'Bot'}"
    )


async def notify_admin_receipt(bot: Bot, payment: dict, chat_id: int | None = None) -> None:
    chat_id = chat_id or settings.tech_admin_id
    user = await db.get_user(payment["user_id"])
    caption = admin_payment_caption(payment, user)
    markup = kb.admin_payment_review(payment["id"])
    ref = payment.get("receipt_file_id") or ""
    try:
        file = await media.as_input(ref) if ref else None
        if file is None:
            sent = await bot.send_message(chat_id, caption, reply_markup=markup)
        else:
            mime = ""
            if media.is_db_media(ref):
                row = await db.get_media(ref[2:])
                mime = (row or {}).get("mime", "")
            if mime == "application/pdf":
                sent = await bot.send_document(chat_id, document=file, caption=caption,
                                               reply_markup=markup)
            else:
                sent = await bot.send_photo(chat_id, photo=file, caption=caption, reply_markup=markup)
            await media.remember_file_id(ref, sent)
        await db.set_payment_admin_message(payment["id"], sent.message_id)
    except Exception:
        logger.exception("Adminga chek yuborilmadi (payment=%s)", payment["id"])
        await safe_send(bot, chat_id, caption, reply_markup=markup)


async def approve_payment(bot: Bot, payment_id: int, admin_id: int | None) -> dict:
    payment = await db.approve_payment(payment_id, admin_id)
    if payment is None:
        raise WorkflowError("To'lov topilmadi yoki allaqachon ko'rib chiqilgan")
    await safe_send(bot, payment["user_id"], fmt(texts.TOPUP_PAID, amount=money(payment["amount"]),
                                                   balance=money(payment["new_balance"])))
    return payment


async def reject_payment(bot: Bot, payment_id: int, admin_id: int | None, reason: str | None) -> dict:
    reason = (reason or "Chek tasdiqlanmadi").strip()[:300]
    payment = await db.reject_payment(payment_id, admin_id, reason)
    if payment is None:
        raise WorkflowError("To'lov topilmadi yoki allaqachon ko'rib chiqilgan")
    await safe_send(bot, payment["user_id"], fmt(texts.TOPUP_REJECTED, reason=h(reason)))
    return payment
