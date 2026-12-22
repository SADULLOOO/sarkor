import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile

from catalog.models import Category
from conftest import client_for
from core.throttling import GuestBrowseThrottle
from tasks.models import Task
from users.models import User

from .factories import make_task, make_user

pytestmark = pytest.mark.django_db

URL = "/api/v1/tasks"


@pytest.fixture
def customer():
    return User.objects.create_user("+992934445566", name="Rahimov Yusuf", is_customer=True)


@pytest.fixture
def task(customer):
    return make_task(
        customer=customer,
        description="Кран течёт, звоните +992 93 444 55 66",
        latitude="38.559800",
        longitude="68.787000",
        voice=SimpleUploadedFile("note.ogg", b"voice"),
    )


def ids(response):
    return [item["id"] for item in response.data["results"]]


def test_guest_sees_only_open_tasks(api_client, task):
    assigned = make_task(status=Task.Status.ASSIGNED, executor=make_user())

    assert ids(api_client.get(URL)) == [task.id]
    assert api_client.get(f"{URL}/{task.id}").status_code == 200
    assert api_client.get(f"{URL}/{assigned.id}").status_code == 404


def test_private_data_is_hidden_from_guest(api_client, task):
    listed = api_client.get(URL)
    detail = api_client.get(f"{URL}/{task.id}")

    for response, item in ((listed, listed.data["results"][0]), (detail, detail.data)):
        assert item["customer"]["id"] is None
        assert item["customer"]["name"] == "Rahimov Y."
        assert item["description"] == "Кран течёт, звоните ***"
        assert item["is_mine"] is False
        for field in ("address", "latitude", "longitude", "voice"):
            assert item[field] is None
        body = response.content.decode()
        assert "Rudaki" not in body
        assert "444" not in body


def test_guest_is_not_a_participant(task):
    assert task.executor_id is None
    assert not task.is_participant(AnonymousUser())


def test_logged_in_user_sees_the_same_as_before(task, customer):
    own = client_for(customer).get(f"{URL}/{task.id}").data
    other = client_for(make_user()).get(f"{URL}/{task.id}").data

    assert own["address"] == "Rudaki 10, apt 5"
    assert other["address"] is None
    assert other["customer"]["id"] == customer.id
    assert other["description"] == task.description


def test_search_in_description_and_category(api_client, task):
    for text in ("кран", "сантех"):
        assert ids(api_client.get(URL, {"search": text})) == [task.id]
    assert ids(api_client.get(URL, {"search": "мебель"})) == []


def test_search_in_tajik_category_name(api_client):
    task = make_task(category=Category.objects.get(slug="cleaning"))

    assert ids(api_client.get(URL, {"search": "тозакунӣ"})) == [task.id]


@pytest.mark.parametrize(
    "params",
    [{"search": "a"}, {"search": "x" * 101}, {"category": "abc"}, {"district": "9" * 30}, {"type": "nope"}],
)
def test_bad_filters_are_400(api_client, params):
    assert api_client.get(URL, params).status_code == 400


def test_empty_filter_is_ignored(api_client, task):
    assert ids(api_client.get(URL, {"category": "", "search": ""})) == [task.id]


def test_category_includes_subcategories(api_client):
    parent = Category.objects.get(slug="plumbing")
    child = Category.objects.create(slug="pipes", name_ru="Трубы", name_tg="Қубурҳо", parent=parent)
    task = make_task(category=child)

    assert ids(api_client.get(URL, {"category": parent.id})) == [task.id]


def test_next_page_keeps_filters(api_client):
    for number in range(5):
        make_task(description=f"Поиск {number}")
    make_task(description="Другое")

    first = api_client.get(URL, {"search": "поиск", "page_size": 3})
    second = api_client.get(first.data["next"])

    assert len(set(ids(first) + ids(second))) == 5
    assert second.data["next"] is None


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", ""),
        ("patch", "/{id}"),
        ("post", "/{id}/photos"),
        ("delete", "/{id}/photos/1"),
        ("get", "/{id}/responses"),
        ("post", "/{id}/responses"),
        ("delete", "/{id}/responses/1"),
        ("post", "/{id}/select"),
        ("post", "/{id}/start"),
        ("post", "/{id}/complete"),
        ("post", "/{id}/cancel"),
        ("post", "/{id}/no-show"),
        ("post", "/{id}/reviews"),
        ("get", "/my"),
        ("get", "/assigned"),
    ],
)
def test_everything_else_needs_login(api_client, task, method, path):
    response = getattr(api_client, method)(URL + path.format(id=task.id), {}, format="json")

    assert response.status_code == 401


def test_bad_token_and_blocked_user_are_rejected(api_client, task):
    api_client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")

    assert api_client.get(URL).status_code == 401
    assert client_for(make_user(is_blocked=True)).get(URL).status_code == 403


def test_rate_limit_is_only_for_guests(api_client, task, customer, monkeypatch):
    monkeypatch.setattr(GuestBrowseThrottle, "rate", "2/min", raising=False)
    client = client_for(customer)

    assert [api_client.get(URL).status_code for _ in range(3)] == [200, 200, 429]
    assert [client.get(URL).status_code for _ in range(3)] == [200, 200, 200]
