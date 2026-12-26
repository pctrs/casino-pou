"""Игровая логика и SQLite. Бот и Mini App работают только через этот модуль."""
import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

DAILY_POINTS = 25
DAILY_COOLDOWN = timedelta(hours=24)
WHEEL_COOLDOWN = timedelta(hours=1)
WHEEL_PRIZES = [0, 5, 10, 15, 25, 50]
GIFT_CHANCE = 0.15
# Названия совпадают с теми, что уже записаны в таблице gifts.
GIFTS = ["💎 Алмаз", "👑 Корона", "🐸 Поу", "🌟 Звезда", "🎁 Сюрприз"]

_random = random.SystemRandom()


class Cooldown(Exception):
    def __init__(self, seconds: int):
        super().__init__(seconds)
        self.seconds = seconds


def now() -> datetime:
    return datetime.now(timezone.utc)


def _seconds_left(last: str | None, cooldown: timedelta, current: datetime) -> int:
    if not last:
        return 0
    left = datetime.fromisoformat(last) + cooldown - current
    return max(0, -int(-left.total_seconds() // 1))


class Database:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        setup = sqlite3.connect(path)
        setup.execute("PRAGMA journal_mode=WAL")
        setup.close()
        with self._connect(write=True) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    points INTEGER DEFAULT 0,
                    last_daily TEXT,
                    last_wheel TEXT
                )""")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS gifts (
                    user_id INTEGER,
                    gift TEXT,
                    amount INTEGER DEFAULT 1,
                    PRIMARY KEY (user_id, gift)
                )""")

    @contextmanager
    def _connect(self, write: bool = False):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            # IMMEDIATE берёт блокировку записи до проверки таймера,
            # поэтому два одновременных запроса не получат бонус дважды.
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def register(self, user_id: int, name: str) -> None:
        with self._connect(write=True) as conn:
            conn.execute(
                "INSERT INTO users (user_id, username) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username",
                (user_id, name),
            )

    def claim_daily(self, user_id: int) -> int:
        with self._connect(write=True) as conn:
            current = now()
            (last,) = conn.execute(
                "SELECT last_daily FROM users WHERE user_id=?", (user_id,)
            ).fetchone()
            left = _seconds_left(last, DAILY_COOLDOWN, current)
            if left:
                raise Cooldown(left)
            conn.execute(
                "UPDATE users SET points=points+?, last_daily=? WHERE user_id=?",
                (DAILY_POINTS, current.isoformat(), user_id),
            )
        return DAILY_POINTS

    def spin_wheel(self, user_id: int) -> tuple[int, str | None]:
        with self._connect(write=True) as conn:
            current = now()
            (last,) = conn.execute(
                "SELECT last_wheel FROM users WHERE user_id=?", (user_id,)
            ).fetchone()
            left = _seconds_left(last, WHEEL_COOLDOWN, current)
            if left:
                raise Cooldown(left)
            prize = _random.choice(WHEEL_PRIZES)
            gift = _random.choice(GIFTS) if _random.random() < GIFT_CHANCE else None
            if gift:
                conn.execute(
                    "INSERT INTO gifts (user_id, gift, amount) VALUES (?, ?, 1) "
                    "ON CONFLICT(user_id, gift) DO UPDATE SET amount=amount+1",
                    (user_id, gift),
                )
            conn.execute(
                "UPDATE users SET points=points+?, last_wheel=? WHERE user_id=?",
                (prize, current.isoformat(), user_id),
            )
        return prize, gift

    def profile(self, user_id: int) -> dict:
        with self._connect() as conn:
            name, points, last_daily, last_wheel = conn.execute(
                "SELECT username, points, last_daily, last_wheel FROM users WHERE user_id=?",
                (user_id,),
            ).fetchone()
            collection = dict(
                conn.execute(
                    "SELECT gift, amount FROM gifts WHERE user_id=? ORDER BY gift",
                    (user_id,),
                ).fetchall()
            )
            (rank,) = conn.execute(
                "SELECT COUNT(*) + 1 FROM users "
                "WHERE points > ? OR (points = ? AND user_id < ?)",
                (points, points, user_id),
            ).fetchone()
            (players,) = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        current = now()
        return {
            "name": name,
            "points": points,
            "rank": rank,
            "players": players,
            "daily_left": _seconds_left(last_daily, DAILY_COOLDOWN, current),
            "wheel_left": _seconds_left(last_wheel, WHEEL_COOLDOWN, current),
            "collection": collection,
        }

    def top(self, limit: int = 10) -> list[tuple[int, str, int]]:
        with self._connect() as conn:
            return conn.execute(
                "SELECT user_id, username, points FROM users "
                "ORDER BY points DESC, user_id LIMIT ?",
                (limit,),
            ).fetchall()
