"""UzbekCats — bitta jarayonda Telegram bot (polling) va FastAPI (uvicorn).

Ishga tushirish:  python main.py

* Umumiy DB pool va bitta Bot obyekti ikkala qism uchun.
* Bot yoki API kutilmaganda to'xtasa, jarayon xato kodi bilan chiqadi —
  Railway (restartPolicy ON_FAILURE) uni avtomatik qayta ishga tushiradi.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys

import uvicorn

from uzbekcats.config import settings


def setup_logging() -> None:
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
    for noisy in ("aiogram.event", "telethon", "httpx", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


logger = logging.getLogger("uzbekcats")


class Runtime:
    """Holat ma'lumotlari (/api/health uchun)."""

    polling = False


async def run() -> int:
    problems = settings.validate()
    if problems:
        for problem in problems:
            logger.critical("Sozlama xatosi: %s", problem)
        logger.critical("Railway → Variables bo'limida BOT_TOKEN va DATABASE_URL ni o'rnating. Bot to'xtatildi.")
        return 2

    # Import shu yerda — BOT_TOKEN tekshiruvidan keyin
    from aiogram.exceptions import TelegramUnauthorizedError

    from uzbekcats.api.app import create_app
    from uzbekcats.bot.setup import configure_bot, create_bot, create_dispatcher
    from uzbekcats.db import db
    from uzbekcats.services.userbot import userbot

    bot = create_bot()
    try:
        me = await bot.get_me()
    except TelegramUnauthorizedError:
        logger.critical("BOT_TOKEN noto'g'ri yoki bekor qilingan (revoke). @BotFather'dan yangisini oling.")
        await bot.session.close()
        return 2
    logger.info("Bot: @%s (id=%s)", me.username, me.id)

    try:
        await db.connect()
    except Exception:
        logger.critical("Ma'lumotlar bazasiga ulanib bo'lmadi — DATABASE_URL ni tekshiring", exc_info=True)
        await bot.session.close()
        return 3

    runtime = Runtime()
    dp = create_dispatcher()
    app = create_app(bot, runtime)
    server = uvicorn.Server(uvicorn.Config(
        app, host="0.0.0.0", port=settings.port, log_level="info", proxy_headers=True,
        forwarded_allow_ips="*", access_log=False,
    ))
    server.install_signal_handlers = lambda: None  # signallarni o'zimiz boshqaramiz

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))

    async def polling() -> None:
        await configure_bot(bot)
        # Webhook o'rnatilgan bo'lsa polling ishlamaydi — o'chiramiz (kutib turgan update'lar saqlanadi)
        await bot.delete_webhook(drop_pending_updates=False)
        runtime.polling = True
        logger.info("Bot polling boshlandi")
        try:
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), handle_signals=False,
                                   close_bot_session=False)
        finally:
            runtime.polling = False

    await userbot.start_from_db(bot)

    tasks = {
        asyncio.create_task(polling(), name="bot"),
        asyncio.create_task(server.serve(), name="api"),
        asyncio.create_task(stop.wait(), name="signal"),
    }
    logger.info("API http://0.0.0.0:%s  ·  Web App: %s", settings.port, settings.webapp_url)
    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

    exit_code = 0
    for task in done:
        if task.get_name() == "signal":
            logger.info("To'xtatish signali olindi")
            continue
        exc = task.exception()
        logger.critical("'%s' kutilmaganda to'xtadi: %r — qayta ishga tushirish kerak", task.get_name(), exc,
                        exc_info=exc)
        exit_code = 1

    # --- tartibli to'xtatish ---
    server.should_exit = True
    try:
        await dp.stop_polling()
    except RuntimeError:
        pass
    for task in tasks:
        if not task.done():
            task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await userbot.stop()
    await bot.session.close()
    await db.close()
    logger.info("To'xtatildi (kod %s)", exit_code)
    return exit_code


if __name__ == "__main__":
    setup_logging()
    try:
        sys.exit(asyncio.run(run()))
    except KeyboardInterrupt:
        sys.exit(0)
