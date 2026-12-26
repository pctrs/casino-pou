"""Один процесс: веб-сервер Mini App и polling бота в общем цикле asyncio."""
import asyncio
import logging
import os
import signal

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiohttp import web

from casino.bot import build_dispatcher, setup_telegram
from casino.db import Database
from casino.web import create_app

log = logging.getLogger("pou_casino")


def public_url() -> str | None:
    if url := os.getenv("WEBAPP_URL"):
        return url
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN")
    return f"https://{domain}" if domain else None


async def wait_for_stop() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = os.getenv("BOT_TOKEN")
    db = Database(os.getenv("DATABASE_PATH", "pou_casino.db"))

    runner = web.AppRunner(create_app(db, token))
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Mini App слушает порт %s", port)

    try:
        # BOT_POLLING=0 запускает только веб (для локальной проверки).
        if not token:
            log.error("BOT_TOKEN не задан: бот не запущен, /health отвечает 503")
            await wait_for_stop()
        elif os.getenv("BOT_POLLING", "1") == "0":
            await wait_for_stop()
        else:
            bot = Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
            url = public_url()
            async with bot:
                await setup_telegram(bot, url)
                await build_dispatcher(db, url).start_polling(bot)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
