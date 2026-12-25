import json
import logging
import time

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
PAUSE_AFTER_ERROR = 60
PAUSE_KEY = "ai:pause"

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
    if not settings.DEEPSEEK_API_KEY or cache.get(PAUSE_KEY) or not _spend_one_call():
        return None, False

    categories = {}
    for category in Category.objects.filter(is_active=True):
        categories[category.slug] = category

    try:
        answer = _ask_deepseek(_build_prompt(categories.values()), mask_contacts(text)[0])
    except (AiError, requests.RequestException) as exc:
        logger.warning("AI category failed: %s", type(exc).__name__)
        # Don't make people wait while the service is down.
        cache.set(PAUSE_KEY, True, PAUSE_AFTER_ERROR)
        return None, False

    slug = answer.get("category")
    category = categories.get(slug) if isinstance(slug, str) else None
    return category, answer.get("urgent") is True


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
    response = requests.post(
        API_URL,
        headers={"Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}"},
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
        timeout=(1, 2),
        stream=True,
    )
    with response:
        response.raise_for_status()
        # A busy server sends empty lines to keep the connection, so "timeout" alone is not enough.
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
