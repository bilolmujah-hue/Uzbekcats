"""API javoblari uchun ma'lumotlarni tozalash (ortiqcha va maxfiy maydonlarsiz)."""

from __future__ import annotations

from ..catalog import AD_STATUS_LABELS
from ..services import channel, media


def _iso(value):  # noqa: ANN001, ANN202
    return value.isoformat() + "Z" if value is not None and value.tzinfo is None else value


def initials(name: str | None) -> str:
    parts = [p for p in (name or "").replace("@", "").split() if p]
    if not parts:
        return "U"
    return (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper()


def public_ad(ad: dict) -> dict:
    username = ad.get("username") or ""
    if not username.startswith("@") or username == "Noma'lum":
        username = ""
    return {
        "id": ad["id"],
        "ad_type": ad.get("ad_type") or "sotish",
        "tariff": ad.get("tariff"),
        "photos": media.public_urls(ad.get("photos") or []),
        "media_type": ad.get("media_type") or "photo",
        "cats": ad.get("cats_data") or [],
        "address": ad.get("address"),
        "phone": ad.get("phone"),
        "price": ad.get("price") or "0",
        "currency": ad.get("currency") or "so'm",
        "cat_count": ad.get("cat_count") or 1,
        "status": ad.get("status"),
        "created_at": _iso(ad.get("created_at")),
        "expires_at": _iso(ad.get("expires_at")),
        "seller": {"name": ad.get("full_name") or "Sotuvchi", "username": username,
                   "initials": initials(ad.get("full_name"))},
    }


def owner_ad(ad: dict) -> dict:
    data = public_ad(ad)
    data.update({
        "status_label": AD_STATUS_LABELS.get(ad.get("status"), ad.get("status")),
        "reject_reason": ad.get("reject_reason"),
        "price_paid": ad.get("price_paid") or 0,
        "post_url": channel.post_url(ad),
    })
    return data


def admin_ad(ad: dict) -> dict:
    data = owner_ad(ad)
    data.update({"user_id": ad.get("user_id"), "user_number": ad.get("user_number"),
                 "full_name": ad.get("full_name"), "username": ad.get("username")})
    return data


def user_out(user: dict) -> dict:
    return {
        "id": user["id"],
        "user_number": user.get("user_number"),
        "full_name": user.get("full_name"),
        "username": user.get("username"),
        "phone": user.get("phone"),
        "balance": user.get("balance") or 0,
        "score": user.get("score") or 0,
        "spent": user.get("spent") or 0,
        "ad_count": user.get("ad_count") or 0,
        "is_banned": bool(user.get("is_banned")),
        "registered_at": _iso(user.get("registered_at")),
        "initials": initials(user.get("full_name")),
    }


def payment_out(p: dict) -> dict:
    return {
        "id": p["id"],
        "user_id": p.get("user_id"),
        "user_number": p.get("user_number"),
        "full_name": p.get("full_name"),
        "username": p.get("username"),
        "phone": p.get("phone"),
        "amount": p.get("amount") or 0,
        "card_last4": p.get("card_last4"),
        "status": p.get("status"),
        "source": p.get("source") or "bot",
        "has_receipt": bool(p.get("receipt_file_id")),
        "userbot_matched": bool(p.get("userbot_matched")),
        "reject_reason": p.get("reject_reason"),
        "created_at": _iso(p.get("created_at")),
        "expires_at": _iso(p.get("expires_at")),
    }
