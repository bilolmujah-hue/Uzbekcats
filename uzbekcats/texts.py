"""Foydalanuvchiga ko'rinadigan barcha matnlar (HTML parse mode)."""

from __future__ import annotations

from html import escape

from .config import settings


def money(value: int | float | str | None) -> str:
    try:
        return f"{int(float(value or 0)):,}".replace(",", " ")
    except (TypeError, ValueError):
        return str(value)


def h(value: object) -> str:
    """HTML uchun xavfsiz matn."""
    return escape(str(value if value is not None else "—"), quote=False)


GENERIC_ERROR = "⚠️ Kechirasiz, kutilmagan xatolik yuz berdi. Iltimos, birozdan so'ng qayta urinib ko'ring."
BOT_DISABLED = (
    "🛠 <b>Bot vaqtincha texnik xizmatda.</b>\n\n"
    "Tez orada qaytamiz. Shoshilinch savollar bo'yicha: @{tech}"
)
USER_BANNED = "⛔️ Siz botdan foydalanish huquqidan mahrum qilingansiz.\nE'tiroz bo'lsa: @{tech}"
NEED_REGISTER = "👋 Avval ro'yxatdan o'ting — /start buyrug'ini bosing."
CANCELLED = "✖️ Amal bekor qilindi."
STALE_BUTTON = "Bu tugma eskirgan. Menyuni qayta oching."
NOT_ADMIN = "⛔️ Bu bo'lim faqat adminlar uchun."

WELCOME_NEW = (
    "🐾 <b>UzbekCats</b> ga xush kelibsiz!\n\n"
    "Bu yerda mushukingizni <b>soting</b>, <b>hadiya qiling</b> yoki o'zingizga "
    "yangi do'st toping.\n\n"
    "Boshlash uchun telefon raqamingizni yuboring 👇"
)
ASK_PHONE_HINT = (
    "📱 Pastdagi <b>«Raqamni yuborish»</b> tugmasini bosing "
    "yoki raqamni <code>+998901234567</code> ko'rinishida yozing."
)
PHONE_NOT_OWN = "⚠️ Iltimos, <b>o'zingizning</b> kontaktingizni yuboring."
PHONE_TAKEN = "⚠️ Bu telefon raqam boshqa hisobga bog'langan. Yordam uchun: @{tech}"

SUBSCRIBE = (
    "📢 <b>Bir qadam qoldi!</b>\n\n"
    "Botdan foydalanish uchun kanallarimizga obuna bo'ling:\n\n"
    "{sotish} <b>Sotish kanali</b> — @{sotish_username}\n"
    "{hadiya} <b>Hadiya kanali</b> — @{hadiya_username}\n\n"
    "Obuna bo'lgach, <b>«✅ Tekshirish»</b> tugmasini bosing."
)
SUBSCRIBE_MISSING = "Hali barcha kanallarga obuna bo'lmagansiz"

REGISTERED = (
    "🎉 <b>Tabriklaymiz, ro'yxatdan o'tdingiz!</b>\n\n"
    "🆔 Raqamingiz: <b>#{number}</b>\n"
    "Endi e'lon joylashingiz va bozorni ko'rishingiz mumkin."
)

MAIN_MENU = (
    "🏠 <b>Asosiy menyu</b>\n\n"
    "💰 Balans: <b>{balance} so'm</b>\n"
    "🏆 Ball: <b>{score}</b>\n\n"
    "Kerakli bo'limni tanlang:"
)

HELP = (
    "ℹ️ <b>Yordam</b>\n\n"
    "<b>Buyruqlar</b>\n"
    "/start — asosiy menyu\n"
    "/reklama — yangi e'lon joylash\n"
    "/balans — balans va hisobni to'ldirish\n"
    "/elonlarim — mening e'lonlarim\n"
    "/konkurs — konkurs va reyting\n"
    "/cancel — joriy amalni bekor qilish\n"
    "/help — shu yordam\n\n"
    "<b>Qanday ishlaydi?</b>\n"
    "1️⃣ Hisobingizni to'ldiring (karta orqali, chek yuborasiz)\n"
    "2️⃣ E'lon joylang — rasm, zot, yosh, manzil, narx\n"
    "3️⃣ Admin tekshiradi va kanalga joylaydi\n"
    "4️⃣ Mushuk sotilgach, «Sotildi» tugmasini bosing\n\n"
    "🎁 Hadiya e'lonlari — <b>bepul</b>.\n"
    "🌐 Web App'da qulay bozor, filtrlar va reyting bor."
)

ABOUT = (
    "🐾 <b>UzbekCats haqida</b>\n\n"
    "O'zbekistondagi mushuk sevuvchilar uchun bozor: sotish, hadiya qilish va "
    "mehribon egasini topish.\n\n"
    "📢 Sotish kanali: @{sotish}\n"
    "🎁 Hadiya kanali: @{hadiya}\n\n"
    "👨‍💼 Bosh admin: @{main_admin} · {main_phone}\n"
    "👨‍💻 Texnik admin: @{tech} · {tech_phone}"
)

UNKNOWN_MESSAGE = (
    "🤔 Bu xabarni tushunmadim.\n\n"
    "Quyidagi menyudan foydalaning yoki /help ni bosing."
)

# --- E'lon ---
AD_TYPE = "📝 <b>Yangi e'lon</b>\n\nQanday e'lon joylamoqchisiz?"
AD_PRICES = (
    "💰 <b>Sotish e'loni narxlari</b>\n\n"
    "E'lon kanalga bir marta joylanadi va mushuk sotilguncha turadi.\n\n"
    "{prices}\n\n"
    "💳 Balansingiz: <b>{balance} so'm</b>\n\n"
    "👇 Nechta mushuk sotmoqchisiz?"
)
AD_NOT_ENOUGH = (
    "⚠️ <b>Mablag' yetarli emas</b>\n\n"
    "Kerak: <b>{price} so'm</b>\n"
    "Balansingiz: <b>{balance} so'm</b>\n"
    "Yetishmayapti: <b>{missing} so'm</b>\n\n"
    "Hisobni to'ldirib, qayta urinib ko'ring."
)
AD_MEDIA_TYPE = "📸 <b>Media turi</b>\n\nMushukni qanday ko'rsatasiz?"
AD_SEND_PHOTOS = "🖼 <b>{max} tagacha rasm yuboring.</b>\n\nYorug' joyda, tiniq tushirilgan rasmlar tezroq sotiladi ✨"
AD_SEND_VIDEO = "🎬 <b>Video yuboring</b> ({sec} soniyagacha)."
AD_PHOTO_OK = "✅ {n}/{max} rasm qabul qilindi."
AD_VIDEO_OK = "✅ Video qabul qilindi."
AD_WRONG_MEDIA = "⚠️ Iltimos, {kind} yuboring."
AD_VIDEO_LONG = "⚠️ Video {sec} soniyadan oshmasin."
AD_BREED = "🐱 <b>{i}-mushuk</b> · zotini tanlang:"
AD_BREED_CUSTOM = "✏️ <b>{i}-mushuk</b> · zotini yozing:"
AD_AGE = "🎂 <b>{i}-mushuk</b> · yoshini tanlang:"
AD_HEALTH = "❤️ <b>{i}-mushuk</b> · sog'lig'i:"
AD_GENDER = "⚧ <b>{i}-mushuk</b> · jinsi:"
AD_BREEDING = "🧬 <b>{i}-mushuk</b> · nasl olish mumkinmi?"
AD_REGION = "📍 <b>Manzil</b> · viloyatni tanlang:"
AD_PHONE = "📞 <b>Aloqa uchun telefon raqam</b>\n\nMasalan: <code>+998901234567</code>"
AD_PHONE_BAD = "⚠️ Raqam formati noto'g'ri. Masalan: <code>+998901234567</code>"
AD_CURRENCY = "💱 <b>Valyutani tanlang:</b>"
AD_PRICE = "💵 <b>Mushuk narxini kiriting</b> (faqat raqam):"
AD_PRICE_BAD = "⚠️ Faqat raqam kiriting, masalan: <code>1500000</code>"
AD_SUBMITTED = (
    "✅ <b>E'loningiz qabul qilindi!</b>\n\n"
    "Admin tekshiruvidan so'ng kanalga joylanadi. Natija haqida shu yerda xabar beramiz."
)
AD_APPROVED = "🎉 <b>E'loningiz tasdiqlandi va joylandi!</b>\n\nMushuk {action}, quyidagi tugmani bosing."
AD_REJECTED = "❌ <b>E'loningiz rad etildi.</b>\n\nSabab: {reason}"
AD_REFUNDED = "\n\n💸 Hisobingizga <b>{amount} so'm</b> qaytarildi."
NO_ADS = "📭 Sizda hali e'lonlar yo'q.\n\nBirinchi e'loningizni joylang — bu bir daqiqa vaqt oladi!"

# --- To'lov ---
TOPUP_MENU = "💳 <b>Hisobni to'ldirish</b>\n\n💰 Joriy balans: <b>{balance} so'm</b>\n\nQaysi usul qulay?"
TOPUP_AMOUNT = (
    "💳 <b>Qancha summa to'ldirasiz?</b>\n\n"
    "Summani raqamda yozing yoki tanlang (kamida {min} so'm):"
)
TOPUP_AMOUNT_BAD = "⚠️ Summa {min} so'mdan {max} so'mgacha bo'lishi kerak."
TOPUP_NO_CARD = "⚠️ Hozircha to'lov kartasi sozlanmagan. Admin bilan bog'laning: @{tech}"
TOPUP_INSTRUCTIONS = (
    "💳 <b>To'lov ma'lumotlari</b>\n\n"
    "Karta: <code>{card}</code>\n"
    "Egasi: <b>{holder}</b>\n"
    "Summa: <b>{amount} so'm</b>\n\n"
    "⏳ <b>{minutes} daqiqa</b> ichida aynan shu summani o'tkazing va "
    "<b>chek rasmini</b> shu yerga yuboring 👇"
)
TOPUP_SEND_RECEIPT = "🧾 Iltimos, to'lov chekini <b>rasm</b> ko'rinishida yuboring."
TOPUP_RECEIPT_OK = (
    "✅ <b>Chek qabul qilindi!</b>\n\n"
    "Admin tekshirib, odatda 5–30 daqiqada tasdiqlaydi. Tasdiqlangach, xabar beramiz."
)
TOPUP_PAID = "✅ <b>To'lov tasdiqlandi!</b>\n\nHisobingizga <b>{amount} so'm</b> qo'shildi.\n💰 Balans: <b>{balance} so'm</b>"
TOPUP_REJECTED = "❌ <b>To'lovingiz tasdiqlanmadi.</b>\n\nSabab: {reason}\n\nSavollar bo'lsa: @{tech}"

# --- Konkurs ---
KONKURS = (
    "🏆 <b>Konkurs</b>\n\n"
    "Do'stlaringizni taklif qiling — har bir yangi foydalanuvchi uchun <b>+1 ball</b>.\n"
    "Eng ko'p ball to'plagan 10 kishi g'olib bo'ladi!\n\n"
    "⭐️ Ballaringiz: <b>{score}</b>\n"
    "👥 Takliflaringiz: <b>{refs}</b>\n"
    "{rank}"
    "\n🔗 Sizning havolangiz:\n<code>{link}</code>"
)
SHARE_TEXT = "🐾 UzbekCats — mushuklar bozori! Qo'shiling:"


def fmt(template: str, **kwargs: object) -> str:
    base = {
        "tech": settings.tech_admin_username,
        "tech_phone": settings.tech_admin_phone,
        "main_admin": settings.main_admin_username,
        "main_phone": settings.main_admin_phone,
        "sotish": settings.channel_sotish_username,
        "hadiya": settings.channel_hadiya_username,
    }
    base.update(kwargs)
    return template.format(**base)
