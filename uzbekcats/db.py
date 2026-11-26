"""PostgreSQL qatlami (asyncpg + connection pool).

Qoidalar:
* Barcha so'rovlar parametrli ($1, $2 ...) — SQL injection mumkin emas.
* Migratsiyalar faqat qo'shimcha: CREATE ... IF NOT EXISTS / ADD COLUMN IF NOT EXISTS.
  Hech qanday jadval yoki ustun o'chirilmaydi.
* Pul bilan bog'liq amallar bitta tranzaksiyada va qator qulfi (FOR UPDATE) bilan bajariladi.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from .catalog import BREED_RENAMES
from .config import settings

logger = logging.getLogger(__name__)

MIGRATION_LOCK_ID = 987654321


def utcnow() -> datetime:
    """Bazadagi TIMESTAMP (timezone'siz) ustunlar uchun UTC vaqt."""
    return datetime.now(UTC).replace(tzinfo=None)


class InsufficientBalance(Exception):
    def __init__(self, balance: int, required: int):
        super().__init__("Balansda mablag' yetarli emas")
        self.balance = balance
        self.required = required


# ==============================================================================
# SXEMA
# ==============================================================================

SCHEMA_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id BIGINT PRIMARY KEY,
        user_number SERIAL UNIQUE,
        username TEXT,
        full_name TEXT,
        phone TEXT UNIQUE,
        balance BIGINT DEFAULT 0,
        score INT DEFAULT 0,
        spent BIGINT DEFAULT 0,
        ad_count INT DEFAULT 0,
        warn_count INT DEFAULT 0,
        mute_until TIMESTAMP,
        is_banned BOOLEAN DEFAULT FALSE,
        is_admin BOOLEAN DEFAULT FALSE,
        referred_by BIGINT,
        registered_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ads (
        id SERIAL PRIMARY KEY,
        user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
        ad_type TEXT NOT NULL DEFAULT 'sotish',
        tariff TEXT,
        photos JSONB DEFAULT '[]'::jsonb,
        cats_data JSONB DEFAULT '[]'::jsonb,
        media_type TEXT DEFAULT 'photo',
        breed TEXT,
        age TEXT,
        gender TEXT,
        health TEXT,
        sterilization TEXT,
        address TEXT,
        phone TEXT,
        price TEXT DEFAULT '0',
        currency TEXT DEFAULT 'so''m',
        ad_number INT,
        cat_count INT DEFAULT 1,
        price_paid BIGINT DEFAULT 0,
        status TEXT DEFAULT 'pending',
        reject_reason TEXT,
        channel_message_id BIGINT,
        created_at TIMESTAMP DEFAULT NOW(),
        expires_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS payments (
        id SERIAL PRIMARY KEY,
        user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
        amount BIGINT NOT NULL,
        card_id INT,
        card_last4 TEXT,
        receipt_file_id TEXT,
        status TEXT DEFAULT 'pending',
        userbot_matched BOOLEAN DEFAULT FALSE,
        admin_message_id BIGINT,
        created_at TIMESTAMP DEFAULT NOW(),
        expires_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cards (
        id SERIAL PRIMARY KEY,
        number TEXT NOT NULL,
        holder TEXT NOT NULL,
        is_active BOOLEAN DEFAULT TRUE,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS userbot_sessions (
        id SERIAL PRIMARY KEY,
        phone TEXT,
        session_string TEXT NOT NULL,
        is_active BOOLEAN DEFAULT TRUE,
        added_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS referrals (
        id SERIAL PRIMARY KEY,
        referrer_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
        referred_id BIGINT UNIQUE REFERENCES users(id) ON DELETE CASCADE,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS userbot_payments (
        id SERIAL PRIMARY KEY,
        amount BIGINT,
        last4 TEXT,
        matched_user_id BIGINT,
        matched BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    # Yangi: Web App'dan yuklangan rasm/video/cheklar (Railway diski vaqtinchalik!)
    """
    CREATE TABLE IF NOT EXISTS media (
        id TEXT PRIMARY KEY,
        owner_id BIGINT,
        kind TEXT NOT NULL,
        mime TEXT NOT NULL,
        size INT NOT NULL,
        data BYTEA NOT NULL,
        tg_file_id TEXT,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    # Yangi: guruhdagi ogohlantirishlar (ro'yxatdan o'tmaganlar uchun ham ishlaydi)
    """
    CREATE TABLE IF NOT EXISTS group_warnings (
        user_id BIGINT PRIMARY KEY,
        count INT NOT NULL DEFAULT 0,
        updated_at TIMESTAMP DEFAULT NOW()
    )
    """,
    # Yangi: bot FSM holatlari (deploy/restartdan keyin ham jarayon davom etadi)
    """
    CREATE TABLE IF NOT EXISTS fsm_storage (
        key TEXT PRIMARY KEY,
        state TEXT,
        data JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMP DEFAULT NOW()
    )
    """,
]

# Eski bazalarda yetishmasligi mumkin bo'lgan ustunlar (faqat qo'shiladi)
SCHEMA_COLUMNS: dict[str, list[str]] = {
    "users": [
        "username TEXT", "full_name TEXT", "phone TEXT", "balance BIGINT DEFAULT 0",
        "score INT DEFAULT 0", "spent BIGINT DEFAULT 0", "ad_count INT DEFAULT 0",
        "warn_count INT DEFAULT 0", "mute_until TIMESTAMP", "is_banned BOOLEAN DEFAULT FALSE",
        "is_admin BOOLEAN DEFAULT FALSE", "referred_by BIGINT", "registered_at TIMESTAMP DEFAULT NOW()",
    ],
    "ads": [
        "tariff TEXT", "photos JSONB DEFAULT '[]'::jsonb", "cats_data JSONB DEFAULT '[]'::jsonb",
        "media_type TEXT DEFAULT 'photo'", "breed TEXT", "age TEXT", "gender TEXT", "health TEXT",
        "sterilization TEXT", "address TEXT", "phone TEXT", "price TEXT DEFAULT '0'",
        "currency TEXT DEFAULT 'so''m'", "ad_number INT", "cat_count INT DEFAULT 1",
        "price_paid BIGINT DEFAULT 0", "status TEXT DEFAULT 'pending'", "reject_reason TEXT",
        "channel_message_id BIGINT", "created_at TIMESTAMP DEFAULT NOW()", "expires_at TIMESTAMP",
        "updated_at TIMESTAMP",
    ],
    "payments": [
        "card_id INT", "card_last4 TEXT", "receipt_file_id TEXT", "status TEXT DEFAULT 'pending'",
        "userbot_matched BOOLEAN DEFAULT FALSE", "admin_message_id BIGINT",
        "created_at TIMESTAMP DEFAULT NOW()", "expires_at TIMESTAMP", "source TEXT DEFAULT 'bot'",
        "reviewed_by BIGINT", "reviewed_at TIMESTAMP", "reject_reason TEXT",
    ],
}

SCHEMA_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_ads_user_id ON ads(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_ads_status ON ads(status)",
    "CREATE INDEX IF NOT EXISTS idx_ads_tariff ON ads(tariff)",
    "CREATE INDEX IF NOT EXISTS idx_payments_user_id ON payments(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status)",
    "CREATE INDEX IF NOT EXISTS idx_users_score ON users(score DESC)",
]

PUBLIC_AD_COLUMNS = """
    a.id, a.ad_type, a.tariff, a.photos, a.cats_data, a.media_type, a.breed, a.age, a.gender,
    a.health, a.sterilization, a.address, a.phone, a.price, a.currency, a.cat_count,
    a.status, a.created_at, a.expires_at, u.username, u.full_name
"""


def _json_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


def _ad(row: asyncpg.Record | None) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    data["photos"] = [str(p) for p in _json_list(data.get("photos")) if p]
    data["cats_data"] = [c for c in _json_list(data.get("cats_data")) if isinstance(c, dict)]
    if not data["cats_data"] and data.get("breed"):
        data["cats_data"] = [{
            "breed": data.get("breed"), "age": data.get("age"), "gender": data.get("gender"),
            "health": data.get("health"), "sterilization": data.get("sterilization"),
        }]
    return data


def _row(row: asyncpg.Record | None) -> dict | None:
    return dict(row) if row is not None else None


def normalize_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    return f"+{digits}" if digits else ""


class Database:
    def __init__(self) -> None:
        self.pool: asyncpg.Pool | None = None

    # ------------------------------------------------------------------
    # Ulanish va migratsiya
    # ------------------------------------------------------------------
    async def connect(self) -> None:
        if self.pool is not None:
            return

        async def _init(conn: asyncpg.Connection) -> None:
            await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")

        self.pool = await asyncpg.create_pool(
            dsn=settings.database_url,
            min_size=1,
            max_size=max(2, settings.db_pool_max),
            command_timeout=30,
            max_inactive_connection_lifetime=300,
            init=_init,
        )
        await self.migrate()
        logger.info("Database pool tayyor")

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None
            logger.info("Database pool yopildi")

    async def ping(self) -> bool:
        if self.pool is None:
            return False
        try:
            async with self.pool.acquire() as conn:
                return await conn.fetchval("SELECT 1") == 1
        except Exception:
            return False

    async def migrate(self) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute("SELECT pg_advisory_lock($1)", MIGRATION_LOCK_ID)
            try:
                for ddl in SCHEMA_TABLES:
                    await conn.execute(ddl)
                # Eski nom: muted_until -> mute_until (ma'lumot saqlanadi)
                await conn.execute("""
                    DO $$
                    BEGIN
                        IF EXISTS (SELECT 1 FROM information_schema.columns
                                   WHERE table_name='users' AND column_name='muted_until')
                           AND NOT EXISTS (SELECT 1 FROM information_schema.columns
                                   WHERE table_name='users' AND column_name='mute_until') THEN
                            ALTER TABLE users RENAME COLUMN muted_until TO mute_until;
                        END IF;
                    END $$;
                """)
                for table, columns in SCHEMA_COLUMNS.items():
                    for column in columns:
                        await conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column}")
                for ddl in SCHEMA_INDEXES:
                    await conn.execute(ddl)
                await self._migrate_values(conn)
                await conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('ad_duration_days', $1) ON CONFLICT DO NOTHING",
                    str(settings.web_ad_days),
                )
                await conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('bot_enabled', '1') ON CONFLICT DO NOTHING"
                )
            finally:
                await conn.execute("SELECT pg_advisory_unlock($1)", MIGRATION_LOCK_ID)
        logger.info("Migratsiyalar bajarildi")

    @staticmethod
    async def _migrate_values(conn: asyncpg.Connection) -> None:
        """Katalogdagi eski qiymatlarni yangisiga o'tkazish (idempotent, faqat UPDATE)."""
        for old, new in BREED_RENAMES.items():
            await conn.execute("UPDATE ads SET breed = $2 WHERE breed = $1", old, new)
            await conn.execute(
                """
                UPDATE ads SET cats_data = (
                    SELECT jsonb_agg(
                        CASE WHEN c->>'breed' = $1 THEN jsonb_set(c, '{breed}', to_jsonb($2::text)) ELSE c END
                        ORDER BY ord)
                    FROM jsonb_array_elements(ads.cats_data) WITH ORDINALITY AS t(c, ord)
                )
                WHERE jsonb_typeof(cats_data) = 'array'
                  AND cats_data @> jsonb_build_array(jsonb_build_object('breed', $1::text))
                """,
                old, new,
            )

    # ------------------------------------------------------------------
    # Sozlamalar
    # ------------------------------------------------------------------
    async def get_setting(self, key: str, default: str | None = None) -> str | None:
        async with self.pool.acquire() as conn:
            value = await conn.fetchval("SELECT value FROM settings WHERE key = $1", key)
        return value if value is not None else default

    async def set_setting(self, key: str, value: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO settings (key, value) VALUES ($1, $2) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                key, value,
            )

    async def is_bot_enabled(self) -> bool:
        return (await self.get_setting("bot_enabled", "1")) != "0"

    async def ad_duration_days(self) -> int:
        value = await self.get_setting("ad_duration_days", str(settings.web_ad_days))
        try:
            return max(1, min(365, int(value)))
        except (TypeError, ValueError):
            return settings.web_ad_days

    # ------------------------------------------------------------------
    # Foydalanuvchilar
    # ------------------------------------------------------------------
    async def get_user(self, user_id: int) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow("SELECT * FROM users WHERE id = $1", user_id))

    async def create_user(
        self, user_id: int, username: str | None, full_name: str, phone: str, referrer_id: int | None = None
    ) -> dict:
        """Yangi foydalanuvchi. Telefon band bo'lsa ValueError."""
        phone = normalize_phone(phone)
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                existing = await conn.fetchrow("SELECT * FROM users WHERE id = $1", user_id)
                if existing:
                    return dict(existing)
                if await conn.fetchval("SELECT 1 FROM users WHERE phone = $1", phone):
                    raise ValueError("Bu telefon raqam boshqa foydalanuvchiga tegishli")
                if referrer_id == user_id or (
                    referrer_id and not await conn.fetchval("SELECT 1 FROM users WHERE id = $1", referrer_id)
                ):
                    referrer_id = None
                row = await conn.fetchrow(
                    "INSERT INTO users (id, username, full_name, phone, referred_by) "
                    "VALUES ($1, $2, $3, $4, $5) RETURNING *",
                    user_id, username, full_name, phone, referrer_id,
                )
                if referrer_id:
                    inserted = await conn.fetchval(
                        "INSERT INTO referrals (referrer_id, referred_id) VALUES ($1, $2) "
                        "ON CONFLICT (referred_id) DO NOTHING RETURNING id",
                        referrer_id, user_id,
                    )
                    if inserted:
                        await conn.execute("UPDATE users SET score = score + 1 WHERE id = $1", referrer_id)
        return dict(row)

    async def touch_user(self, user_id: int, username: str | None, full_name: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE users SET username = $2, full_name = $3 WHERE id = $1 "
                "AND (username IS DISTINCT FROM $2 OR full_name IS DISTINCT FROM $3)",
                user_id, username, full_name,
            )

    async def referral_count(self, user_id: int) -> int:
        async with self.pool.acquire() as conn:
            return await conn.fetchval("SELECT COUNT(*) FROM referrals WHERE referrer_id = $1", user_id) or 0

    async def list_users(self, query: str = "", limit: int = 50, offset: int = 0) -> list[dict]:
        limit = max(1, min(200, limit))
        async with self.pool.acquire() as conn:
            if query:
                like = f"%{query.strip()}%"
                rows = await conn.fetch(
                    "SELECT * FROM users WHERE phone ILIKE $1 OR full_name ILIKE $1 OR username ILIKE $1 "
                    "OR CAST(id AS TEXT) = $2 OR CAST(user_number AS TEXT) = $2 "
                    "ORDER BY registered_at DESC LIMIT $3 OFFSET $4",
                    like, query.strip().lstrip("#"), limit, offset,
                )
            else:
                rows = await conn.fetch(
                    "SELECT * FROM users ORDER BY registered_at DESC LIMIT $1 OFFSET $2", limit, offset
                )
        return [dict(r) for r in rows]

    async def user_full_info(self, user_id: int) -> dict | None:
        user = await self.get_user(user_id)
        if not user:
            return None
        async with self.pool.acquire() as conn:
            refs = await conn.fetchval("SELECT COUNT(*) FROM referrals WHERE referrer_id = $1", user_id)
            paid = await conn.fetchval(
                "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE user_id = $1 AND status = 'paid'", user_id
            )
            referrer = await conn.fetchrow(
                "SELECT u.id, u.user_number, u.full_name, u.username FROM referrals r "
                "JOIN users u ON u.id = r.referrer_id WHERE r.referred_id = $1",
                user_id,
            )
        return {
            "user": user,
            "ads": await self.user_ads(user_id),
            "referrals_count": refs or 0,
            "paid_total": paid or 0,
            "referrer": _row(referrer),
        }

    async def set_banned(self, user_id: int, banned: bool) -> bool:
        async with self.pool.acquire() as conn:
            result = await conn.execute("UPDATE users SET is_banned = $2 WHERE id = $1", user_id, banned)
        return result != "UPDATE 0"

    async def change_balance(self, user_id: int, delta: int) -> int:
        """Balansni o'zgartirish (admin). Manfiy delta balansdan ko'p bo'lsa InsufficientBalance."""
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow("SELECT balance FROM users WHERE id = $1 FOR UPDATE", user_id)
                if row is None:
                    raise LookupError("Foydalanuvchi topilmadi")
                if row["balance"] + delta < 0:
                    raise InsufficientBalance(row["balance"], -delta)
                return await conn.fetchval(
                    "UPDATE users SET balance = balance + $2 WHERE id = $1 RETURNING balance", user_id, delta
                )

    async def add_score_by_phone(self, phone: str, score: int) -> int:
        digits = "".join(ch for ch in phone if ch.isdigit())
        if len(digits) < 9:
            return 0
        async with self.pool.acquire() as conn:
            result = await conn.execute(
                "UPDATE users SET score = GREATEST(0, score + $1) WHERE phone LIKE $2", score, f"%{digits[-9:]}"
            )
        return int(result.split()[-1])

    async def top_users(self, limit: int = 50) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, user_number, full_name, score FROM users WHERE score > 0 AND NOT is_banned "
                "ORDER BY score DESC, user_number ASC LIMIT $1",
                limit,
            )
        return [dict(r) for r in rows]

    async def user_rank(self, user_id: int) -> int | None:
        async with self.pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT rank FROM (SELECT id, RANK() OVER (ORDER BY score DESC) AS rank FROM users "
                "WHERE score > 0) t WHERE id = $1",
                user_id,
            )

    # --- Guruh moderatsiyasi ---
    async def add_warning(self, user_id: int) -> int:
        """Ogohlantirishlar soni; 7 kundan eski ogohlantirishlar hisobga olinmaydi."""
        async with self.pool.acquire() as conn:
            count = await conn.fetchval(
                """
                INSERT INTO group_warnings (user_id, count, updated_at) VALUES ($1, 1, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    count = CASE WHEN group_warnings.updated_at < NOW() - INTERVAL '7 days'
                                 THEN 1 ELSE group_warnings.count + 1 END,
                    updated_at = NOW()
                RETURNING count
                """,
                user_id,
            )
            await conn.execute("UPDATE users SET warn_count = $2 WHERE id = $1", user_id, count)
        return count or 0

    async def reset_warnings(self, user_id: int, mute_hours: int) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute("UPDATE group_warnings SET count = 0 WHERE user_id = $1", user_id)
            await conn.execute(
                "UPDATE users SET warn_count = 0, mute_until = $2 WHERE id = $1",
                user_id, utcnow() + timedelta(hours=mute_hours),
            )

    # ------------------------------------------------------------------
    # E'lonlar
    # ------------------------------------------------------------------
    async def get_ad(self, ad_id: int) -> dict | None:
        async with self.pool.acquire() as conn:
            return _ad(await conn.fetchrow(
                "SELECT a.*, u.user_number, u.full_name, u.username FROM ads a "
                "LEFT JOIN users u ON u.id = a.user_id WHERE a.id = $1",
                ad_id,
            ))

    async def create_ad(
        self,
        *,
        user_id: int,
        ad_type: str,
        tariff: str,
        price_to_pay: int,
        photos: list[str],
        cats_data: list[dict],
        media_type: str,
        address: str,
        phone: str,
        price: str,
        currency: str,
    ) -> dict:
        """Balansdan yechish + e'lon yaratish — bitta atomar tranzaksiya."""
        expires_at = None
        if tariff in ("web_only", "web_and_channel"):
            expires_at = utcnow() + timedelta(days=await self.ad_duration_days())
        first = cats_data[0] if cats_data else {}
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                user = await conn.fetchrow("SELECT balance, ad_count FROM users WHERE id = $1 FOR UPDATE", user_id)
                if user is None:
                    raise LookupError("Foydalanuvchi topilmadi")
                if price_to_pay > 0:
                    if user["balance"] < price_to_pay:
                        raise InsufficientBalance(user["balance"], price_to_pay)
                    await conn.execute(
                        "UPDATE users SET balance = balance - $2, spent = spent + $2 WHERE id = $1",
                        user_id, price_to_pay,
                    )
                row = await conn.fetchrow(
                    """
                    INSERT INTO ads (user_id, ad_type, tariff, photos, cats_data, media_type,
                                     breed, age, gender, health, sterilization,
                                     address, phone, price, currency, ad_number, cat_count,
                                     price_paid, expires_at)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19)
                    RETURNING *
                    """,
                    user_id, ad_type, tariff, photos, cats_data, media_type,
                    first.get("breed"), first.get("age"), first.get("gender"),
                    first.get("health"), first.get("sterilization"),
                    address, phone, price, currency, (user["ad_count"] or 0) + 1, max(1, len(cats_data)),
                    price_to_pay, expires_at,
                )
                await conn.execute("UPDATE users SET ad_count = ad_count + 1 WHERE id = $1", user_id)
        return _ad(row)

    async def claim_ad_for_publishing(self, ad_id: int) -> dict | None:
        """pending -> publishing. Ikki admin bir vaqtda bossa ham faqat bittasi oladi."""
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "UPDATE ads SET status = 'publishing', updated_at = NOW() "
                "WHERE id = $1 AND status = 'pending' RETURNING *",
                ad_id,
            )
        return _ad(row)

    async def finish_publishing(self, ad_id: int, channel_message_id: int | None) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE ads SET status = 'approved', channel_message_id = $2, reject_reason = NULL, "
                "updated_at = NOW() WHERE id = $1",
                ad_id, channel_message_id,
            )

    async def revert_publishing(self, ad_id: int) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE ads SET status = 'pending', updated_at = NOW() WHERE id = $1 AND status = 'publishing'",
                ad_id,
            )

    async def reject_ad(self, ad_id: int, reason: str, *, refund: bool = True,
                        status: str = "rejected") -> dict | None:
        """pending e'lonni rad etish/bekor qilish va to'lovni qaytarish (atomar)."""
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    "UPDATE ads SET status = $3, reject_reason = $2, updated_at = NOW() "
                    "WHERE id = $1 AND status = 'pending' RETURNING *",
                    ad_id, reason, status,
                )
                if row is None:
                    return None
                if refund and (row["price_paid"] or 0) > 0:
                    await conn.execute(
                        "UPDATE users SET balance = balance + $2, spent = GREATEST(0, spent - $2) WHERE id = $1",
                        row["user_id"], row["price_paid"],
                    )
        return _ad(row)

    async def close_ad(self, ad_id: int, user_id: int | None = None) -> dict | None:
        """Faol e'lonni 'sotildi / berildi' deb yopish."""
        async with self.pool.acquire() as conn:
            if user_id is None:
                row = await conn.fetchrow(
                    "UPDATE ads SET status = 'sold', updated_at = NOW() "
                    "WHERE id = $1 AND status IN ('approved', 'expired') RETURNING *",
                    ad_id,
                )
            else:
                row = await conn.fetchrow(
                    "UPDATE ads SET status = 'sold', updated_at = NOW() "
                    "WHERE id = $1 AND user_id = $2 AND status IN ('approved', 'expired') RETURNING *",
                    ad_id, user_id,
                )
        return _ad(row)

    async def delete_ad(self, ad_id: int) -> dict | None:
        async with self.pool.acquire() as conn:
            return _ad(await conn.fetchrow("DELETE FROM ads WHERE id = $1 RETURNING *", ad_id))

    async def update_ad_fields(self, ad_id: int, **fields: Any) -> dict | None:
        allowed = {"address", "phone", "price", "currency"}
        pairs = [(k, v) for k, v in fields.items() if k in allowed and v is not None]
        if not pairs:
            return await self.get_ad(ad_id)
        assignments = ", ".join(f"{name} = ${i + 2}" for i, (name, _) in enumerate(pairs))
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                f"UPDATE ads SET {assignments}, updated_at = NOW() WHERE id = $1 RETURNING *",
                ad_id, *[v for _, v in pairs],
            )
        return _ad(row)

    async def user_ads(self, user_id: int) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM ads WHERE user_id = $1 ORDER BY created_at DESC LIMIT 100", user_id)
        return [_ad(r) for r in rows]

    async def active_web_ads(self, limit: int = 300) -> list[dict]:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE ads SET status = 'expired', updated_at = NOW() WHERE status = 'approved' "
                "AND tariff IN ('web_only', 'web_and_channel') AND expires_at IS NOT NULL AND expires_at <= NOW()"
            )
            rows = await conn.fetch(
                f"SELECT {PUBLIC_AD_COLUMNS} FROM ads a LEFT JOIN users u ON u.id = a.user_id "
                "WHERE a.status = 'approved' AND a.tariff IN ('web_only', 'web_and_channel') "
                "AND (a.expires_at IS NULL OR a.expires_at > NOW()) "
                "ORDER BY a.created_at DESC LIMIT $1",
                limit,
            )
        return [_ad(r) for r in rows]

    async def public_ad(self, ad_id: int) -> dict | None:
        async with self.pool.acquire() as conn:
            return _ad(await conn.fetchrow(
                f"SELECT {PUBLIC_AD_COLUMNS} FROM ads a LEFT JOIN users u ON u.id = a.user_id "
                "WHERE a.id = $1 AND a.status = 'approved'",
                ad_id,
            ))

    async def list_ads(self, status: str | None = None, limit: int = 100) -> list[dict]:
        async with self.pool.acquire() as conn:
            if status:
                rows = await conn.fetch(
                    "SELECT a.*, u.user_number, u.full_name, u.username FROM ads a "
                    "LEFT JOIN users u ON u.id = a.user_id WHERE a.status = $1 "
                    "ORDER BY a.created_at DESC LIMIT $2",
                    status, limit,
                )
            else:
                rows = await conn.fetch(
                    "SELECT a.*, u.user_number, u.full_name, u.username FROM ads a "
                    "LEFT JOIN users u ON u.id = a.user_id ORDER BY a.created_at DESC LIMIT $1",
                    limit,
                )
        return [_ad(r) for r in rows]

    async def photo_ref_exists(self, ref: str) -> bool:
        async with self.pool.acquire() as conn:
            # Faqat e'lon rasmlari — to'lov cheklari bu yerda HECH QACHON ochiq berilmaydi
            return bool(await conn.fetchval(
                "SELECT 1 FROM ads WHERE photos @> $1::jsonb LIMIT 1",
                [ref],
            ))

    # ------------------------------------------------------------------
    # Media (Web App yuklamalari)
    # ------------------------------------------------------------------
    async def save_media(self, owner_id: int, kind: str, mime: str, data: bytes) -> str:
        media_id = uuid.uuid4().hex
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO media (id, owner_id, kind, mime, size, data) VALUES ($1, $2, $3, $4, $5, $6)",
                media_id, owner_id, kind, mime, len(data), data,
            )
        return media_id

    async def get_media(self, media_id: str) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow("SELECT * FROM media WHERE id = $1", media_id))

    async def set_media_file_id(self, media_id: str, file_id: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute("UPDATE media SET tg_file_id = $2 WHERE id = $1", media_id, file_id)

    # ------------------------------------------------------------------
    # Kartalar
    # ------------------------------------------------------------------
    async def active_card(self) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow(
                "SELECT * FROM cards WHERE is_active ORDER BY created_at DESC LIMIT 1"
            ))

    async def list_cards(self) -> list[dict]:
        async with self.pool.acquire() as conn:
            return [dict(r) for r in await conn.fetch("SELECT * FROM cards ORDER BY created_at DESC")]

    async def add_card(self, number: str, holder: str) -> dict:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("UPDATE cards SET is_active = FALSE WHERE is_active")
                return dict(await conn.fetchrow(
                    "INSERT INTO cards (number, holder, is_active) VALUES ($1, $2, TRUE) RETURNING *",
                    number, holder,
                ))

    async def activate_card(self, card_id: int) -> bool:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                if not await conn.fetchval("SELECT 1 FROM cards WHERE id = $1", card_id):
                    return False
                await conn.execute("UPDATE cards SET is_active = (id = $1)", card_id)
        return True

    async def delete_card(self, card_id: int) -> bool:
        async with self.pool.acquire() as conn:
            result = await conn.execute("DELETE FROM cards WHERE id = $1", card_id)
        return result != "DELETE 0"

    # ------------------------------------------------------------------
    # To'lovlar
    # ------------------------------------------------------------------
    async def create_payment(self, user_id: int, amount: int, card: dict, source: str) -> dict:
        expires_at = utcnow() + timedelta(minutes=settings.topup_timer_minutes)
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                # Foydalanuvchining eski, chek yuborilmagan so'rovlarini yopamiz
                await conn.execute(
                    "UPDATE payments SET status = 'expired' WHERE user_id = $1 AND status = 'pending' "
                    "AND receipt_file_id IS NULL",
                    user_id,
                )
                return dict(await conn.fetchrow(
                    "INSERT INTO payments (user_id, amount, card_id, card_last4, expires_at, source) "
                    "VALUES ($1, $2, $3, $4, $5, $6) RETURNING *",
                    user_id, amount, card["id"], str(card["number"])[-4:], expires_at, source,
                ))

    async def get_payment(self, payment_id: int) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow(
                "SELECT p.*, u.user_number, u.full_name, u.username, u.phone FROM payments p "
                "LEFT JOIN users u ON u.id = p.user_id WHERE p.id = $1",
                payment_id,
            ))

    async def attach_receipt(self, payment_id: int, user_id: int, receipt_ref: str) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow(
                "UPDATE payments SET receipt_file_id = $3 "
                "WHERE id = $1 AND user_id = $2 AND status = 'pending' RETURNING *",
                payment_id, user_id, receipt_ref,
            ))

    async def set_payment_admin_message(self, payment_id: int, message_id: int) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute("UPDATE payments SET admin_message_id = $2 WHERE id = $1", payment_id, message_id)

    async def approve_payment(self, payment_id: int, admin_id: int | None) -> dict | None:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    "UPDATE payments SET status = 'paid', reviewed_by = $2, reviewed_at = NOW() "
                    "WHERE id = $1 AND status IN ('pending', 'expired') RETURNING *",
                    payment_id, admin_id,
                )
                if row is None:
                    return None
                balance = await conn.fetchval(
                    "UPDATE users SET balance = balance + $2 WHERE id = $1 RETURNING balance",
                    row["user_id"], row["amount"],
                )
        result = dict(row)
        result["new_balance"] = balance
        return result

    async def reject_payment(self, payment_id: int, admin_id: int | None, reason: str | None) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow(
                "UPDATE payments SET status = 'cancelled', reviewed_by = $2, reviewed_at = NOW(), "
                "reject_reason = $3 WHERE id = $1 AND status IN ('pending', 'expired') RETURNING *",
                payment_id, admin_id, reason,
            ))

    async def list_payments(self, status: str | None = None, limit: int = 100) -> list[dict]:
        async with self.pool.acquire() as conn:
            if status:
                rows = await conn.fetch(
                    "SELECT p.*, u.user_number, u.full_name, u.username, u.phone FROM payments p "
                    "LEFT JOIN users u ON u.id = p.user_id WHERE p.status = $1 "
                    "ORDER BY p.created_at DESC LIMIT $2",
                    status, limit,
                )
            else:
                rows = await conn.fetch(
                    "SELECT p.*, u.user_number, u.full_name, u.username, u.phone FROM payments p "
                    "LEFT JOIN users u ON u.id = p.user_id ORDER BY p.created_at DESC LIMIT $1",
                    limit,
                )
        return [dict(r) for r in rows]

    async def user_payment(self, payment_id: int, user_id: int) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow(
                "SELECT id, amount, status, created_at, expires_at, receipt_file_id IS NOT NULL AS has_receipt "
                "FROM payments WHERE id = $1 AND user_id = $2",
                payment_id, user_id,
            ))

    async def match_userbot_payment(self, amount: int, last4: str) -> dict | None:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    "SELECT id, user_id FROM payments WHERE status = 'pending' AND amount = $1 "
                    "AND card_last4 = $2 AND NOT COALESCE(userbot_matched, FALSE) "
                    "AND (expires_at IS NULL OR expires_at > NOW()) "
                    "ORDER BY created_at ASC LIMIT 1 FOR UPDATE SKIP LOCKED",
                    amount, last4,
                )
                if row is None:
                    await conn.execute(
                        "INSERT INTO userbot_payments (amount, last4, matched) VALUES ($1, $2, FALSE)", amount, last4
                    )
                    return None
                await conn.execute(
                    "UPDATE payments SET status = 'paid', userbot_matched = TRUE, reviewed_at = NOW() WHERE id = $1",
                    row["id"],
                )
                balance = await conn.fetchval(
                    "UPDATE users SET balance = balance + $2 WHERE id = $1 RETURNING balance", row["user_id"], amount
                )
                await conn.execute(
                    "INSERT INTO userbot_payments (amount, last4, matched_user_id, matched) VALUES ($1, $2, $3, TRUE)",
                    amount, last4, row["user_id"],
                )
        return {"payment_id": row["id"], "user_id": row["user_id"], "amount": amount, "new_balance": balance}

    # ------------------------------------------------------------------
    # Userbot sessiyalari
    # ------------------------------------------------------------------
    async def active_userbot_session(self) -> dict | None:
        async with self.pool.acquire() as conn:
            return _row(await conn.fetchrow(
                "SELECT * FROM userbot_sessions WHERE is_active ORDER BY added_at DESC LIMIT 1"
            ))

    async def list_userbot_sessions(self) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT id, phone, is_active, added_at FROM userbot_sessions ORDER BY added_at DESC")
        return [dict(r) for r in rows]

    async def save_userbot_session(self, phone: str, session_string: str) -> None:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("UPDATE userbot_sessions SET is_active = FALSE WHERE is_active")
                await conn.execute(
                    "INSERT INTO userbot_sessions (phone, session_string, is_active) VALUES ($1, $2, TRUE)",
                    phone, session_string,
                )

    async def deactivate_userbots(self) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute("UPDATE userbot_sessions SET is_active = FALSE WHERE is_active")

    # ------------------------------------------------------------------
    # Statistika
    # ------------------------------------------------------------------
    async def statistics(self) -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                  (SELECT COUNT(*) FROM users) AS total_users,
                  (SELECT COUNT(*) FROM users WHERE registered_at >= CURRENT_DATE) AS today_users,
                  (SELECT COUNT(*) FROM ads) AS total_ads,
                  (SELECT COUNT(*) FROM ads WHERE status = 'pending') AS pending_ads,
                  (SELECT COUNT(*) FROM ads WHERE status = 'approved') AS active_ads,
                  (SELECT COUNT(*) FROM cards) AS total_cards,
                  (SELECT COUNT(*) FROM payments WHERE status = 'pending' AND receipt_file_id IS NOT NULL)
                      AS pending_payments,
                  (SELECT COUNT(*) FROM payments WHERE status = 'paid') AS total_payments,
                  (SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status = 'paid') AS total_topups,
                  (SELECT COALESCE(SUM(price_paid), 0) FROM ads
                      WHERE price_paid > 0 AND status <> 'rejected' AND created_at >= CURRENT_DATE) AS today_income,
                  (SELECT COALESCE(SUM(price_paid), 0) FROM ads
                      WHERE price_paid > 0 AND status <> 'rejected'
                        AND created_at >= CURRENT_DATE - INTERVAL '1 day' AND created_at < CURRENT_DATE)
                      AS yesterday_income,
                  (SELECT COALESCE(SUM(price_paid), 0) FROM ads
                      WHERE price_paid > 0 AND status <> 'rejected' AND created_at >= CURRENT_DATE - INTERVAL '7 days')
                      AS week_income,
                  (SELECT COALESCE(SUM(price_paid), 0) FROM ads
                      WHERE price_paid > 0 AND status <> 'rejected' AND created_at >= CURRENT_DATE - INTERVAL '30 days')
                      AS month_income,
                  (SELECT COALESCE(SUM(price_paid), 0) FROM ads WHERE price_paid > 0 AND status <> 'rejected')
                      AS total_income
                """
            )
        return {k: int(v or 0) for k, v in dict(row).items()}

    # ------------------------------------------------------------------
    # FSM storage
    # ------------------------------------------------------------------
    async def fsm_get(self, key: str) -> tuple[str | None, dict]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT state, data FROM fsm_storage WHERE key = $1", key)
        if row is None:
            return None, {}
        return row["state"], dict(row["data"] or {})

    async def fsm_set_state(self, key: str, state: str | None) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO fsm_storage (key, state, updated_at) VALUES ($1, $2, NOW()) "
                "ON CONFLICT (key) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW()",
                key, state,
            )

    async def fsm_set_data(self, key: str, data: dict) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO fsm_storage (key, data, updated_at) VALUES ($1, $2, NOW()) "
                "ON CONFLICT (key) DO UPDATE SET data = EXCLUDED.data, updated_at = NOW()",
                key, data,
            )


db = Database()
