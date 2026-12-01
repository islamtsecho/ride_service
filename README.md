# RideGo — сервис заказа поездок

Веб-сервис для заказа поездок с ролями «пассажир» и «водитель», JWT-авторизацией и обновлениями в реальном времени (SSE).

## Стек

- Python 3.10+
- FastAPI + Uvicorn
- SQLAlchemy + SQLite
- JWT (python-jose) + bcrypt
- SSE (sse-starlette)
- Frontend: HTML + CSS + нативный JS (без фреймворков)

## Быстрый старт (Windows)

```powershell
cd ride_service

# Установка зависимостей
python -m pip install -r requirements.txt

# Запуск сервера
python -m uvicorn main:app --reload --port 8000
```

Открой в браузере: **http://127.0.0.1:8000**

> Если `python` не находится — установи Python с [python.org](https://www.python.org/downloads/)  
> и поставь галочку **«Add Python to PATH»**.

## Быстрый старт (Linux / macOS)

```bash
cd ride_service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

## Как пользоваться

1. Зарегистрируй **пассажира** и **водителя** (в разных вкладках браузера).
2. Войди как пассажир → создай заказ (откуда, куда, цена).
3. Войди как водитель → увидишь заказ, откликнись (своя цена + время подачи).
4. У пассажира появится отклик → выбери водителя.
5. Водитель получит уведомление → заверши поездку.

## Возможности

| Кто | Что может |
|-----|-----------|
| Пассажир | Создавать заказ, видеть отклики в реальном времени, выбирать водителя, отменять заказ |
| Водитель | Видеть новые заказы, откликаться (1 раз на заказ), получать уведомление о выборе, завершать поездку |

- Пароль хранится как bcrypt-хеш
- Вход выдаёт JWT → дальше `Authorization: Bearer <token>`
- Без токена — 401, чужая роль/заказ — 403
- SSE-поток тоже с авторизацией (токен в query-параметре)

## Структура

```
ride_service/
├── main.py              # FastAPI + эндпоинты + SSE
├── models.py            # User, Order, Offer
├── schemas.py           # Pydantic-схемы
├── auth.py              # JWT + bcrypt
├── database.py          # SQLite
├── requirements.txt
├── templates/           # HTML-страницы
│   ├── login.html
│   ├── register.html
│   ├── passenger.html
│   └── driver.html
└── static/
    ├── css/style.css    # Тёмная тема
    └── js/common.js
```

База `rides.db` создаётся автоматически при первом запуске.
