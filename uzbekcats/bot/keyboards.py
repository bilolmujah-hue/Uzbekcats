"""Barcha klaviaturalar."""

from __future__ import annotations

from urllib.parse import quote

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .. import catalog
from ..config import settings
from ..texts import money
from .callbacks import AdAction, Admin, Nav, PayAction, Pick


def _webapp(path: str = "") -> WebAppInfo:
    url = settings.webapp_url
    if path:
        url += ("&" if "?" in url else "?") + path
    return WebAppInfo(url=url)


def back(to: str = "main", text: str = "‹ Orqaga") -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=text, callback_data=Nav(to=to).pack())]


def back_kb(to: str = "main", text: str = "‹ Orqaga") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[back(to, text)])


def main_menu(is_admin: bool) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🌐 Bozorni ochish (Web App)", web_app=_webapp()))
    b.row(
        InlineKeyboardButton(text="📝 E'lon joylash", callback_data=Nav(to="ad").pack()),
        InlineKeyboardButton(text="📋 E'lonlarim", callback_data=Nav(to="myads").pack()),
    )
    b.row(
        InlineKeyboardButton(text="💳 Balans", callback_data=Nav(to="topup").pack()),
        InlineKeyboardButton(text="🏆 Konkurs", callback_data=Nav(to="konkurs").pack()),
    )
    b.row(
        InlineKeyboardButton(text="ℹ️ Yordam", callback_data=Nav(to="help").pack()),
        InlineKeyboardButton(text="📞 Aloqa", callback_data=Nav(to="about").pack()),
    )
    if is_admin:
        b.row(InlineKeyboardButton(text="🛡 Admin panel", callback_data=Admin(action="panel").pack()))
    return b.as_markup()


def phone_request() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="+998 90 123 45 67",
    )


def subscription(sotish_ok: bool, hadiya_ok: bool) -> InlineKeyboardMarkup:
    rows = []
    if not sotish_ok:
        rows.append([InlineKeyboardButton(text="📢 Sotish kanaliga obuna", url=settings.channel_sotish_link)])
    if not hadiya_ok:
        rows.append([InlineKeyboardButton(text="🎁 Hadiya kanaliga obuna", url=settings.channel_hadiya_link)])
    rows.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data=Nav(to="checksub").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# --------------------------------------------------------------------------
# E'lon wizard
# --------------------------------------------------------------------------
def ad_type() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Sotmoqchiman", callback_data=Pick(field="adtype", value="sotish").pack())],
        [InlineKeyboardButton(text="🎁 Hadiya qilmoqchiman (bepul)",
                              callback_data=Pick(field="adtype", value="hadiya").pack())],
        [InlineKeyboardButton(text="🌐 Web App orqali joylash", web_app=_webapp("page=create"))],
        back("main"),
    ])


def cat_count() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for n in range(1, catalog.MAX_CATS + 1):
        b.button(text=f"{n} ta · {money(catalog.bot_price(n))}", callback_data=Pick(field="count", value=str(n)))
    b.adjust(1)
    b.row(*back("ad"))
    return b.as_markup()


def not_enough_money() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Hisobni to'ldirish", callback_data=Nav(to="topup").pack())],
        back("ad"),
    ])


def media_type() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🖼 Rasm", callback_data=Pick(field="media", value="photo").pack()),
            InlineKeyboardButton(text="🎬 Video", callback_data=Pick(field="media", value="video").pack()),
        ],
        back("ad", "✖️ Bekor qilish"),
    ])


def media_continue() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Davom etish ›", callback_data=Pick(field="media_done", value="1").pack())],
    ])


def options(field: str, items: list[str], columns: int = 2, extra: list[list[InlineKeyboardButton]] | None = None,
            page: int | None = None, per_page: int = 12) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    start = 0
    end = len(items)
    if page is not None:
        start, end = page * per_page, min(len(items), (page + 1) * per_page)
    for idx in range(start, end):
        b.button(text=items[idx], callback_data=Pick(field=field, value=str(idx)))
    b.adjust(columns)
    if page is not None:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="‹ Oldingi", callback_data=Pick(field=f"{field}_page",
                                                                                 value=str(page - 1)).pack()))
        if end < len(items):
            nav.append(InlineKeyboardButton(text="Keyingi ›", callback_data=Pick(field=f"{field}_page",
                                                                                value=str(page + 1)).pack()))
        if nav:
            b.row(*nav)
    for row in extra or []:
        b.row(*row)
    b.row(InlineKeyboardButton(text="✖️ Bekor qilish", callback_data=Nav(to="ad").pack()))
    return b.as_markup()


def breeds(page: int = 0) -> InlineKeyboardMarkup:
    return options(
        "breed", catalog.BREEDS, columns=2, page=page,
        extra=[[InlineKeyboardButton(text="✏️ O'zim yozaman", callback_data=Pick(field="breed_custom",
                                                                                value="1").pack())]],
    )


def preview(enough: bool) -> InlineKeyboardMarkup:
    rows = []
    if enough:
        rows.append([InlineKeyboardButton(text="✅ Tasdiqlash va yuborish",
                                          callback_data=Pick(field="confirm", value="1").pack())])
    else:
        rows.append([InlineKeyboardButton(text="💳 Hisobni to'ldirish", callback_data=Nav(to="topup").pack())])
    rows.append([InlineKeyboardButton(text="✖️ Bekor qilish", callback_data=Nav(to="ad").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ad_owner(ad_id: int, ad_type_: str, post_url: str | None) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text="✅ Berib bo'ldim" if ad_type_ == "hadiya" else "✅ Sotildi",
        callback_data=AdAction(action="done", ad_id=ad_id).pack(),
    )]]
    if post_url:
        rows.append([InlineKeyboardButton(text="👁 E'lonni ko'rish", url=post_url)])
    rows.append([InlineKeyboardButton(text="🏠 Asosiy menyu", callback_data=Nav(to="main").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# --------------------------------------------------------------------------
# To'lov
# --------------------------------------------------------------------------
def topup_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Karta orqali (chek bilan)", callback_data=Nav(to="topup_card").pack())],
        [InlineKeyboardButton(text="🌐 Web App orqali", web_app=_webapp("page=topup"))],
        back("main"),
    ])


def topup_amounts() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for amount in (25_000, 50_000, 100_000, 200_000):
        b.button(text=f"{money(amount)} so'm", callback_data=Pick(field="topup", value=str(amount)))
    b.adjust(2)
    b.row(*back("topup", "✖️ Bekor qilish"))
    return b.as_markup()


# --------------------------------------------------------------------------
# Admin
# --------------------------------------------------------------------------
def admin_ad_review(ad_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=AdAction(action="approve", ad_id=ad_id).pack()),
            InlineKeyboardButton(text="❌ Rad etish", callback_data=AdAction(action="reject", ad_id=ad_id).pack()),
        ],
        [InlineKeyboardButton(text="✏️ Tahrirlash", callback_data=AdAction(action="edit", ad_id=ad_id).pack())],
    ])


def admin_payment_review(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Tasdiqlash",
                             callback_data=PayAction(action="approve", payment_id=payment_id).pack()),
        InlineKeyboardButton(text="❌ Rad etish",
                             callback_data=PayAction(action="reject", payment_id=payment_id).pack()),
    ]])


def admin_edit_fields(ad_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📍 Manzil", callback_data=Admin(action="edit", value=f"{ad_id}:address").pack()),
            InlineKeyboardButton(text="📞 Telefon", callback_data=Admin(action="edit", value=f"{ad_id}:phone").pack()),
        ],
        [InlineKeyboardButton(text="💵 Narx", callback_data=Admin(action="edit", value=f"{ad_id}:price").pack())],
        [InlineKeyboardButton(text="✖️ Yopish", callback_data=Admin(action="close").pack())],
    ])


def admin_panel(bot_enabled: bool, is_tech: bool) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🌐 To'liq admin panel (Web App)", web_app=_webapp("page=admin")))
    b.row(
        InlineKeyboardButton(text="⏳ Kutilayotgan e'lonlar", callback_data=Admin(action="pending_ads").pack()),
        InlineKeyboardButton(text="🧾 To'lovlar", callback_data=Admin(action="pending_pay").pack()),
    )
    b.row(
        InlineKeyboardButton(text="💰 Balans o'zgartirish", callback_data=Admin(action="balance").pack()),
        InlineKeyboardButton(text="⭐️ Ball qo'shish", callback_data=Admin(action="score").pack()),
    )
    b.row(InlineKeyboardButton(
        text="🔴 Botni o'chirish" if bot_enabled else "🟢 Botni yoqish",
        callback_data=Admin(action="toggle").pack(),
    ))
    if is_tech:
        b.row(InlineKeyboardButton(text="🤖 Userbot", callback_data=Admin(action="userbot").pack()))
    b.row(
        InlineKeyboardButton(text="🔄 Yangilash", callback_data=Admin(action="panel").pack()),
        *back("main", "🏠 Menyu"),
    )
    return b.as_markup()


def share(link: str, text: str) -> str:
    return f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"
