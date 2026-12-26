from datetime import timedelta

import pytest
from django.utils import timezone

from catalog.models import District
from conftest import client_for
from tasks.tests.factories import make_user
from vacancies.models import Vacancy, VacancyTemplate

pytestmark = pytest.mark.django_db

URL = "/api/v1/vacancies"


@pytest.fixture
def employer():
    return make_user(name="Karimov Said")


def make_vacancy(employer, **kwargs):
    kwargs.setdefault("title", "Cook")
    kwargs.setdefault("district", District.objects.get(slug="sino"))
    kwargs.setdefault("schedule", Vacancy.Schedule.FULL_DAY)
    return Vacancy.objects.create(employer=employer, **kwargs)


def ids(response):
    return [item["id"] for item in response.data["results"]]


def test_guest_sees_only_active_vacancies(api_client, employer):
    active = make_vacancy(employer)
    closed = make_vacancy(employer, status=Vacancy.Status.CLOSED)
    expired = make_vacancy(employer, expires_at=timezone.now() - timedelta(days=1))

    assert ids(api_client.get(URL)) == [active.id]
    assert api_client.get(f"{URL}/{active.id}").status_code == 200
    assert api_client.get(f"{URL}/{closed.id}").status_code == 404
    assert api_client.get(f"{URL}/{expired.id}").status_code == 404


def test_contacts_are_hidden_from_guest(api_client, employer):
    vacancy = make_vacancy(employer, title="Повар 93 555 66 77", description="Звоните 93.555.66.77")

    guest = api_client.get(f"{URL}/{vacancy.id}").data
    logged_in = client_for(make_user()).get(f"{URL}/{vacancy.id}").data

    assert guest["employer_name"] == "Karimov S."
    assert guest["title"] == "Повар ***"
    assert guest["description"] == "Звоните ***"
    assert logged_in["employer_name"] == "Karimov Said"
    assert logged_in["description"] == "Звоните 93.555.66.77"


def test_search(api_client, employer):
    driver = make_vacancy(employer, title="На Ларгус", template=VacancyTemplate.objects.get(slug="driver"))
    make_vacancy(employer)

    for text in ("ларгус", "водит", "ронанда"):
        assert ids(api_client.get(URL, {"search": text})) == [driver.id]


@pytest.mark.parametrize(
    "params", [{"search": "a"}, {"template": "abc"}, {"district": "abc"}, {"schedule": "nope"}]
)
def test_bad_filters_are_400(api_client, params):
    assert api_client.get(URL, params).status_code == 400


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", ""),
        ("patch", "/{id}"),
        ("post", "/{id}/close"),
        ("post", "/{id}/extend"),
        ("post", "/{id}/apply"),
        ("get", "/{id}/applications"),
        ("patch", "/{id}/applications/1"),
        ("get", "/my"),
        ("get", "/applications/my"),
    ],
)
def test_everything_else_needs_login(api_client, employer, method, path):
    vacancy = make_vacancy(employer)

    response = getattr(api_client, method)(URL + path.format(id=vacancy.id), {}, format="json")

    assert response.status_code == 401
