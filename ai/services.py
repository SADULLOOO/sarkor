import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from catalog.models import Category
from chat.masking import mask_contacts

logger = logging.getLogger(__name__)

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-flash"
MAX_SECONDS = 3
ERRORS_BEFORE_PAUSE = 3
PAUSE_SECONDS = 60
ERRORS_KEY = "ai:errors"

# Opening a new connection takes longer than the answer itself, so keep one open.
session = requests.Session()
# On a bad network a request can hang longer than its own timeout, so wait for it from outside.
executor = ThreadPoolExecutor(max_workers=4)

PROMPT = """You sort orders for a service in Dushanbe where people look for workers.
The order is written in Russian or Tajik, sometimes with mistakes or in Latin letters.
Choose one category for the order. Use null if the text is not an order or nothing fits.
"urgent" is true only if the person says they need it right now or as soon as possible.

Categories:
{categories}

Answer only with json, for example: {{"category": "plumbing", "urgent": false}}"""


class AiError(Exception):
    pass


def suggest_category(text):
    """Return (category, is_urgent). Category is None when AI can't help."""
    if not settings.AI_API_KEY or _is_paused() or not _spend_one_call():
        return None, False

    categories = {}
    for category in Category.objects.filter(is_active=True):
        categories[category.slug] = category

    prompt = _build_prompt(categories.values())
    try:
        future = executor.submit(_ask_deepseek, prompt, mask_contacts(text)[0])
        answer = future.result(timeout=MAX_SECONDS)
    except (AiError, TimeoutError, requests.RequestException) as exc:
        logger.warning("AI category failed: %s", type(exc).__name__)
        _count_error()
        return None, False
    cache.delete(ERRORS_KEY)

    slug = answer.get("category")
    category = categories.get(slug) if isinstance(slug, str) else None
    return category, answer.get("urgent") is True


def _is_paused():
    # Don't make people wait while the service is down.
    return cache.get(ERRORS_KEY, 0) >= ERRORS_BEFORE_PAUSE


def _count_error():
    cache.add(ERRORS_KEY, 0, PAUSE_SECONDS)
    cache.incr(ERRORS_KEY)


def _spend_one_call():
    key = f"ai:calls:{timezone.localdate()}"
    cache.add(key, 0, 24 * 60 * 60)
    return cache.incr(key) <= settings.AI_DAILY_LIMIT


def _build_prompt(categories):
    lines = []
    for category in categories:
        lines.append(f"{category.slug}: {category.name_ru} / {category.name_tg}")
    return PROMPT.format(categories="\n".join(lines))


def _ask_deepseek(prompt, text):
    deadline = time.monotonic() + MAX_SECONDS
    response = session.post(
        API_URL,
        headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
        json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": text},
            ],
            "response_format": {"type": "json_object"},
            "thinking": {"type": "disabled"},
            "temperature": 0,
            "max_tokens": 50,
        },
        timeout=MAX_SECONDS,
        stream=True,
    )
    with response:
        response.raise_for_status()
        # A busy server sends empty lines for minutes, don't keep the thread busy.
        body = b""
        for chunk in response.iter_content(chunk_size=None):
            body += chunk
            if time.monotonic() > deadline:
                raise AiError("too slow")

    try:
        answer = json.loads(json.loads(body)["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AiError("unexpected answer") from exc
    if not isinstance(answer, dict):
        raise AiError("unexpected answer")
    return answer
