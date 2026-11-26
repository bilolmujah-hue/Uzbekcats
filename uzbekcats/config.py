"""Barcha sozlamalar environment o'zgaruvchilaridan o'qiladi.

Maxfiy qiymatlar (BOT_TOKEN, DATABASE_URL) kodda HECH QACHON saqlanmaydi.
Lokal ishlash uchun loyiha ildizida `.env` fayl yarating (`.env.example` ga qarang).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # .env faqat lokal ishlab chiqish uchun; Railway o'zgaruvchilarni o'zi beradi
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _env(key: str, default: str = "") -> str:
    value = os.getenv(key)
    return value.strip() if value and value.strip() else default


def _env_int(key: str, default: int) -> int:
    try:
        return int(_env(key, str(default)))
    except ValueError:
        return default


def _env_bool(key: str, default: bool) -> bool:
    value = _env(key)
    if not value:
        return default
    return value.lower() in {"1", "true", "yes", "on", "ha"}


def _env_int_list(key: str) -> tuple[int, ...]:
    result: list[int] = []
    for part in _env(key).replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            result.append(int(part))
    return tuple(result)


def _public_base_url() -> str:
    explicit = _env("PUBLIC_BASE_URL") or _env("API_BASE_URL")
    if explicit:
        return explicit.rstrip("/")
    railway_domain = _env("RAILWAY_PUBLIC_DOMAIN")  # Railway avtomatik beradi
    if railway_domain:
        return f"https://{railway_domain}"
    return "https://uzbekcats-production.up.railway.app"


def _database_url() -> str:
    url = _env("DATABASE_URL") or _env("DATABASE_PUBLIC_URL")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


@dataclass(frozen=True)
class Settings:
    # --- Telegram bot ---
    bot_token: str = field(default_factory=lambda: _env("BOT_TOKEN"))
    bot_username: str = field(default_factory=lambda: _env("BOT_USERNAME", "Uzbek_cat_bot").lstrip("@"))

    # --- Adminlar ---
    admin_id: int = field(default_factory=lambda: _env_int("ADMIN_ID", 673018191))
    tech_admin_id: int = field(default_factory=lambda: _env_int("TECH_ADMIN_ID", 7038296036))
    extra_admin_ids: tuple[int, ...] = field(default_factory=lambda: _env_int_list("EXTRA_ADMIN_IDS"))

    # --- Kanallar ---
    channel_sotish_id: int = field(default_factory=lambda: _env_int("CHANNEL_SOTISH_ID", -1001532366057))
    channel_hadiya_id: int = field(default_factory=lambda: _env_int("CHANNEL_HADIYA_ID", -1003815754371))
    channel_sotish_username: str = field(
        default_factory=lambda: _env("CHANNEL_SOTISH_USERNAME", "uzbek_cats").lstrip("@")
    )
    channel_hadiya_username: str = field(
        default_factory=lambda: _env("CHANNEL_HADIYA_USERNAME", "uzbek_cats_hadiya").lstrip("@")
    )
    require_subscription: bool = field(default_factory=lambda: _env_bool("REQUIRE_SUBSCRIPTION", True))

    # --- Kontaktlar (matnlarda ko'rsatiladi) ---
    main_admin_username: str = field(default_factory=lambda: _env("MAIN_ADMIN_USERNAME", "zayd_catlover").lstrip("@"))
    main_admin_phone: str = field(default_factory=lambda: _env("MAIN_ADMIN_PHONE", "+998934938181"))
    tech_admin_username: str = field(default_factory=lambda: _env("TECH_ADMIN_USERNAME", "It_project_2026").lstrip("@"))
    tech_admin_phone: str = field(default_factory=lambda: _env("TECH_ADMIN_PHONE", "+998900512621"))
    youtube_link: str = field(default_factory=lambda: _env("YOUTUBE_LINK", "https://youtu.be/vdwgSB7_amw"))
    instagram_link: str = field(
        default_factory=lambda: _env("INSTAGRAM_LINK", "https://www.instagram.com/p/C-cZkgstVGK/")
    )

    # --- Infratuzilma ---
    database_url: str = field(default_factory=_database_url)
    db_pool_max: int = field(default_factory=lambda: _env_int("DB_POOL_MAX", 10))
    port: int = field(default_factory=lambda: _env_int("PORT", 8000))
    public_base_url: str = field(default_factory=_public_base_url)
    web_app_url: str = field(default_factory=lambda: _env("WEB_APP_URL", ""))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO").upper())

    # --- Biznes sozlamalari ---
    web_ad_days: int = field(default_factory=lambda: _env_int("WEB_AD_DAYS", 7))
    topup_timer_minutes: int = field(default_factory=lambda: _env_int("TOPUP_TIMER_MINUTES", 10))
    min_topup_amount: int = field(default_factory=lambda: _env_int("MIN_TOPUP_AMOUNT", 1000))
    max_topup_amount: int = field(default_factory=lambda: _env_int("MAX_TOPUP_AMOUNT", 50_000_000))
    max_photos: int = field(default_factory=lambda: _env_int("MAX_PHOTOS", 3))
    max_video_seconds: int = field(default_factory=lambda: _env_int("MAX_VIDEO_SECONDS", 60))
    init_data_max_age: int = field(default_factory=lambda: _env_int("INIT_DATA_MAX_AGE", 86400))

    # --- Userbot (CardXabarBot) ---
    # my.telegram.org -> API development tools. Bo'sh bo'lsa userbot o'chiq turadi.
    telegram_api_id: int = field(default_factory=lambda: _env_int("TELEGRAM_API_ID", 0))
    telegram_api_hash: str = field(default_factory=lambda: _env("TELEGRAM_API_HASH"))
    userbot_target_bot: str = field(default_factory=lambda: _env("USERBOT_TARGET_BOT", "CardXabarBot"))
    card_transfer_regex: str = field(
        default_factory=lambda: _env("CARD_TRANSFER_REGEX", r"([\d\s]+)\s*UZS.*\*{3}(\d{4})")
    )

    # ------------------------------------------------------------------
    @property
    def admin_ids(self) -> frozenset[int]:
        return frozenset({self.admin_id, self.tech_admin_id, *self.extra_admin_ids})

    @property
    def bot_link(self) -> str:
        return f"https://t.me/{self.bot_username}"

    @property
    def channel_sotish_link(self) -> str:
        return f"https://t.me/{self.channel_sotish_username}"

    @property
    def channel_hadiya_link(self) -> str:
        return f"https://t.me/{self.channel_hadiya_username}"

    @property
    def webapp_url(self) -> str:
        """Bot tugmalari ochadigan Web App manzili (standart: API serverning o'zi)."""
        return (self.web_app_url or self.public_base_url + "/").strip()

    @property
    def userbot_configured(self) -> bool:
        return bool(self.telegram_api_id and self.telegram_api_hash)

    def is_admin(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.admin_ids

    def validate(self) -> list[str]:
        problems = []
        if not self.bot_token or ":" not in self.bot_token:
            problems.append("BOT_TOKEN o'rnatilmagan yoki noto'g'ri")
        if not self.database_url:
            problems.append("DATABASE_URL o'rnatilmagan")
        return problems


settings = Settings()
