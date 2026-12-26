"""Обработчики Telegram-бота."""
import html
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .db import Cooldown, Database

log = logging.getLogger(__name__)


def display_name(user) -> str:
    return user.username or user.first_name


def menu(webapp_url: str | None, private: bool):
    kb = InlineKeyboardBuilder()
    # Telegram разрешает web_app-кнопки только в личных чатах.
    show_app = bool(webapp_url) and private
    if show_app:
        kb.button(text="🎰 Открыть POU CASINO", web_app=WebAppInfo(url=webapp_url))
    kb.button(text="👤 Профиль", callback_data="profile")
    kb.button(text="🎁 Ежедневный бонус", callback_data="daily")
    kb.button(text="🎡 Колесо удачи", callback_data="wheel")
    kb.button(text="🧸 Коллекция", callback_data="collection")
    kb.button(text="🏆 Топ игроков", callback_data="top")
    kb.adjust(*([1] if show_app else []), 2, 1, 2)
    return kb.as_markup()


def format_left(seconds: int) -> str:
    minutes = -(-seconds // 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} ч. {minutes} мин." if hours else f"{minutes} мин."


def build_dispatcher(db: Database, webapp_url: str | None) -> Dispatcher:
    dp = Dispatcher()

    def markup(message: Message):
        return menu(webapp_url, message.chat.type == "private")

    async def show(call: CallbackQuery, text: str):
        try:
            await call.message.edit_text(text, reply_markup=markup(call.message))
        except TelegramBadRequest as error:
            # Повторное нажатие той же кнопки: текст не изменился.
            if "message is not modified" not in str(error):
                raise

    def register(user):
        db.register(user.id, display_name(user))

    @dp.message(Command("start"))
    async def start(message: Message):
        register(message.from_user)
        await message.answer(
            "💜 <b>POU CASINO</b> 💛\n\n"
            "Добро пожаловать в игровой мир!\n"
            "Собирай очки, получай подарки и соревнуйся с игроками.\n"
            "Очки виртуальные: их нельзя купить или вывести.\n\n"
            "Выбирай действие:",
            reply_markup=markup(message),
        )

    @dp.message(Command("menu"))
    async def command_menu(message: Message):
        register(message.from_user)
        await message.answer("💜 Главное меню:", reply_markup=markup(message))

    @dp.callback_query(F.data == "profile")
    async def profile(call: CallbackQuery):
        register(call.from_user)
        data = db.profile(call.from_user.id)
        await show(
            call,
            f"👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
            f"Игрок: {html.escape(call.from_user.first_name)}\n"
            f"⭐ Очки: {data['points']}\n"
            f"🎁 Подарков: {sum(data['collection'].values())}\n"
            f"🏆 Место: {data['rank']} из {data['players']}",
        )
        await call.answer()

    @dp.callback_query(F.data == "daily")
    async def daily(call: CallbackQuery):
        register(call.from_user)
        try:
            points = db.claim_daily(call.from_user.id)
        except Cooldown as wait:
            await call.answer(
                f"Бонус уже получен! Осталось {format_left(wait.seconds)}",
                show_alert=True,
            )
            return
        await show(call, f"🎁 <b>ЕЖЕДНЕВНЫЙ БОНУС!</b>\n\nТы получил +{points} ⭐ очков!")
        await call.answer("Бонус начислен!")

    @dp.callback_query(F.data == "wheel")
    async def wheel(call: CallbackQuery):
        register(call.from_user)
        try:
            prize, gift = db.spin_wheel(call.from_user.id)
        except Cooldown as wait:
            await call.answer(
                f"Колесо перезаряжается! Осталось {format_left(wait.seconds)}",
                show_alert=True,
            )
            return
        gift_text = f"\n\n🎁 Дополнительный подарок: {gift}" if gift else ""
        await show(
            call,
            f"🎡 <b>КОЛЕСО УДАЧИ</b>\n\nТвой результат: +{prize} ⭐ очков!{gift_text}\n\n"
            "Следующее вращение будет доступно через час.",
        )
        await call.answer("Колесо остановилось!")

    @dp.callback_query(F.data == "collection")
    async def collection(call: CallbackQuery):
        register(call.from_user)
        owned = db.profile(call.from_user.id)["collection"]
        result = (
            "\n".join(f"{gift} × {amount}" for gift, amount in owned.items())
            or "Пока коллекция пуста. Попробуй колесо удачи!"
        )
        await show(call, f"🧸 <b>ТВОЯ КОЛЛЕКЦИЯ</b>\n\n{result}")
        await call.answer()

    @dp.callback_query(F.data == "top")
    async def top(call: CallbackQuery):
        register(call.from_user)
        result = "\n".join(
            f"{place}. {html.escape(name or 'Игрок')} — ⭐ {points}"
            for place, (_, name, points) in enumerate(db.top(), 1)
        )
        await show(call, f"🏆 <b>ТОП-10 ИГРОКОВ</b>\n\n{result}")
        await call.answer()

    return dp


async def setup_telegram(bot: Bot, webapp_url: str | None) -> None:
    """Команды и кнопка меню. Ошибка здесь не должна останавливать бота."""
    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Запустить POU CASINO"),
                BotCommand(command="menu", description="Главное меню"),
            ]
        )
        if webapp_url:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="Играть", web_app=WebAppInfo(url=webapp_url)
                )
            )
            log.info("Кнопка меню открывает %s", webapp_url)
    except TelegramAPIError as error:
        log.warning("Не удалось настроить меню бота: %s", error)
