# PlantPulse — интерактивная студия ухода за комнатными растениями

**PlantPulse** — веб-приложение для учёта комнатных растений, контроля влажности почвы, расписания поливов и истории ухода.

## Возможности
- **CRUD карточек растений** с валидацией входных данных (название, вид, комната, освещение, интервал полива 1–365 дней, влажность 0–100%, состояние здоровья, цветовая метка, избранное, заметки).
- **Авторасчёт поливов и срочности:** просроченные, на сегодня, ближайшие (1–2 дня), увлажнённые.
- **3 интерактивных режима отображения:**
  - Карточки с живым ползунком влажности и кнопкой быстрого полива;
  - Канбан по комнатам с перетаскиванием карточек (**Drag-and-Drop**);
  - Компактная таблица.
- **Аналитика и календарь:** KPI-панель, SVG-диаграмма здоровья, распределение по комнатам и интерактивный 7-дневный прогноз поливов.
- **Журнал ухода (таймлайн):** полив, опрыскивание, подкормка, пересадка, обрезка, заметки.
- **Калькулятор режима ухода:** подбор интервала полива по типу растения, свету, сезону и материалу горшка (детерминированный расчёт без LLM).
- **Массовый полив просроченных**, **Экспорт / Импорт JSON**, **Демо-теплица**, **Светлая/тёмная тема**, **Горячие клавиши** (`N`, `/`, `Esc`).
- **Защита доступа (опционально):** HTTP Basic Auth через `APP_AUTH_USER` и `APP_AUTH_PASS` для развёртывания без пользовательской регистрации.

---

## Стек
- Python 3.10+, FastAPI, Uvicorn
- SQLAlchemy 2.0, Alembic, `psycopg[binary]`
- PostgreSQL 16 (Docker Compose)
- HTML5 / CSS3 / Vanilla ES6+ JS + SVG
- `pytest` + `httpx`
- Read-only MCP-сервер для PostgreSQL (`scripts/pg_readonly_mcp.py`)

---

## Быстрый старт (локально с PostgreSQL в Docker)

1. Создайте виртуальное окружение и установите зависимости:
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. Скопируйте `.env.example` в `.env` и задайте пароли локальной БД:
```powershell
Copy-Item .env.example .env
```

3. Запустите PostgreSQL 16 в Docker и примените миграции Alembic:
```powershell
docker compose up -d --wait
.\.venv\Scripts\python.exe -m alembic upgrade head
```

4. Создайте read-only роль PostgreSQL для MCP-сервера:
```powershell
$env:POSTGRES_RO_PASSWORD="YOUR_RO_PASSWORD"
.\.venv\Scripts\python.exe scripts\setup_readonly_role.py
```

5. Запустите веб-приложение:
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Откройте в браузере: `http://localhost:8000`

---

## Запуск автотестов

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Тесты используют изолированную in-memory SQLite БД через переопределение зависимости `get_db`, проверяя:
- `/api/health`;
- полный жизненный цикл CRUD (`POST`, `GET`, `PATCH`, `DELETE`);
- просроченный полив, журнал ухода и массовый полив;
- ошибки валидации (`422`) и отсутствующие ресурсы (`404`);
- аналитику, калькулятор ухода, экспорт/импорт, демо-заполнение;
- опциональную Basic-авторизацию (`401` без заголовка, `200` с валидными данными);
- отдачу статических файлов фронтенда (`/`, `/static/styles.css`, `/static/app.js`) и протокол MCP.

---

## Проверка сохранности в PostgreSQL и чтение через MCP (read-only)

1. Скопируйте шаблон `.cursor/mcp.json.example` в `.cursor/mcp.json` (файл `.cursor/mcp.json` добавлен в `.gitignore`, чтобы не коммитить пароли) и укажите DSN пользователя `plantpulse_ro`.
2. Автоматическая сквозная проверка (создание и изменение записи через API, перезапуск сервера Uvicorn, повторное чтение через API, запрос по `id` через MCP stdio-сервер `scripts/pg_readonly_mcp.py` и проверка запрета `DELETE` для роли `plantpulse_ro`):
```powershell
.\.venv\Scripts\python.exe scripts\verify_persistence_and_mcp.py
```

---

## Развёртывание (Render / Railway / Docker)

В репозитории подготовлены:
- `Dockerfile`
- `render.yaml`
- `Procfile`

При деплое без встроенной регистрации рекомендуется задать переменные окружения `APP_AUTH_USER` и `APP_AUTH_PASS` (включают HTTP Basic Auth на все маршруты приложения и API, кроме `/api/health`), а также `DATABASE_URL` от управляемого PostgreSQL.
