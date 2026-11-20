from datetime import timedelta

import pytest
from django.utils import timezone

from catalog.models import District
from conftest import client_for
from notifications.models import Notification
from tasks.tests.factories import make_user
from vacancies.models import Vacancy, VacancyApplication, VacancyTemplate

pytestmark = pytest.mark.django_db

URL = "/api/v1/vacancies"


@pytest.fixture
def employer():
    return make_user(name="Cafe Rohat")


@pytest.fixture
def vacancy(employer):
    return Vacancy.objects.create(
        employer=employer,
        title="Cook",
        district=District.objects.get(slug="sino"),
        schedule=Vacancy.Schedule.FULL_DAY,
    )


def test_templates_are_public(api_client):
    response = api_client.get("/api/v1/vacancy-templates")

    slugs = []
    for item in response.data:
        slugs.append(item["slug"])
    assert "seller" in slugs
    assert "driver" in slugs


def test_create_from_template(employer):
    template = VacancyTemplate.objects.get(slug="loader")
    payload = {
        "template": template.id,
        "district_id": District.objects.get(slug="sino").id,
        "schedule": "shift",
    }

    response = client_for(employer).post(URL, payload, format="json")

    assert response.status_code == 201
    assert response.data["title"] == "Грузчик"
    assert response.data["salary"] is None
    expires_in_days = (Vacancy.objects.get().expires_at - timezone.now()).days
    assert expires_in_days in (29, 30)


def test_title_or_template_is_required(employer):
    payload = {"district_id": District.objects.get(slug="sino").id, "schedule": "shift"}

    response = client_for(employer).post(URL, payload, format="json")

    assert response.status_code == 400


def test_expired_vacancy_is_not_listed(vacancy):
    Vacancy.objects.filter(pk=vacancy.pk).update(expires_at=timezone.now() - timedelta(days=1))

    response = client_for(make_user()).get(URL)

    assert response.data["results"] == []


def test_apply_and_invite(vacancy, employer):
    applicant = make_user(name="Ali")

    applied = client_for(applicant).post(f"{URL}/{vacancy.id}/apply", {}, format="json")
    assert applied.status_code == 201
    assert Notification.objects.filter(user=employer, kind="vacancy").exists()

    application_id = applied.data["id"]
    listed = client_for(employer).get(f"{URL}/{vacancy.id}/applications")
    assert listed.data[0]["applicant"]["name"] == "Ali"

    invited = client_for(employer).patch(
        f"{URL}/{vacancy.id}/applications/{application_id}", {"status": "invited"}, format="json"
    )
    assert invited.data["status"] == "invited"
    assert Notification.objects.filter(user=applicant, kind="vacancy").exists()


def test_cannot_apply_twice(vacancy):
    client = client_for(make_user())
    client.post(f"{URL}/{vacancy.id}/apply", {}, format="json")

    assert client.post(f"{URL}/{vacancy.id}/apply", {}, format="json").status_code == 400


def test_cannot_apply_to_own_vacancy(vacancy, employer):
    assert client_for(employer).post(f"{URL}/{vacancy.id}/apply", {}, format="json").status_code == 403


def test_only_employer_sees_applications(vacancy):
    assert client_for(make_user()).get(f"{URL}/{vacancy.id}/applications").status_code == 404


def test_extend_expired_vacancy(vacancy, employer):
    Vacancy.objects.filter(pk=vacancy.pk).update(expires_at=timezone.now() - timedelta(days=3))

    response = client_for(employer).post(f"{URL}/{vacancy.id}/extend")

    assert response.status_code == 200
    vacancy.refresh_from_db()
    assert vacancy.expires_at > timezone.now() + timedelta(days=29)


def test_close_vacancy(vacancy, employer):
    client_for(employer).post(f"{URL}/{vacancy.id}/close")

    vacancy.refresh_from_db()
    assert vacancy.status == Vacancy.Status.CLOSED
    assert client_for(make_user()).post(f"{URL}/{vacancy.id}/apply", {}, format="json").status_code == 404


def test_chat_with_applicant_opens_contacts_after_invite(vacancy, employer):
    applicant = make_user()
    application = VacancyApplication.objects.create(vacancy=vacancy, applicant=applicant)
    conversation = client_for(employer).post("/api/v1/conversations", {"application": application.id}).data
    messages_url = f"/api/v1/conversations/{conversation['id']}/messages"

    before = client_for(applicant).post(messages_url, {"text": "+992901234567"})
    application.status = VacancyApplication.Status.INVITED
    application.save()
    after = client_for(applicant).post(messages_url, {"text": "+992901234567"})

    assert before.data["is_masked"]
    assert after.data["text"] == "+992901234567"


def test_my_applications(vacancy):
    applicant = make_user()
    client = client_for(applicant)
    client.post(f"{URL}/{vacancy.id}/apply", {"cover_text": "I worked 3 years"}, format="json")

    response = client.get(f"{URL}/applications/my")

    assert response.data[0]["vacancy_title"] == "Cook"
