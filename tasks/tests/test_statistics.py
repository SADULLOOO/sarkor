from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone

from catalog.models import Category
from conftest import login_staff
from tasks.models import Response, Task
from tasks.statistics import collect_statistics

from .factories import make_task, make_user

pytestmark = pytest.mark.django_db

URL = "/admin/tasks/taskstatistics/"


def respond_after(task, minutes):
    response = Response.objects.create(task=task, executor=make_user(is_executor=True), price=100)
    created_at = task.created_at + timedelta(minutes=minutes)
    Response.objects.filter(pk=response.pk).update(created_at=created_at)


def test_empty_statistics():
    stats = collect_statistics(30)

    assert stats["tasks"] == 0
    assert stats["done_percent"] == 0
    assert stats["minutes_to_response"] is None
    assert stats["by_category"] == []


def test_task_numbers():
    make_task(status=Task.Status.COMPLETED)
    make_task(status=Task.Status.CLOSED)
    make_task(status=Task.Status.CANCELLED)
    make_task(category=Category.objects.get(slug="cleaning"))

    stats = collect_statistics(30)

    assert (stats["tasks"], stats["done"], stats["cancelled"]) == (4, 2, 1)
    assert (stats["done_percent"], stats["cancelled_percent"]) == (50, 25)
    assert stats["by_category"] == [("Сантехник", 3), ("Уборка", 1)]
    assert stats["by_district"] == [("Сино", 4)]


def test_time_to_first_response():
    for minutes in (5, 10, 60):
        task = make_task()
        respond_after(task, minutes)
        respond_after(task, minutes + 500)
    urgent = make_task(type=Task.Type.URGENT)
    respond_after(urgent, 3)
    make_task()

    stats = collect_statistics(30)

    assert stats["minutes_to_response"] == 8
    assert stats["minutes_to_response_urgent"] == 3
    assert (stats["without_responses"], stats["without_responses_percent"]) == (1, 20)


def test_old_data_is_not_counted():
    task = make_task()
    Task.objects.filter(pk=task.pk).update(created_at=timezone.now() - timedelta(days=10))

    assert collect_statistics(7)["tasks"] == 0
    assert collect_statistics(30)["tasks"] == 1


@pytest.mark.parametrize("query", ["", "?days=7", "?days=90", "?days=abc", "?days=99999999999"])
def test_page_opens(client, admin_user, query):
    login_staff(client, admin_user)
    make_task()

    response = client.get(URL + query)

    assert response.status_code == 200
    assert "Заказы по районам" in response.content.decode()


def test_page_is_for_admins_only(client):
    for group, status in (("Moderator", 403), ("Admin", 200)):
        user = make_user(is_staff=True)
        user.groups.add(Group.objects.get(name=group))
        login_staff(client, user)
        assert client.get(URL).status_code == status
