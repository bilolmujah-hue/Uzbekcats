"""Foydalanuvchi endpoint'lari (Telegram initData bilan)."""

from __future__ import annotations

import json
import logging
import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from .. import catalog
from ..config import settings
from ..db import InsufficientBalance, db
from ..services import workflows
from ..texts import money
from .auth import current_user
from .serializers import owner_ad, user_out
from .uploads import read_upload

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
PHONE_RE = re.compile(r"^\+998\d{9}$")


@router.get("/me")
async def me(user: dict = Depends(current_user)) -> dict:
    data = user_out(user)
    data.update({
        "is_admin": user["is_admin"],
        "referrals": await db.referral_count(user["id"]),
        "rank": await db.user_rank(user["id"]),
        "referral_link": f"{settings.bot_link}?start=REF{user['id']}",
    })
    return data


@router.get("/me/ads")
async def my_ads(user: dict = Depends(current_user)) -> list[dict]:
    return [owner_ad(ad) for ad in await db.user_ads(user["id"])]


@router.post("/me/ads/{ad_id}/finish")
async def finish_my_ad(ad_id: int, request: Request, user: dict = Depends(current_user)) -> dict:
    try:
        ad = await workflows.cancel_own_ad(request.app.state.bot, ad_id, user["id"])
    except workflows.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from None
    return owner_ad(ad)


def _clean(value: str, limit: int) -> str:
    return " ".join((value or "").split())[:limit]


@router.post("/ads")
async def create_ad(
    request: Request,
    ad_type: str = Form("sotish"),
    tariff: str = Form("web_and_channel"),
    cats: str = Form(...),
    address: str = Form(...),
    phone: str = Form(...),
    price: str = Form("0"),
    currency: str = Form("so'm"),
    media_type: str = Form("photo"),
    files: list[UploadFile] = File(...),
    user: dict = Depends(current_user),
) -> dict:
    # --- tekshiruvlar ---
    try:
        raw_cats = json.loads(cats)
        assert isinstance(raw_cats, list)
    except (ValueError, AssertionError):
        raise HTTPException(400, "Mushuk ma'lumotlari noto'g'ri") from None
    if not 1 <= len(raw_cats) <= catalog.MAX_CATS:
        raise HTTPException(400, f"1 tadan {catalog.MAX_CATS} tagacha mushuk")
    cats_data = []
    for cat in raw_cats:
        if not isinstance(cat, dict) or not cat.get("breed"):
            raise HTTPException(400, "Har bir mushuk uchun zotni tanlang")
        cats_data.append({key: _clean(str(cat.get(key) or ""), 40) for key in
                          ("breed", "age", "gender", "health", "sterilization")})

    ad_type = "hadiya" if ad_type == "hadiya" else "sotish"
    if ad_type == "hadiya":
        tariff, to_pay, price, currency = "bot", 0, "0", "so'm"
    else:
        to_pay = catalog.tariff_price(tariff, len(cats_data))
        if to_pay is None:
            raise HTTPException(400, "Tarif noto'g'ri tanlangan")
        price = re.sub(r"\D", "", price)
        if not price or int(price) <= 0:
            raise HTTPException(400, "Mushuk narxini kiriting")
        if currency not in catalog.CURRENCIES:
            currency = "so'm"

    address = _clean(address, 60)
    if address not in catalog.REGIONS:
        raise HTTPException(400, "Viloyatni ro'yxatdan tanlang")
    phone = "+" + re.sub(r"\D", "", phone)
    if not PHONE_RE.match(phone):
        raise HTTPException(400, "Telefon raqam formati: +998901234567")

    media_type = "video" if media_type == "video" else "photo"
    files = [f for f in files if f.filename]
    max_files = 1 if media_type == "video" else settings.max_photos
    if not 1 <= len(files) <= max_files:
        raise HTTPException(400, "1 ta video yuklang" if media_type == "video" else
                            f"1 tadan {settings.max_photos} tagacha rasm yuklang")
    if user["balance"] < to_pay:
        raise HTTPException(402, f"Balans yetarli emas: kerak {money(to_pay)} so'm, sizda {money(user['balance'])} so'm")

    # --- media saqlash (fayllar bazada — Railway diski vaqtinchalik) ---
    refs = []
    for upload in files:
        data, mime = await read_upload(upload, media_type)
        refs.append("m:" + await db.save_media(user["id"], media_type, mime, data))

    try:
        ad = await db.create_ad(
            user_id=user["id"], ad_type=ad_type, tariff=tariff, price_to_pay=to_pay, photos=refs,
            cats_data=cats_data, media_type=media_type, address=address, phone=phone,
            price=price, currency=currency,
        )
    except InsufficientBalance as exc:
        raise HTTPException(402, f"Balans yetarli emas: {money(exc.balance)} so'm") from None

    logger.info("Web App: yangi e'lon #%s (user=%s, to'landi=%s)", ad["id"], user["id"], to_pay)
    await workflows.notify_admin_new_ad(request.app.state.bot, ad)
    return {"ad": owner_ad(ad), "charged": to_pay, "balance": user["balance"] - to_pay}


# ------------------------------------------------------------------ to'lovlar
class TopupIn(BaseModel):
    amount: int = Field(..., gt=0)


@router.post("/topup")
async def create_topup(body: TopupIn, user: dict = Depends(current_user)) -> dict:
    if not settings.min_topup_amount <= body.amount <= settings.max_topup_amount:
        raise HTTPException(400, f"Summa {money(settings.min_topup_amount)} – {money(settings.max_topup_amount)} so'm")
    card = await db.active_card()
    if card is None:
        raise HTTPException(503, "To'lov kartasi hali sozlanmagan. Admin bilan bog'laning")
    payment = await db.create_payment(user["id"], body.amount, card, source="web")
    return {
        "payment_id": payment["id"],
        "amount": payment["amount"],
        "card_number": card["number"],
        "card_holder": card["holder"],
        "expires_at": payment["expires_at"].isoformat() + "Z",
        "minutes": settings.topup_timer_minutes,
    }


@router.get("/topup/{payment_id}")
async def topup_status(payment_id: int, user: dict = Depends(current_user)) -> dict:
    payment = await db.user_payment(payment_id, user["id"])
    if payment is None:
        raise HTTPException(404, "To'lov topilmadi")
    fresh = await db.get_user(user["id"])
    return {"id": payment["id"], "status": payment["status"], "amount": payment["amount"],
            "has_receipt": payment["has_receipt"], "balance": fresh["balance"]}


@router.post("/topup/{payment_id}/receipt")
async def upload_receipt(payment_id: int, request: Request, file: UploadFile = File(...),
                         user: dict = Depends(current_user)) -> dict:
    current = await db.user_payment(payment_id, user["id"])
    if current is None:
        raise HTTPException(404, "To'lov topilmadi")
    if current["status"] != "pending":
        raise HTTPException(400, "Bu to'lov allaqachon yopilgan")
    data, mime = await read_upload(file, "receipt")
    ref = "m:" + await db.save_media(user["id"], "receipt", mime, data)
    payment = await db.attach_receipt(payment_id, user["id"], ref)
    if payment is None:
        raise HTTPException(400, "Bu to'lov allaqachon yopilgan")
    await workflows.notify_admin_receipt(request.app.state.bot, payment)
    return {"status": "pending", "has_receipt": True}
