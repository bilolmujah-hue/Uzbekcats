"""Narxlar, tariflar va tanlov ro'yxatlari — bot, API va Web App uchun yagona manba."""

from __future__ import annotations

# --------------------------------------------------------------------------
# Tariflar (mushuklar soni -> narx, so'mda)
# --------------------------------------------------------------------------
TARIFF_WEB = {1: 10_000, 2: 18_000, 3: 25_000, 4: 31_000, 5: 38_000}
TARIFF_CHANNEL = {1: 25_000, 2: 45_000, 3: 65_000, 4: 85_000, 5: 105_000}
TARIFF_BOTH = {1: 32_000, 2: 50_000, 3: 75_000, 4: 95_000, 5: 115_000}
BOT_PRICES = TARIFF_CHANNEL  # Bot orqali e'lon faqat kanalga chiqadi

MAX_CATS = 5

TARIFFS: dict[str, dict] = {
    "web_only": {
        "id": "web_only",
        "name": "Web App",
        "desc": "E'lon Web App bozorida chiqadi",
        "web": True,
        "channel": False,
        "prices": TARIFF_WEB,
    },
    "channel_only": {
        "id": "channel_only",
        "name": "Kanal",
        "desc": "E'lon Telegram kanalga joylanadi (sotilguncha turadi)",
        "web": False,
        "channel": True,
        "prices": TARIFF_CHANNEL,
    },
    "web_and_channel": {
        "id": "web_and_channel",
        "name": "Web + Kanal",
        "desc": "Eng ko'p ko'riladi: Web App bozori va Telegram kanal",
        "web": True,
        "channel": True,
        "prices": TARIFF_BOTH,
    },
}

WEB_TARIFFS = {"web_only", "web_and_channel"}
CHANNEL_TARIFFS = {"channel_only", "web_and_channel", "bot"}


def bot_price(cat_count: int) -> int:
    count = max(1, min(MAX_CATS, int(cat_count or 1)))
    return BOT_PRICES[count]


def tariff_price(tariff: str, cat_count: int) -> int | None:
    info = TARIFFS.get(tariff)
    if not info:
        return None
    return info["prices"].get(int(cat_count))


# --------------------------------------------------------------------------
# Ro'yxatlar
# --------------------------------------------------------------------------
# Diqqat: bu qiymatlar bazadagi e'lonlarda matn sifatida saqlanadi.
# Qiymatni o'zgartirsangiz, BREED_RENAMES kabi eski -> yangi juftlik qo'shing (migratsiya o'tkazadi).
REGIONS: list[str] = [
    "Toshkent shahar", "Toshkent viloyati", "Andijon", "Buxoro",
    "Farg'ona", "Jizzax", "Xorazm", "Namangan", "Navoiy",
    "Qashqadaryo", "Samarqand", "Sirdaryo", "Surxondaryo", "Qoraqalpog'iston",
]

AGES: list[str] = [
    "1 oylik", "2 oylik", "3 oylik", "4 oylik", "5 oylik",
    "6 oylik", "7 oylik", "8 oylik", "9 oylik", "10 oylik",
    "11 oylik", "1 yosh", "1,5 yosh", "2 yosh", "2,5 yosh",
    "3 yosh", "3,5 yosh", "4 yosh", "4,5 yosh", "5 yosh",
    "6 yosh", "7 yosh", "8 yosh", "9 yosh", "10 yosh",
]

BREEDS: list[str] = [
    "Scottish fold", "Scottish straight", "British blue", "British chinchilla",
    "Bengal cat", "Turkish angora", "Scottish chinchilla", "Gibrid",
    "British Shorthair", "British Longhair", "Persian Cat", "Maine Coon",
    "Ragdoll", "Siberian Cat", "Russian blue", "Abyssinian",
    "Norwegian Forest Cat", "Turkish Van", "Burmilla", "American Shorthair",
    "American Curl", "Egyptian Mau", "Tonkinese", "Balinese",
    "Exotic Shorthair", "Savannah Cat", "Munchkin", "Khao Manee",
    "Uy mushugi", "Boshqa",
]

# Imlo tuzatishlari: bazadagi eski qiymatlar migratsiyada yangisiga o'tkaziladi
BREED_RENAMES: dict[str, str] = {
    "Scottish chinchila": "Scottish chinchilla",
    "Uy mushuki": "Uy mushugi",
}

GENDERS: list[str] = ["Qiz bola", "O'g'il bola"]
HEALTH: list[str] = ["Sog'lom", "Kasal"]
BREEDING: list[str] = ["Nasl olish mumkin", "Nasl olish mumkin emas"]
CURRENCIES: list[str] = ["so'm", "$"]

# --------------------------------------------------------------------------
# Guruhlarda taqiqlangan iboralar (reklama). Qisqa so'zlar faqat to'liq so'z
# sifatida tekshiriladi — "бор" kabi so'zlar boshqa so'zlar ichida ushlanmaydi.
# --------------------------------------------------------------------------
BANNED_PHRASES: list[str] = [
    "mushuk sotiladi", "mushuk bor", "sotaman", "sotiladi", "mushu bor", "muwu bor", "muwu bo",
    "sotuvda", "arzonga mushuk", "hadiyaga", "hadyaga", "mendayam bor", "mandayam bor",
    "atrofida bor", "sotman", "kimga mushuk kerak", "beramiz", "beraman",
    "сотаман", "мушук бор", "мушук сотилади", "кимга мушук керак", "бор", "бера",
]

AD_STATUS_LABELS = {
    "pending": "Tekshiruvda",
    "publishing": "Joylanmoqda",
    "approved": "Faol",
    "rejected": "Rad etilgan",
    "sold": "Yakunlangan",
    "expired": "Muddati tugagan",
    "cancelled": "Bekor qilingan",
}
