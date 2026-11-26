"""CardXabarBot xabarlarini kuzatib, to'lovlarni avtomatik tasdiqlovchi userbot (Telethon)."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from aiogram import Bot
from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession

from .. import texts
from ..config import settings
from ..db import db
from ..texts import fmt, money
from .workflows import safe_send

logger = logging.getLogger(__name__)

LOGIN_TTL = timedelta(minutes=10)


class UserbotManager:
    def __init__(self) -> None:
        self.client: TelegramClient | None = None
        self.bot: Bot | None = None
        self._pending_logins: dict[str, dict] = {}

    @property
    def connected(self) -> bool:
        return bool(self.client and self.client.is_connected())

    def _new_client(self, session: str = "") -> TelegramClient:
        if not settings.userbot_configured:
            raise RuntimeError("TELEGRAM_API_ID va TELEGRAM_API_HASH o'rnatilmagan")
        return TelegramClient(StringSession(session), settings.telegram_api_id, settings.telegram_api_hash)

    async def start_from_db(self, bot: Bot) -> None:
        self.bot = bot
        if not settings.userbot_configured:
            logger.info("Userbot o'chiq (TELEGRAM_API_ID/HASH yo'q)")
            return
        session = await db.active_userbot_session()
        if session:
            await self.start(session["session_string"])

    async def start(self, session_string: str) -> bool:
        await self.stop()
        try:
            client = self._new_client(session_string)
            await client.connect()
            if not await client.is_user_authorized():
                logger.error("Userbot sessiyasi yaroqsiz — admin paneldan qayta ulang")
                await client.disconnect()
                return False
        except Exception:
            logger.exception("Userbot ishga tushmadi")
            return False

        pattern = re.compile(settings.card_transfer_regex, re.S)

        @client.on(events.NewMessage(chats=settings.userbot_target_bot))
        async def _on_card_message(event) -> None:  # noqa: ANN001
            match = pattern.search(event.message.message or "")
            if not match:
                return
            try:
                amount = int(re.sub(r"\D", "", match.group(1)))
                result = await db.match_userbot_payment(amount, match.group(2))
            except Exception:
                logger.exception("Userbot to'lovini qayta ishlashda xato")
                return
            if result and self.bot:
                logger.info("Userbot to'lovni tasdiqladi: %s", result)
                await safe_send(self.bot, result["user_id"], fmt(texts.TOPUP_PAID, amount=money(amount),
                                                                  balance=money(result["new_balance"])))

        self.client = client
        logger.info("Userbot ulandi")
        return True

    async def stop(self) -> None:
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:  # pragma: no cover
                pass
            self.client = None

    # --- Web admin orqali login ---
    def _cleanup(self) -> None:
        now = datetime.now()
        for phone, data in list(self._pending_logins.items()):
            if now - data["created"] > LOGIN_TTL:
                self._pending_logins.pop(phone, None)

    async def send_code(self, phone: str) -> None:
        self._cleanup()
        client = self._new_client()
        await client.connect()
        sent = await client.send_code_request(phone)
        old = self._pending_logins.pop(phone, None)
        if old:
            await old["client"].disconnect()
        self._pending_logins[phone] = {"client": client, "hash": sent.phone_code_hash, "created": datetime.now()}

    async def verify(self, phone: str, code: str, password: str | None) -> None:
        data = self._pending_logins.get(phone)
        if not data:
            raise ValueError("Avval kod so'rang (yoki 10 daqiqa o'tib ketdi)")
        client: TelegramClient = data["client"]
        try:
            await client.sign_in(phone=phone, code=code, phone_code_hash=data["hash"])
        except SessionPasswordNeededError:
            if not password:
                raise ValueError("Ikki bosqichli parol (2FA) kerak") from None
            await client.sign_in(password=password)
        session_string = client.session.save()
        await client.disconnect()
        self._pending_logins.pop(phone, None)
        await db.save_userbot_session(phone, session_string)
        await self.start(session_string)

    async def logout(self) -> None:
        await db.deactivate_userbots()
        await self.stop()
        for data in self._pending_logins.values():
            await data["client"].disconnect()
        self._pending_logins.clear()


userbot = UserbotManager()
