import pytest

from chat.masking import mask_contacts
from chat.models import Conversation
from conftest import client_for, make_image
from tasks.models import Response
from tasks.tests.factories import make_task, make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def task_response():
    task = make_task()
    executor = make_user(is_executor=True)
    return Response.objects.create(task=task, executor=executor, price=100)


@pytest.fixture
def conversation(task_response):
    client = client_for(task_response.executor)
    data = client.post("/api/v1/conversations", {"response": task_response.id}).data
    return Conversation.objects.get(pk=data["id"])


def messages_url(conversation):
    return f"/api/v1/conversations/{conversation.id}/messages"


@pytest.mark.parametrize(
    "text",
    [
        "call me +992 90 123 45 67",
        "call me 90.123.45.67",
        "on 25.12.2026 call 901234567",
        "my card 4444 5555 6666 7777",
        "write to t.me/somebody",
        "see https://example.com/page",
        "telegram @somebody123",
    ],
)
def test_contacts_are_masked(text):
    masked, was_masked = mask_contacts(text)

    assert was_masked
    assert "***" in masked


def test_normal_text_is_not_masked():
    masked, was_masked = mask_contacts("I can come at 5, the price is 150")

    assert not was_masked
    assert masked == "I can come at 5, the price is 150"


@pytest.mark.parametrize(
    "text", ["on 2026-12-25 18:00", "on 25.12.2026 18:00", "from 25.12.2026 to 30.12.2026", "09.00 18.00"]
)
def test_dates_and_hours_are_not_masked(text):
    assert mask_contacts(text) == (text, False)


def test_start_conversation_is_idempotent(task_response):
    client = client_for(task_response.task.customer)

    first = client.post("/api/v1/conversations", {"response": task_response.id})
    second = client.post("/api/v1/conversations", {"response": task_response.id})

    assert first.data["id"] == second.data["id"]


def test_stranger_cannot_start_conversation(task_response):
    response = client_for(make_user()).post("/api/v1/conversations", {"response": task_response.id})

    assert response.status_code == 403


def test_phone_is_hidden_before_selection(conversation, task_response):
    response = client_for(task_response.executor).post(messages_url(conversation), {"text": "+992901234567"})

    assert response.status_code == 201
    assert response.data["is_masked"]
    assert "901234567" not in response.data["text"]


def test_phone_is_visible_after_selection(conversation, task_response):
    task_response.status = Response.Status.ACCEPTED
    task_response.save()

    response = client_for(task_response.executor).post(messages_url(conversation), {"text": "+992901234567"})

    assert response.data["text"] == "+992901234567"


def test_photo_message(conversation, task_response):
    response = client_for(task_response.task.customer).post(
        messages_url(conversation), {"photo": make_image()}, format="multipart"
    )

    assert response.status_code == 201


def test_empty_message(conversation, task_response):
    response = client_for(task_response.executor).post(messages_url(conversation), {"text": "  "})

    assert response.status_code == 400


def test_polling_returns_only_new_messages(conversation, task_response):
    client = client_for(task_response.executor)
    first = client.post(messages_url(conversation), {"text": "hello"}).data
    client.post(messages_url(conversation), {"text": "are you there?"})

    response = client.get(messages_url(conversation), {"after": first["id"]})

    texts = []
    for message in response.data:
        texts.append(message["text"])
    assert texts == ["are you there?"]


def test_unread_count_and_mark_read(conversation, task_response):
    client_for(task_response.executor).post(messages_url(conversation), {"text": "hello"})
    customer_client = client_for(task_response.task.customer)

    chats = customer_client.get("/api/v1/conversations").data
    assert chats[0]["unread_count"] == 1

    customer_client.post(f"/api/v1/conversations/{conversation.id}/read")
    chats = customer_client.get("/api/v1/conversations").data
    assert chats[0]["unread_count"] == 0


def test_stranger_cannot_read_messages(conversation):
    response = client_for(make_user()).get(messages_url(conversation))

    assert response.status_code == 404
