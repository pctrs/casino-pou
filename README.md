# POU CASINO

Telegram-бот и Mini App с виртуальными очками. Платежей, ставок и вывода нет.

## Переменные

| Имя | Значение |
| --- | --- |
| `BOT_TOKEN` | токен от @BotFather, только в переменных Railway |
| `DATABASE_PATH` | `/data/pou_casino.db` (Volume смонтирован в `/data`) |
| `WEBAPP_URL` | необязательно; по умолчанию `https://$RAILWAY_PUBLIC_DOMAIN` |

## Railway

Один сервис, одна реплика: бот (polling) и веб-сервер работают в одном процессе.
Нужны Volume в `/data` и публичный домен. Сборка и проверка `/health` описаны в `railway.json`.

Кнопку меню «Играть» бот ставит сам при запуске. Вручную: @BotFather → `/setmenubutton`
→ выбрать бота → URL `https://<домен сервиса>`.

## Локально

    pip install -r requirements.txt
    BOT_TOKEN=... python main.py     # BOT_POLLING=0 — только веб
    python -m unittest discover -s tests -t .
