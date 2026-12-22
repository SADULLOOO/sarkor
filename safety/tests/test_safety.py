import pytest
from django.contrib.auth.models import Group
from django.core.cache import cache

from conftest import client_for, login_staff
from safety import services
from safety.models import BlacklistEntry, Complaint, RiskSignal
from tasks.models import Response, Task
from tasks.tests.factories import make_task, make_user
from users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def moderator():
    user = make_user(is_staff=True)
    user.groups.add(Group.objects.get(name="Moderator"))
    return user


def test_complaint_about_user():
    author = make_user()
    target = make_user()

    response = client_for(author).post(
        "/api/v1/complaints", {"target_user": target.id, "reason": "fraud", "text": "Asked for prepayment"}
    )

    assert response.status_code == 201
    assert RiskSignal.objects.filter(user=target, kind="complaint").exists()


def test_complaint_about_task_targets_its_customer():
    task = make_task()

    client_for(make_user()).post("/api/v1/complaints", {"task": task.id, "reason": "fake"})

    assert Complaint.objects.get().target_user == task.customer


def test_complaint_needs_a_target():
    response = client_for(make_user()).post("/api/v1/complaints", {"reason": "other"})

    assert response.status_code == 400


def test_two_confirmed_complaints_give_caution(moderator):
    target = make_user()
    for _ in range(2):
        complaint = Complaint.objects.create(author=make_user(), target_user=target, reason="rude")
        services.resolve_complaint(complaint, moderator, confirmed=True)

    target.refresh_from_db()
    assert target.trust_level == User.TrustLevel.CAUTION


def test_rejected_complaint_does_not_hurt(moderator):
    target = make_user()
    complaint = Complaint.objects.create(author=make_user(), target_user=target, reason="rude")

    services.resolve_complaint(complaint, moderator, confirmed=False)

    target.refresh_from_db()
    assert target.trust_level == User.TrustLevel.NEWBIE


def test_moderator_confirms_in_admin(client, moderator):
    complaint = Complaint.objects.create(author=make_user(), target_user=make_user(), reason="fraud")
    login_staff(client, moderator)

    client.post("/admin/safety/complaint/", {"action": "confirm", "_selected_action": [complaint.id]})

    complaint.refresh_from_db()
    assert complaint.status == Complaint.Status.CONFIRMED
    assert complaint.resolved_by == moderator


def test_card_number_in_chat_before_selection_is_a_signal():
    task = make_task()
    executor = make_user(is_executor=True)
    response = Response.objects.create(task=task, executor=executor, price=100)
    conversation_id = client_for(executor).post("/api/v1/conversations", {"response": response.id}).data["id"]

    message = client_for(executor).post(
        f"/api/v1/conversations/{conversation_id}/messages", {"text": "pay to 4444 5555 6666 7777"}
    )

    assert "4444" not in message.data["text"]
    assert RiskSignal.objects.filter(user=executor, kind="card_in_chat").exists()


def test_stop_words_are_a_signal():
    task = make_task()
    executor = make_user(is_executor=True)
    response = Response.objects.create(task=task, executor=executor, price=100)
    conversation_id = client_for(executor).post("/api/v1/conversations", {"response": response.id}).data["id"]

    client_for(executor).post(
        f"/api/v1/conversations/{conversation_id}/messages", {"text": "Нужна предоплата 50%"}
    )

    assert RiskSignal.objects.filter(user=executor, kind="stop_words").exists()


def test_high_risk_score_gives_caution():
    user = make_user()

    services.add_signal(user, RiskSignal.Kind.WRONG_CODES)
    services.add_signal(user, RiskSignal.Kind.CARD_IN_CHAT)

    user.refresh_from_db()
    assert user.trust_level == User.TrustLevel.CAUTION


def test_many_cancellations_are_a_signal():
    customer = make_user()
    client = client_for(customer)
    for _ in range(3):
        task = make_task(customer=customer)
        client.post(f"/api/v1/tasks/{task.id}/cancel")

    assert RiskSignal.objects.filter(user=customer, kind="cancellations").exists()


def test_blacklisted_phone_cannot_log_in(api_client):
    BlacklistEntry.objects.create(phone="+992901234567", reason="Fraud")

    response = api_client.post("/api/v1/auth/otp/request", {"phone": "+992901234567"})

    assert response.status_code == 403


def test_blacklisted_device_cannot_log_in(api_client):
    BlacklistEntry.objects.create(device_fingerprint="device-1", reason="Fraud")

    response = api_client.post(
        "/api/v1/auth/otp/request", {"phone": "+992901234567"}, HTTP_X_DEVICE_FINGERPRINT="device-1"
    )

    assert response.status_code == 403


def test_second_account_on_same_device_is_a_signal(api_client):
    for phone in ("+992901111111", "+992902222222"):
        api_client.post("/api/v1/auth/otp/request", {"phone": phone})
        code = cache.get(f"otp:code:{phone}")
        api_client.post(
            "/api/v1/auth/otp/verify", {"phone": phone, "code": code}, HTTP_X_DEVICE_FINGERPRINT="same-phone"
        )

    second = User.objects.get(phone="+992902222222")
    assert RiskSignal.objects.filter(user=second, kind="shared_device").exists()


def test_reliable_needs_no_confirmed_complaints(moderator):
    from users.models import ExecutorProfile
    from users.profile import refresh_trust_level

    executor = make_user(is_executor=True, trust_level=User.TrustLevel.VERIFIED)
    ExecutorProfile.objects.create(user=executor, completed_count=10, rating=5)
    complaint = Complaint.objects.create(author=make_user(), target_user=executor, reason="bad_work")
    services.resolve_complaint(complaint, moderator, confirmed=True)

    refresh_trust_level(executor)

    executor.refresh_from_db()
    assert executor.trust_level == User.TrustLevel.VERIFIED


def test_task_status_is_unchanged_by_signals():
    task = make_task()
    services.add_signal(task.customer, RiskSignal.Kind.COMPLAINT, task=task)

    task.refresh_from_db()
    assert task.status == Task.Status.OPEN
