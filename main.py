
import os
import sqlite3
import random
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

TOKEN = os.getenv("BOT_TOKEN")
DB_PATH = os.getenv("DATABASE_PATH", "pou_casino.db")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is not configured")

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

conn = sqlite3.connect(DB_PATH)
conn.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    points INTEGER DEFAULT 0,
    last_daily TEXT,
    last_wheel TEXT
)
""")
conn.execute("""
CREATE TABLE IF NOT EXISTS gifts (
    user_id INTEGER,
    gift TEXT,
    amount INTEGER DEFAULT 1,
    PRIMARY KEY (user_id, gift)
)
""")
conn.commit()

GIFTS = ["💎 Алмаз", "👑 Корона", "🐸 Поу", "🌟 Звезда", "🎁 Сюрприз"]

def now():
    return datetime.now(timezone.utc)

def register(user):
    conn.execute(
        "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
        (user.id, user.username or user.first_name)
    )
    conn.execute(
        "UPDATE users SET username=? WHERE user_id=?",
        (user.username or user.first_name, user.id)
    )
    conn.commit()

def menu():
    kb = InlineKeyboardBuilder()
    kb.button(text="👤 Профиль", callback_data="profile")
    kb.button(text="🎁 Ежедневный бонус", callback_data="daily")
    kb.button(text="🎡 Колесо удачи", callback_data="wheel")
    kb.button(text="🧸 Коллекция", callback_data="collection")
    kb.button(text="🏆 Топ игроков", callback_data="top")
    kb.adjust(2, 1, 2)
    return kb.as_markup()

@dp.message(Command("start"))
async def start(message: Message):
    register(message.from_user)
    await message.answer(
        "💜 <b>POU CASINO</b> 💛\n\n"
        "Добро пожаловать в игровой мир!\n"
        "Собирай очки, получай подарки и соревнуйся с игроками.\n\n"
        "Выбирай действие:",
        reply_markup=menu()
    )

@dp.message(Command("menu"))
async def command_menu(message: Message):
    register(message.from_user)
    await message.answer("💜 Главное меню:", reply_markup=menu())

@dp.callback_query(F.data == "profile")
async def profile(call: CallbackQuery):
    register(call.from_user)
    row = conn.execute(
        "SELECT points FROM users WHERE user_id=?",
        (call.from_user.id,)
    ).fetchone()
    gifts = conn.execute(
        "SELECT SUM(amount) FROM gifts WHERE user_id=?",
        (call.from_user.id,)
    ).fetchone()[0] or 0
    await call.message.edit_text(
        f"👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
        f"Игрок: {call.from_user.first_name}\n"
        f"⭐ Очки: {row[0]}\n"
        f"🎁 Подарков: {gifts}",
        reply_markup=menu()
    )
    await call.answer()

@dp.callback_query(F.data == "daily")
async def daily(call: CallbackQuery):
    register(call.from_user)
    row = conn.execute(
        "SELECT last_daily FROM users WHERE user_id=?",
        (call.from_user.id,)
    ).fetchone()
    current = now()

    if row[0]:
        last = datetime.fromisoformat(row[0])
        if current - last < timedelta(hours=24):
            left = timedelta(hours=24) - (current - last)
            hours = int(left.total_seconds() // 3600)
            minutes = int((left.total_seconds() % 3600) // 60)
            await call.answer(
                f"Бонус уже получен! Осталось {hours} ч. {minutes} мин.",
                show_alert=True
            )
            return

    conn.execute(
        "UPDATE users SET points=points+25, last_daily=? WHERE user_id=?",
        (current.isoformat(), call.from_user.id)
    )
    conn.commit()
    await call.message.edit_text(
        "🎁 <b>ЕЖЕДНЕВНЫЙ БОНУС!</b>\n\n"
        "Ты получил +25 ⭐ очков!",
        reply_markup=menu()
    )
    await call.answer("Бонус начислен!")

@dp.callback_query(F.data == "wheel")
async def wheel(call: CallbackQuery):
    register(call.from_user)
    row = conn.execute(
        "SELECT last_wheel FROM users WHERE user_id=?",
        (call.from_user.id,)
    ).fetchone()
    current = now()

    if row[0]:
        last = datetime.fromisoformat(row[0])
        if current - last < timedelta(hours=1):
            left = timedelta(hours=1) - (current - last)
            minutes = int(left.total_seconds() // 60)
            await call.answer(
                f"Колесо перезаряжается! Осталось {minutes} мин.",
                show_alert=True
            )
            return

    prize = random.choice([0, 5, 10, 15, 25, 50])
    gift_text = ""

    if random.random() < 0.15:
        gift = random.choice(GIFTS)
        conn.execute("""
            INSERT INTO gifts (user_id, gift, amount)
            VALUES (?, ?, 1)
            ON CONFLICT(user_id, gift)
            DO UPDATE SET amount=amount+1
        """, (call.from_user.id, gift))
        gift_text = f"\n\n🎁 Дополнительный подарок: {gift}"

    conn.execute(
        "UPDATE users SET points=points+?, last_wheel=? WHERE user_id=?",
        (prize, current.isoformat(), call.from_user.id)
    )
    conn.commit()

    await call.message.edit_text(
        "🎡 <b>КОЛЕСО УДАЧИ</b>\n\n"
        f"Твой результат: +{prize} ⭐ очков!"
        f"{gift_text}\n\n"
        "Следующее вращение будет доступно через час.",
        reply_markup=menu()
    )
    await call.answer("Колесо остановилось!")

@dp.callback_query(F.data == "collection")
async def collection(call: CallbackQuery):
    register(call.from_user)
    rows = conn.execute(
        "SELECT gift, amount FROM gifts WHERE user_id=? ORDER BY gift",
        (call.from_user.id,)
    ).fetchall()

    if rows:
        result = "\n".join(f"{gift} × {amount}" for gift, amount in rows)
    else:
        result = "Пока коллекция пуста. Попробуй колесо удачи!"

    await call.message.edit_text(
        f"🧸 <b>ТВОЯ КОЛЛЕКЦИЯ</b>\n\n{result}",
        reply_markup=menu()
    )
    await call.answer()

@dp.callback_query(F.data == "top")
async def top(call: CallbackQuery):
    rows = conn.execute(
        "SELECT username, points FROM users ORDER BY points DESC LIMIT 10"
    ).fetchall()

    result = "\n".join(
        f"{i}. {name or 'Игрок'} — ⭐ {points}"
        for i, (name, points) in enumerate(rows, 1)
    )
    await call.message.edit_text(
        f"🏆 <b>ТОП-10 ИГРОКОВ</b>\n\n{result or 'Пока нет игроков.'}",
        reply_markup=menu()
    )
    await call.answer()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
