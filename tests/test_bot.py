import datetime
import os
import tempfile
import unittest

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.types import Update

from casino.bot import build_dispatcher
from casino.db import Database


class FakeSession(BaseSession):
    """Вместо Telegram записывает вызовы бота."""

    def __init__(self):
        super().__init__()
        self.calls = []

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        pass


USER = {"id": 7, "is_bot": False, "first_name": "<Лев>"}
MESSAGE = {
    "message_id": 1,
    "date": int(datetime.datetime.now().timestamp()),
    "chat": {"id": 7, "type": "private"},
    "from": USER,
    "text": "/start",
}


class BotTest(unittest.IsolatedAsyncioTestCase):
    async def test_start_and_buttons(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(os.path.join(directory, "bot.db"))
            session = FakeSession()
            bot = Bot("123456:TEST", session=session, default=DefaultBotProperties(parse_mode="HTML"))
            dp = build_dispatcher(db, "https://example.test")

            await dp.feed_update(bot, Update.model_validate({"update_id": 1, "message": MESSAGE}))
            buttons = session.calls[-1].reply_markup.inline_keyboard
            self.assertEqual(buttons[0][0].web_app.url, "https://example.test")

            for number, data in enumerate(["daily", "daily", "wheel", "profile", "collection", "top"], 2):
                call = {"id": str(number), "from": USER, "chat_instance": "x", "data": data, "message": MESSAGE}
                await dp.feed_update(bot, Update.model_validate({"update_id": number, "callback_query": call}))

            texts = [getattr(c, "text", "") or "" for c in session.calls]
            self.assertTrue(any("Бонус уже получен" in t for t in texts))
            self.assertTrue(any("&lt;Лев&gt;" in t for t in texts))
            self.assertLessEqual(25, db.profile(7)["points"])


if __name__ == "__main__":
    unittest.main()
