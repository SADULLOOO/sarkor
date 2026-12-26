# Sarkor — backend

Сайт, где заказчики в Душанбе находят исполнителей: срочные и разовые работы, доставка, вакансии.

**Стек:** Python 3.12, Django 5.2 LTS, Django REST Framework, SimpleJWT, PostgreSQL, Redis, Celery, drf-spectacular.

## Приложения

| Приложение | Что внутри |
| --- | --- |
| `core` | SMS-провайдер, формат ошибок, настройки платформы, журнал действий, закрытое хранилище файлов, сообщения о проблемах |
| `users` | Вход по SMS (OTP + JWT), профиль, профиль исполнителя, уровни доверия, проверка паспорта |
| `catalog` | Категории и районы на tg/ru |
| `tasks` | Заказы, отклики, выбор исполнителя, статусы, отзывы, рейтинг, статистика в админке |
| `deliveries` | Доставка: коды получения и вручения, фото, страница отслеживания с картой |
| `chat` | Чат по отклику или вакансии, скрытие контактов до выбора |
| `notifications` | Уведомления в приложении, Web Push, SMS «вас выбрали» |
| `vacancies` | Вакансии, шаблоны должностей, отклики, приглашения |
| `safety` | Жалобы, чёрный список, сигналы риска |
| `ai` | Подсказка категории и поиск запрещённого в тексте (DeepSeek) |

## Запуск на своём компьютере

Нужны PostgreSQL 14+ и Redis.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements-dev.txt
copy .env.example .env          # и заполнить значения
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

- Документация API: http://127.0.0.1:8000/api/docs/
- Админка: http://127.0.0.1:8000/admin/

### Вход в админку

Кроме телефона и пароля нужен код из приложения (Google Authenticator или похожее). Первый вход — по запасному коду, он работает один раз:

```bash
python manage.py addstatictoken +992XXXXXXXXX
```

После входа добавьте себе устройство: **TOTP devices → Add**, затем откройте ссылку `qrcode` и отсканируйте её приложением. Если телефон потерян, создайте новый запасной код той же командой.

Новый модератор:

1. В **Users** включить **Staff status**, добавить группу **Moderator** и задать пароль.
2. В **TOTP devices** создать для него устройство.
3. Дать ему отсканировать QR-код лично. Не пересылайте его: это секретный ключ.

SMS-коды при разработке не отправляются, а печатаются в терминал и возвращаются в поле `debug_code` ответа `POST /api/v1/auth/otp/request` (`SMS_PROVIDER=core.sms.ConsoleSmsProvider`).

Если на компьютере не запущен Celery worker, поставьте в `.env` `CELERY_TASK_ALWAYS_EAGER=True` — фоновые задачи будут выполняться сразу.

## Переменные окружения

Все переменные описаны в `.env.example`. Главные:

| Переменная | Зачем |
| --- | --- |
| `SECRET_KEY` | Секретный ключ Django. Без символа `$`, иначе Docker его испортит |
| `DEBUG` | `True` только при разработке |
| `ALLOWED_HOSTS` | Домены сервера через запятую |
| `DB_*` | PostgreSQL |
| `REDIS_URL`, `CELERY_BROKER_URL` | Кэш (OTP-коды, лимиты) и очередь задач |
| `SMS_PROVIDER` | Класс отправки SMS |
| `FRONTEND_URL` | Адрес сайта, нужен для ссылки отслеживания доставки |
| `CORS_ALLOWED_ORIGINS` | Адрес фронтенда, иначе браузер не пустит запросы |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | Ключи для Web Push |
| `AI_API_KEY` | Ключ DeepSeek для подсказки категории. Пусто — человек выбирает сам. Телефоны и ссылки из текста не отправляются |
| `AI_DAILY_LIMIT` | Сколько раз в день можно обратиться к ИИ, на всех сразу |
| `SENTRY_DSN` | Ключ проекта на sentry.io: туда приходят ошибки сервера. Пусто — Sentry выключен. Телефоны, коды и тела запросов не отправляются |

Ключи VAPID создаются один раз:

```bash
vapid --gen
vapid --applicationServerKey
```

Первая команда создаёт `private_key.pem`, вторая печатает публичный ключ для фронтенда.

## Тесты и проверка кода

```bash
pytest
ruff check .
ruff format .
```

## Запуск на сервере (Docker)

```bash
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

Поднимаются: PostgreSQL, Redis, API (gunicorn), Celery worker, Celery beat и Nginx на 80 порту. Миграции применяются при старте. HTTPS (Let's Encrypt) настраивается отдельно на сервере.

## Задачи по расписанию (Celery beat)

| Задача | Когда |
| --- | --- |
| Проверка сроков доставки | Каждые 5 минут |
| Курьер пропал с карты или долго стоит | Каждую минуту |
| Удаление маршрутов старше 30 дней | Каждую ночь в 03:30 |
| Проверка новых текстов на запрещённое | Каждые 5 минут |
| Закрытие заказов без отзывов (14 дней) | Каждую ночь в 03:00 |

То же можно запустить вручную: `python manage.py check_delivery_deadlines`, `python manage.py check_texts`, `python manage.py close_stale_tasks`.

## Резервные копии

Контейнер `backup` раз в день сохраняет базу в папку `backups/`, пробует восстановить копию во временную базу и только после этого удаляет копии старше 14 дней.

Сделать копию сейчас:

```bash
docker compose exec backup sh /scripts/backup.sh
```

Восстановить базу. **Текущие данные заменятся данными из копии**, поэтому сначала сделайте свежую копию:

```bash
docker compose stop web worker beat
docker compose exec backup sh /scripts/restore.sh имя_файла.dump
docker compose start web worker beat
```

Важно:

- В копии есть телефоны людей. Никому не пересылайте эти файлы и не добавляйте в git.
- Копии лежат на том же сервере. Регулярно переносите их в другое место: если сервер сломается, пропадут и они.
- Фото и паспорта (`media`, `private_media`) сюда не входят, это отдельные тома Docker.

## Переводы

Тексты для пользователя лежат в `locale/ru` и `locale/tg`. После изменения `.po` файлов:

```bash
python manage.py compilemessages
```

(в Docker это делается при сборке). Таджикские переводы нужно проверить носителю языка.
