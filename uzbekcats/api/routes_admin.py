"""Admin endpoint'lari."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from ..bot.middlewares import bot_enabled_cache
from ..config import settings
from ..db import InsufficientBalance, db
from ..services import channel, media, workflows
from ..services.userbot import userbot
from ..texts import money
from .auth import admin_user
from .routes_public import download_telegram_file
from .serializers import admin_ad, owner_ad, payment_out, user_out

router = APIRouter(prefix="/api/admin", dependencies=[Depends(admin_user)])

AD_STATUSES = {"pending", "approved", "rejected", "sold", "expired", "cancelled", "publishing"}
PAY_STATUSES = {"pending", "paid", "cancelled", "expired"}


def _bot(request: Request):  # noqa: ANN202
    return request.app.state.bot


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AdEditIn(BaseModel):
    address: str | None = Field(default=None, max_length=60)
    phone: str | None = Field(default=None, max_length=20)
    price: str | None = Field(default=None, max_length=15)
    currency: str | None = Field(default=None, max_length=5)


class BalanceIn(BaseModel):
    delta: int = Field(..., ne=0, ge=-100_000_000, le=100_000_000)


class BanIn(BaseModel):
    banned: bool


class ScoreIn(BaseModel):
    phone: str = Field(..., min_length=9, max_length=20)
    score: int = Field(..., ge=-10_000, le=10_000)


class CardIn(BaseModel):
    number: str
    holder: str = Field(..., min_length=2, max_length=60)

    @field_validator("number")
    @classmethod
    def digits(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) != 16:
            raise ValueError("Karta raqami 16 ta raqamdan iborat bo'lishi kerak")
        return digits


class SettingsIn(BaseModel):
    ad_duration_days: int | None = Field(default=None, ge=1, le=365)
    bot_enabled: bool | None = None


class PhoneIn(BaseModel):
    phone: str = Field(..., min_length=9, max_length=20)


class CodeIn(BaseModel):
    phone: str = Field(..., min_length=9, max_length=20)
    code: str = Field(..., min_length=3, max_length=10)
    password: str | None = None


# ------------------------------------------------------------------ statistika
@router.get("/stats")
async def stats() -> dict:
    data = await db.statistics()
    data.update({"bot_enabled": await db.is_bot_enabled(), "userbot": userbot.connected})
    return data


# ------------------------------------------------------------------ e'lonlar
@router.get("/ads")
async def ads(status: str | None = None, limit: int = 100) -> list[dict]:
    if status and status not in AD_STATUSES:
        raise HTTPException(400, "Noto'g'ri holat")
    return [admin_ad(a) for a in await db.list_ads(status, max(1, min(300, limit)))]


@router.post("/ads/{ad_id}/approve")
async def approve(ad_id: int, request: Request) -> dict:
    try:
        return owner_ad(await workflows.approve_ad(_bot(request), ad_id))
    except workflows.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/ads/{ad_id}/reject")
async def reject(ad_id: int, body: ReasonIn, request: Request) -> dict:
    try:
        return owner_ad(await workflows.reject_ad(_bot(request), ad_id, body.reason or ""))
    except workflows.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/ads/{ad_id}/close")
async def close(ad_id: int, request: Request) -> dict:
    try:
        return owner_ad(await workflows.close_ad(_bot(request), ad_id, None))
    except workflows.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from None


@router.patch("/ads/{ad_id}")
async def edit(ad_id: int, body: AdEditIn) -> dict:
    fields = body.model_dump(exclude_none=True)
    if "price" in fields:
        fields["price"] = re.sub(r"\D", "", fields["price"]) or "0"
    ad = await db.update_ad_fields(ad_id, **fields)
    if ad is None:
        raise HTTPException(404, "E'lon topilmadi")
    return admin_ad(ad)


@router.delete("/ads/{ad_id}")
async def delete(ad_id: int, request: Request) -> dict:
    ad = await db.get_ad(ad_id)
    if ad is None:
        raise HTTPException(404, "E'lon topilmadi")
    if ad["status"] == "pending" and (ad.get("price_paid") or 0) > 0:
        raise HTTPException(400, "Avval rad eting — shunda to'lov foydalanuvchiga qaytadi")
    await channel.delete_post(_bot(request), ad)
    await db.delete_ad(ad_id)
    return {"deleted": ad_id}


# ------------------------------------------------------------------ to'lovlar
@router.get("/payments")
async def payments(status: str | None = None, limit: int = 100) -> list[dict]:
    if status and status not in PAY_STATUSES:
        raise HTTPException(400, "Noto'g'ri holat")
    return [payment_out(p) for p in await db.list_payments(status, max(1, min(300, limit)))]


@router.get("/payments/{payment_id}/receipt")
async def receipt(payment_id: int, request: Request) -> Response:
    payment = await db.get_payment(payment_id)
    ref = (payment or {}).get("receipt_file_id")
    if not ref:
        raise HTTPException(404, "Chek yuklanmagan")
    if media.is_db_media(ref):
        item = await db.get_media(ref[2:])
        if item is None:
            raise HTTPException(404, "Chek topilmadi")
        return Response(bytes(item["data"]), media_type=item["mime"], headers={"Cache-Control": "private, max-age=3600"})
    data, mime = await download_telegram_file(request, ref)
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/payments/{payment_id}/approve")
async def approve_payment(payment_id: int, request: Request, admin: dict = Depends(admin_user)) -> dict:
    try:
        payment = await workflows.approve_payment(_bot(request), payment_id, admin["id"])
    except workflows.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"id": payment_id, "status": "paid", "new_balance": payment["new_balance"]}


@router.post("/payments/{payment_id}/reject")
async def reject_payment(payment_id: int, body: ReasonIn, request: Request,
                         admin: dict = Depends(admin_user)) -> dict:
    try:
        await workflows.reject_payment(_bot(request), payment_id, admin["id"], body.reason)
    except workflows.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"id": payment_id, "status": "cancelled"}


# ------------------------------------------------------------------ foydalanuvchilar
@router.get("/users")
async def users(q: str = "", offset: int = 0, limit: int = 50) -> list[dict]:
    return [user_out(u) for u in await db.list_users(q[:60], max(1, min(100, limit)), max(0, offset))]


@router.get("/users/{user_id}")
async def user_detail(user_id: int) -> dict:
    info = await db.user_full_info(user_id)
    if info is None:
        raise HTTPException(404, "Foydalanuvchi topilmadi")
    return {
        "user": user_out(info["user"]),
        "ads": [admin_ad(a) for a in info["ads"][:30]],
        "referrals": info["referrals_count"],
        "paid_total": info["paid_total"],
        "referrer": info["referrer"],
    }


@router.post("/users/{user_id}/ban")
async def ban(user_id: int, body: BanIn) -> dict:
    if not await db.set_banned(user_id, body.banned):
        raise HTTPException(404, "Foydalanuvchi topilmadi")
    return {"id": user_id, "is_banned": body.banned}


@router.post("/users/{user_id}/balance")
async def balance(user_id: int, body: BalanceIn, request: Request) -> dict:
    try:
        new_balance = await db.change_balance(user_id, body.delta)
    except LookupError:
        raise HTTPException(404, "Foydalanuvchi topilmadi") from None
    except InsufficientBalance as exc:
        raise HTTPException(400, f"Balansda faqat {money(exc.balance)} so'm bor") from None
    verb = "qo'shildi" if body.delta > 0 else "yechildi"
    await workflows.safe_send(_bot(request), user_id,
                              f"💰 {money(abs(body.delta))} so'm {verb}.\nJoriy balans: <b>{money(new_balance)} so'm</b>")
    return {"id": user_id, "balance": new_balance}


@router.post("/score")
async def score(body: ScoreIn) -> dict:
    updated = await db.add_score_by_phone(body.phone, body.score)
    if not updated:
        raise HTTPException(404, "Bu raqamli foydalanuvchi topilmadi")
    return {"updated": updated}


# ------------------------------------------------------------------ kartalar
@router.get("/cards")
async def cards() -> list[dict]:
    return await db.list_cards()


@router.post("/cards")
async def add_card(body: CardIn) -> dict:
    return await db.add_card(body.number, " ".join(body.holder.split()).upper())


@router.post("/cards/{card_id}/activate")
async def activate_card(card_id: int) -> dict:
    if not await db.activate_card(card_id):
        raise HTTPException(404, "Karta topilmadi")
    return {"id": card_id, "is_active": True}


@router.delete("/cards/{card_id}")
async def delete_card(card_id: int) -> dict:
    if not await db.delete_card(card_id):
        raise HTTPException(404, "Karta topilmadi")
    return {"deleted": card_id}


# ------------------------------------------------------------------ sozlamalar
@router.get("/settings")
async def get_settings() -> dict:
    return {"ad_duration_days": await db.ad_duration_days(), "bot_enabled": await db.is_bot_enabled()}


@router.post("/settings")
async def save_settings(body: SettingsIn) -> dict:
    if body.ad_duration_days is not None:
        await db.set_setting("ad_duration_days", str(body.ad_duration_days))
    if body.bot_enabled is not None:
        await db.set_setting("bot_enabled", "1" if body.bot_enabled else "0")
        bot_enabled_cache.invalidate()
    return await get_settings()


# ------------------------------------------------------------------ userbot
@router.get("/userbot")
async def userbot_status() -> dict:
    return {"connected": userbot.connected, "configured": settings.userbot_configured,
            "sessions": await db.list_userbot_sessions()}


@router.post("/userbot/send-code")
async def userbot_send_code(body: PhoneIn) -> dict:
    try:
        await userbot.send_code("+" + re.sub(r"\D", "", body.phone))
    except Exception as exc:  # Telethon turli xatolar beradi
        raise HTTPException(400, f"Kod yuborilmadi: {str(exc)[:150]}") from None
    return {"sent": True}


@router.post("/userbot/verify")
async def userbot_verify(body: CodeIn) -> dict:
    try:
        await userbot.verify("+" + re.sub(r"\D", "", body.phone), body.code.strip(), body.password)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception as exc:
        raise HTTPException(400, f"Tasdiqlanmadi: {str(exc)[:150]}") from None
    return {"connected": userbot.connected}


@router.post("/userbot/logout")
async def userbot_logout() -> dict:
    await userbot.logout()
    return {"connected": False}
