import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from chat.masking import mask_contacts

logger = logging.getLogger(__name__)

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-flash"
ERRORS_BEFORE_PAUSE = 3
PAUSE_SECONDS = 60
ERRORS_KEY = "ai:errors"

# Opening a new connection takes longer than the answer itself, so keep one open.
session = requests.Session()
# On a bad network a request can hang longer than its own timeout, so wait for it from outside.
executor = ThreadPoolExecutor(max_workers=4)


def ask(prompt, text, max_seconds):
    """Return the answer of the model as a dict.

    None: AI is not available, try later. Empty dict: it answered, but not what we asked for.
    """
    if not settings.AI_API_KEY or _is_paused() or not _spend_one_call():
        return None

    try:
        future = executor.submit(_send, prompt, mask_contacts(text)[0], max_seconds)
        status, body = future.result(timeout=max_seconds)
    except (TimeoutError, requests.RequestException) as exc:
        logger.warning("AI is not available: %s", type(exc).__name__)
        _count_error()
        return None

    # 400 is about this text only, the service itself is fine.
    if status not in (200, 400):
        logger.warning("AI is not available: status %s", status)
        _count_error()
        return None
    cache.delete(ERRORS_KEY)
    return _read_answer(body)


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


def _send(prompt, text, max_seconds):
    deadline = time.monotonic() + max_seconds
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
        timeout=max_seconds,
        stream=True,
    )
    with response:
        # A busy server sends empty lines for minutes, don't keep the thread busy.
        body = b""
        for chunk in response.iter_content(chunk_size=None):
            body += chunk
            if time.monotonic() > deadline:
                raise TimeoutError
        return response.status_code, body


def _read_answer(body):
    try:
        answer = json.loads(json.loads(body)["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError):
        return {}
    return answer if isinstance(answer, dict) else {}
