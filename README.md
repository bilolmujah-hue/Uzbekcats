# 🐾 UzbekCats — Bot & Web App

O'zbekistondagi mushuklar bozori: Telegram bot, premium Telegram Web App va REST API.
Foydalanuvchilar mushukini **sotadi** yoki **hadiya qiladi**, admin tekshiradi va e'lon kanalga/bozorga joylanadi.

## Imkoniyatlar

| Bot | Web App | Admin |
| --- | --- | --- |
| Ro'yxatdan o'tish (kontakt, majburiy obuna, referal) | Bozor: qidiruv, saralash, viloyat filtri | Statistika va tushum |
| E'lon wizard'i (rasm/video, 1–5 mushuk) | E'lon joylash (tariflar, rasmni siqish) | E'lonlarni tasdiqlash / rad etish (pul qaytadi) |
| Hisobni to'ldirish (karta + chek) | To'lov: karta, taymer, chek, holat | To'lov cheklarini ko'rish va tasdiqlash |
| Konkurs va reyting | Reyting, profil, e'lonlarim | Foydalanuvchilar, balans, ban, kartalar |
| Guruhda reklama moderatsiyasi | Telegram tema, MainButton, haptic | Userbot (CardXabarBot avto-tasdiq) |

## Arxitektura

```
main.py                  # bitta jarayon: bot polling + FastAPI (uvicorn), umumiy DB pool
index.html               # Web App (bitta fayl, SVG ikonlar, og'ir kutubxonalarsiz)
uzbekcats/
  config.py              # barcha sozlamalar faqat environment'dan
  catalog.py             # narxlar, tariflar, ro'yxatlar (yagona manba)
  texts.py               # foydalanuvchi matnlari
  db.py                  # asyncpg pool, xavfsiz migratsiyalar, atomar pul amallari
  services/              # kanalga joylash, media, umumiy biznes jarayonlar, userbot
  bot/                   # aiogram 3: handlers/, keyboards, states, middlewares, PG FSM storage
  api/                   # FastAPI: initData HMAC auth, public/user/admin route'lar
```

Asosiy tamoyillar:

* **Xavfsizlik:** Telegram `initData` har so'rovda HMAC bilan tekshiriladi, barcha SQL parametrli,
  to'lov cheklari ochiq berilmaydi, maxfiy qiymatlar kodda yo'q.
* **Pul:** balansdan yechish va e'lon yaratish bitta tranzaksiyada, ikki marta bosishdan himoya,
  rad etilganda avtomatik qaytarish.
* **Barqarorlik:** yuklangan rasmlar Postgres'da saqlanadi (Railway diski vaqtinchalik),
  bot holati (FSM) restartdan keyin ham saqlanadi, bot yoki API to'xtasa jarayon chiqadi va Railway qayta ishga tushiradi.
* **Migratsiyalar faqat qo'shimcha** (`CREATE … IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`) — ma'lumot o'chmaydi.

## Lokal ishga tushirish

```bash
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                               # BOT_TOKEN va DATABASE_URL ni to'ldiring
python main.py
```

Web App: <http://localhost:8000/> · API hujjatlari: <http://localhost:8000/api/docs>

## Railway

GitHub `main` branch'iga push qilinganda avtomatik deploy bo'ladi. Kerakli o'zgaruvchilar `.env.example` da izohlangan
(majburiy: `BOT_TOKEN`, `DATABASE_URL`). Healthcheck: `/api/health`.
