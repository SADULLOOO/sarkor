import logging
from datetime import time
from unittest import mock

import pytest

from catalog.models import Category, District
from conftest import client_for
from notifications.models import Notification, NotificationSettings, PushSubscription
from notifications.services import notify, send_push
from notifications.tasks import send_sms_if_unread
from tasks.models import Response
from tasks.tests.factories import make_task, make_user
from users.models import ExecutorProfile

pytestmark = pytest.mark.django_db


def make_free_executor(district_slug="sino"):
    executor = make_user(is_executor=True)
    profile = ExecutorProfile.objects.create(user=executor, available_now=True)
    profile.categories.add(Category.objects.get(slug="plumbing"))
    profile.districts.add(District.objects.get(slug=district_slug))
    return executor


def test_new_response_notifies_customer():
    task = make_task()
    executor = make_user(is_executor=True)

    client_for(executor).post(f"/api/v1/tasks/{task.id}/responses", {"price": "100"})

    notification = Notification.objects.get(user=task.customer)
    assert notification.kind == Notification.Kind.NEW_RESPONSE
    assert notification.data == {"task_id": task.id}


def test_selected_executor_gets_sms_if_push_not_opened(caplog, django_capture_on_commit_callbacks):
    task = make_task()
    executor = make_user(is_executor=True)
    response = Response.objects.create(task=task, executor=executor, price=100)

    with caplog.at_level(logging.INFO), django_capture_on_commit_callbacks(execute=True):
        client_for(task.customer).post(f"/api/v1/tasks/{task.id}/select", {"response": response.id})

    assert Notification.objects.filter(user=executor, kind=Notification.Kind.SELECTED).exists()
    assert f"SMS to {executor.phone}" in caplog.text


def test_no_sms_if_notification_was_read(caplog):
    user = make_user()
    notification = Notification.objects.create(user=user, kind="selected", title="You were selected")
    client_for(user).post("/api/v1/notifications/read", {"ids": [notification.id]}, format="json")

    with caplog.at_level(logging.INFO):
        sent = send_sms_if_unread(notification.id)

    assert sent is False
    assert "SMS to" not in caplog.text


def test_urgent_task_goes_to_free_executors_in_the_district(django_capture_on_commit_callbacks):
    near = make_free_executor("sino")
    far = make_free_executor("somoni")
    busy = make_free_executor("sino")
    ExecutorProfile.objects.filter(user=busy).update(available_now=False)
    customer = make_user()
    payload = {
        "category": Category.objects.get(slug="plumbing").id,
        "district": District.objects.get(slug="sino").id,
        "description": "Pipe burst",
        "timing": "urgent",
    }

    # In tests Celery runs at once, so the 10 minute "widen" step also runs here,
    # but it must not send anything for the same district twice.
    client_for(customer).post("/api/v1/tasks", payload, format="json")

    assert Notification.objects.filter(user=near, kind="urgent_task").count() == 1
    assert Notification.objects.filter(user=far, kind="urgent_task").count() == 1
    assert not Notification.objects.filter(user=busy).exists()


def test_chat_message_notifies_the_other_side():
    task = make_task()
    executor = make_user(is_executor=True)
    response = Response.objects.create(task=task, executor=executor, price=100)
    conversation_id = client_for(executor).post("/api/v1/conversations", {"response": response.id}).data["id"]

    client_for(executor).post(f"/api/v1/conversations/{conversation_id}/messages", {"text": "Hello"})

    notification = Notification.objects.get(user=task.customer, kind="chat_message")
    assert notification.body == "Hello"


def test_list_and_mark_all_read():
    user = make_user()
    notify(user, "new_response", "One")
    notify(user, "new_response", "Two")
    client = client_for(user)

    assert len(client.get("/api/v1/notifications").data["results"]) == 2
    client.post("/api/v1/notifications/read", {}, format="json")
    assert not Notification.objects.filter(user=user, read_at__isnull=True).exists()


def test_settings_update():
    user = make_user()

    response = client_for(user).patch(
        "/api/v1/notifications/settings",
        {"disabled_kinds": ["chat_message"], "quiet_hours_start": "22:00", "quiet_hours_end": "07:00"},
        format="json",
    )

    assert response.status_code == 200
    assert NotificationSettings.objects.get(user=user).disabled_kinds == ["chat_message"]


def test_quiet_hours_over_midnight():
    user_settings = NotificationSettings(quiet_hours_start=time(22, 0), quiet_hours_end=time(7, 0))

    assert user_settings.is_quiet_now(time(23, 30))
    assert user_settings.is_quiet_now(time(6, 0))
    assert not user_settings.is_quiet_now(time(12, 0))


def test_subscribe_to_push():
    user = make_user()
    payload = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "key", "auth": "secret"}}

    response = client_for(user).post("/api/v1/push/subscribe", payload, format="json")

    assert response.status_code == 201
    assert PushSubscription.objects.filter(user=user).count() == 1


def test_push_is_sent_with_vapid_keys(settings):
    settings.VAPID_PRIVATE_KEY = "test-key"
    user = make_user()
    PushSubscription.objects.create(user=user, endpoint="https://push.example.com/abc", p256dh="k", auth="a")
    notification = Notification.objects.create(user=user, kind="new_response", title="Hi")

    with mock.patch("pywebpush.webpush") as webpush:
        sent = send_push(notification)

    assert sent == 1
    assert webpush.call_args.kwargs["subscription_info"]["endpoint"] == "https://push.example.com/abc"


def test_disabled_kind_is_not_pushed(settings):
    settings.VAPID_PRIVATE_KEY = "test-key"
    user = make_user()
    NotificationSettings.objects.create(user=user, disabled_kinds=["new_response"])
    PushSubscription.objects.create(user=user, endpoint="https://push.example.com/abc", p256dh="k", auth="a")
    notification = Notification.objects.create(user=user, kind="new_response", title="Hi")

    with mock.patch("pywebpush.webpush") as webpush:
        send_push(notification)

    webpush.assert_not_called()


def test_public_key_without_login(api_client, settings):
    settings.VAPID_PUBLIC_KEY = "public"

    assert api_client.get("/api/v1/push/public-key").data == {"public_key": "public"}
