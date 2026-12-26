"""API Mini App и раздача статики."""
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiohttp import web

from . import db as game
from .db import Cooldown, Database

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
INIT_DATA_MAX_AGE = timedelta(hours=24)
RATE_LIMIT, RATE_WINDOW = 30, 10.0  # запросов на игрока за 10 секунд

DB = web.AppKey("db", Database)
TOKEN = web.AppKey("token", str)
HITS = web.AppKey("hits", dict)

CSP = (
    "default-src 'self'; script-src 'self' https://telegram.org; "
    "style-src 'self'; img-src 'self' data:; "
    "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"
)


def fail(status: int, error: str, **extra) -> web.Response:
    return web.json_response({"error": error, **extra}, status=status)


def authenticate(request: web.Request) -> int | web.Response:
    """Проверяет подпись initData и возвращает id игрока."""
    token = request.app[TOKEN]
    if not token:
        return fail(503, "BOT_TOKEN не настроен на сервере")
    scheme, _, raw = request.headers.get("Authorization", "").partition(" ")
    if scheme != "tma" or not raw:
        return fail(401, "Откройте приложение через Telegram")
    try:
        data = safe_parse_webapp_init_data(token, raw)
    except ValueError:
        return fail(401, "Не удалось подтвердить вход через Telegram")
    age = datetime.now(timezone.utc) - data.auth_date
    if data.user is None or not -timedelta(minutes=5) < age < INIT_DATA_MAX_AGE:
        return fail(401, "Сессия устарела, откройте приложение заново")

    user_id = data.user.id
    hits = request.app[HITS]
    current = time.monotonic()
    recent = [t for t in hits.get(user_id, []) if current - t < RATE_WINDOW]
    if len(recent) >= RATE_LIMIT:
        return fail(429, "Слишком много запросов, подождите немного")
    hits[user_id] = [*recent, current]

    request.app[DB].register(user_id, data.user.username or data.user.first_name)
    return user_id


def state(db: Database, user_id: int) -> dict:
    profile = db.profile(user_id)
    owned = profile.pop("collection")
    return {
        **profile,
        "gifts": [{"name": name, "amount": owned.get(name, 0)} for name in game.GIFTS],
        "rules": {
            "daily_points": game.DAILY_POINTS,
            "wheel_prizes": game.WHEEL_PRIZES,
            "gift_chance": game.GIFT_CHANCE,
        },
    }


# Клиент не передаёт ни очков, ни призов: всё решает сервер.
async def get_state(request):
    user_id = authenticate(request)
    if isinstance(user_id, web.Response):
        return user_id
    return web.json_response(state(request.app[DB], user_id))


async def post_daily(request):
    user_id = authenticate(request)
    if isinstance(user_id, web.Response):
        return user_id
    db = request.app[DB]
    try:
        points = db.claim_daily(user_id)
    except Cooldown as wait:
        return fail(409, "Бонус уже получен", retry_after=wait.seconds)
    return web.json_response({"points_won": points, "state": state(db, user_id)})


async def post_wheel(request):
    user_id = authenticate(request)
    if isinstance(user_id, web.Response):
        return user_id
    db = request.app[DB]
    try:
        prize, gift = db.spin_wheel(user_id)
    except Cooldown as wait:
        return fail(409, "Колесо ещё перезаряжается", retry_after=wait.seconds)
    return web.json_response({"prize": prize, "gift": gift, "state": state(db, user_id)})


async def get_top(request):
    user_id = authenticate(request)
    if isinstance(user_id, web.Response):
        return user_id
    # Telegram id других игроков наружу не отдаём.
    players = [
        {"name": name or "Игрок", "points": points, "me": row_id == user_id}
        for row_id, name, points in request.app[DB].top()
    ]
    return web.json_response({"players": players})


async def health(request):
    if not request.app[TOKEN]:
        return fail(503, "BOT_TOKEN не настроен")
    return web.json_response({"ok": True})


async def index(request):
    return web.FileResponse(WEB_DIR / "index.html")


async def headers(request, response):
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = (
        "no-store" if request.path.startswith("/api/") else "no-cache"
    )


def create_app(db: Database, token: str | None) -> web.Application:
    app = web.Application(client_max_size=16 * 1024)
    app[DB], app[TOKEN], app[HITS] = db, token or "", {}
    app.on_response_prepare.append(headers)
    app.add_routes(
        [
            web.get("/", index),
            web.get("/health", health),
            web.get("/api/state", get_state),
            web.get("/api/top", get_top),
            web.post("/api/daily", post_daily),
            web.post("/api/wheel", post_wheel),
            web.static("/static", WEB_DIR),
        ]
    )
    return app
