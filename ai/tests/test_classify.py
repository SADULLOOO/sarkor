import json

import pytest
import requests

from ai import services

pytestmark = pytest.mark.django_db

URL = "/api/v1/ai/classify"
TEXT = "Течёт кран на кухне, нужно срочно"


class FakeResponse:
    def __init__(self, content='{"category": "plumbing", "urgent": true}', status=200):
        self.status_code = status
        self.chunks = [json.dumps({"choices": [{"message": {"content": content}}]}).encode()]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, chunk_size):
        return iter(self.chunks)


@pytest.fixture
def deepseek(settings, monkeypatch):
    settings.AI_API_KEY = "secret-key"

    class DeepSeek:
        answer = FakeResponse()
        requests = []

        def post(self, url, **kwargs):
            self.requests.append(kwargs["json"])
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    fake = DeepSeek()
    fake.requests = []
    monkeypatch.setattr("ai.client.session.post", fake.post)
    return fake


def test_category_and_urgency(auth_client, deepseek):
    response = auth_client.post(URL, {"text": TEXT})

    assert response.status_code == 200
    assert response.data["category"]["slug"] == "plumbing"
    assert response.data["is_urgent"] is True
    prompt = deepseek.requests[0]["messages"][0]["content"]
    assert "plumbing: Сантехник / Сантехник" in prompt


def test_contacts_are_not_sent(auth_client, deepseek):
    auth_client.post(URL, {"text": "Течёт кран, звоните 93 444 55 66"})

    sent = json.dumps(deepseek.requests, ensure_ascii=False)
    assert "Течёт кран" in sent
    assert "444" not in sent


@pytest.mark.parametrize(
    "answer",
    [
        FakeResponse(status=402),
        FakeResponse(status=400, content=""),
        FakeResponse(content="   "),
        FakeResponse(content="[]"),
        FakeResponse(content='{"category": "hacking", "urgent": "yes"}'),
        FakeResponse(content='{"category": ["plumbing"]}'),
        FakeResponse(content='{"category": null, "urgent": false}'),
        requests.Timeout(),
        requests.ConnectionError(),
    ],
)
def test_bad_answers_do_not_break_the_page(auth_client, deepseek, answer):
    deepseek.answer = answer

    response = auth_client.post(URL, {"text": TEXT})

    assert response.status_code == 200
    assert response.data == {"category": None, "is_urgent": False}


def test_slow_answer_is_dropped(auth_client, deepseek, monkeypatch):
    monkeypatch.setattr(services, "CATEGORY_SECONDS", -1)

    assert auth_client.post(URL, {"text": TEXT}).data["category"] is None


def test_pause_after_three_errors_in_a_row(auth_client, deepseek):
    good = deepseek.answer
    for answer in (requests.Timeout(), requests.Timeout(), good, *[requests.Timeout()] * 5):
        deepseek.answer = answer
        auth_client.post(URL, {"text": TEXT})

    assert len(deepseek.requests) == 6


def test_daily_limit(auth_client, deepseek, settings):
    settings.AI_DAILY_LIMIT = 2

    slugs = []
    for _ in range(3):
        category = auth_client.post(URL, {"text": TEXT}).data["category"]
        slugs.append(category and category["slug"])

    assert slugs == ["plumbing", "plumbing", None]
    assert len(deepseek.requests) == 2


def test_works_without_a_key(auth_client, deepseek, settings):
    settings.AI_API_KEY = ""

    assert auth_client.post(URL, {"text": TEXT}).data["category"] is None
    assert deepseek.requests == []


def test_needs_login_and_text(api_client, auth_client):
    assert api_client.post(URL, {"text": TEXT}).status_code == 401
    assert auth_client.post(URL, {"text": "a"}).status_code == 400


@pytest.mark.parametrize(
    "answer, reason",
    [
        (FakeResponse(content='{"prohibited": false, "reason": null}'), ""),
        (FakeResponse(content='{"prohibited": true, "reason": "drugs"}'), "drugs"),
        (FakeResponse(content='{"prohibited": true, "reason": "something"}'), "unclear"),
        (FakeResponse(content="  "), "unclear"),
        (FakeResponse(status=400), "unclear"),
        (FakeResponse(status=500), None),
        (requests.Timeout(), None),
    ],
)
def test_find_prohibited(deepseek, answer, reason):
    deepseek.answer = answer

    assert services.find_prohibited("Some text") == reason
