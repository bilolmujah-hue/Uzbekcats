"""Inline tugmalar uchun tiplangan callback ma'lumotlari."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class Nav(CallbackData, prefix="nav"):
    """Menyu bo'limlari: main, ad, topup, myads, konkurs, rating, about, help, admin..."""

    to: str


class Pick(CallbackData, prefix="pk"):
    """E'lon wizard'idagi tanlovlar: field = adtype/count/media/breed/age/...; value = indeks yoki kalit."""

    field: str
    value: str


class AdAction(CallbackData, prefix="ad"):
    """approve / reject / edit / done / view"""

    action: str
    ad_id: int


class PayAction(CallbackData, prefix="pay"):
    """approve / reject"""

    action: str
    payment_id: int


class Admin(CallbackData, prefix="adm"):
    action: str
    value: str = ""
