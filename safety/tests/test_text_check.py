import pytest
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command

from catalog.models import District
from conftest import client_for, login_staff
from core.models import AuditLog
from notifications.models import Notification
from safety import text_check
from safety.models import RiskSignal
from tasks.models import Task
from tasks.tests.factories import make_task, make_user
from vacancies.models import Vacancy

pytestmark = pytest.mark.django_db


@pytest.fixture
def ai(monkeypatch):
    """Fake AI: "drugs" in the text is prohibited, "offline" means AI didn't answer."""
    checked = []

    def find_prohibited(text):
        checked.append(text)
        if "offline" in text:
            return None
        return "drugs" if "drugs" in text else ""

    monkeypatch.setattr("safety.text_check.find_prohibited", find_prohibited)
    return checked


@pytest.fixture
def moderator():
    user = make_user(is_staff=True)
    user.groups.add(Group.objects.get(name="Moderator"))
    return user


def make_vacancy(**kwargs):
    district = District.objects.get(slug="sino")
    return Vacancy.objects.create(employer=make_user(), district=district, schedule="shift", **kwargs)


def test_bad_texts_go_to_moderators(ai):
    good = make_task(description="Fix the tap")
    bad = make_task(description="Sell drugs")
    vacancy = make_vacancy(title="Courier", description="deliver drugs")

    call_command("check_texts")

    signals = RiskSignal.objects.filter(kind="prohibited_text")
    assert set(signals.values_list("task", "vacancy")) == {(bad.id, None), (None, vacancy.id)}
    assert signals.get(task=bad).details == {"reason": "drugs", "text": "Sell drugs"}
    good.refresh_from_db()
    bad.refresh_from_db()
    assert good.text_checked_at is not None
    assert bad.status == Task.Status.OPEN


def test_text_is_checked_once_and_again_after_edit(ai):
    task = make_task(description="Fix the tap")
    vacancy = make_vacancy(title="Cook")
    text_check.check_new_texts()
    text_check.check_new_texts()
    assert len(ai) == 2

    client_for(task.customer).patch(f"/api/v1/tasks/{task.id}", {"description": "Sell drugs"})
    client_for(vacancy.employer).patch(f"/api/v1/vacancies/{vacancy.id}", {"title": "drugs"})
    text_check.check_new_texts()

    assert RiskSignal.objects.filter(kind="prohibited_text").count() == 2


def test_same_post_is_not_reported_twice(ai):
    task = make_task(description="Sell drugs")
    text_check.check_new_texts()
    Task.objects.filter(pk=task.pk).update(text_checked_at=None)
    text_check.check_new_texts()

    assert RiskSignal.objects.count() == 1


def test_unavailable_ai_is_asked_again_later(ai):
    task = make_task(description="offline")
    bad = make_task(description="Sell drugs")

    text_check.check_new_texts()

    task.refresh_from_db()
    assert task.text_checked_at is None
    assert RiskSignal.objects.get().task == bad


def test_text_edited_during_the_check_stays_unchecked(monkeypatch):
    task = make_task(description="Fix the tap")

    def edit_meanwhile(text):
        Task.objects.filter(pk=task.pk).update(description="Sell drugs")
        return ""

    monkeypatch.setattr("safety.text_check.find_prohibited", edit_meanwhile)
    text_check.check_new_texts()

    task.refresh_from_db()
    assert task.text_checked_at is None


def test_two_checks_do_not_run_together(ai):
    make_task()
    cache.add(text_check.LOCK_KEY, True)

    text_check.check_new_texts()

    assert ai == []


def run_action(client, signal):
    data = {"action": "remove_content", "_selected_action": [signal.id]}
    client.post("/admin/safety/risksignal/", data)


def test_moderator_removes_a_task(ai, client, moderator, api_client):
    task = make_task(description="Sell drugs")
    text_check.check_new_texts()
    signal = RiskSignal.objects.get()
    login_staff(client, moderator)
    assert client.get("/admin/safety/risksignal/").status_code == 200

    run_action(client, signal)

    assert api_client.get(f"/api/v1/tasks/{task.id}").status_code == 404
    signal.refresh_from_db()
    assert signal.is_reviewed
    assert AuditLog.objects.filter(action="remove_content", actor=moderator).exists()
    assert Notification.objects.filter(user=task.customer, kind="moderation").count() == 1

    run_action(client, signal)
    assert Notification.objects.filter(kind="moderation").count() == 1


def test_removed_vacancy_cannot_be_opened_again(ai, client, moderator):
    vacancy = make_vacancy(title="drugs")
    text_check.check_new_texts()
    login_staff(client, moderator)

    run_action(client, RiskSignal.objects.get())
    response = client_for(vacancy.employer).post(f"/api/v1/vacancies/{vacancy.id}/extend")

    assert response.status_code == 409
    vacancy.refresh_from_db()
    assert vacancy.status == Vacancy.Status.CLOSED


def test_assigned_task_is_not_removed(ai, moderator):
    task = make_task(description="Sell drugs")
    text_check.check_new_texts()
    Task.objects.filter(pk=task.pk).update(status=Task.Status.ASSIGNED)

    assert text_check.remove_content(RiskSignal.objects.get(), moderator) is False


def test_signal_alone_does_not_make_anyone_suspicious(ai):
    customer = make_user()
    make_task(customer=customer, description="Sell drugs")
    make_task(customer=customer, description="More drugs")

    text_check.check_new_texts()

    customer.refresh_from_db()
    assert customer.trust_level == "newbie"
