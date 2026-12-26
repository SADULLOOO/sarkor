import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile

from conftest import login_staff, make_image
from core.models import ProblemReport
from users.models import User

pytestmark = pytest.mark.django_db

URL = "/api/v1/problem-reports"


@pytest.fixture
def report(api_client):
    api_client.post(URL, {"text": "Button is broken", "screenshot": make_image()}, format="multipart")
    return ProblemReport.objects.get()


def test_report_with_screenshot(auth_client, user, settings):
    data = {"text": "Button is broken", "page": "/tasks/5", "screenshot": make_image("Ali.png")}

    response = auth_client.post(URL, data, format="multipart", HTTP_USER_AGENT="Chrome")

    assert response.status_code == 201
    assert "screenshot" not in response.data
    report = ProblemReport.objects.get()
    assert (report.user, report.page, report.browser) == (user, "/tasks/5", "Chrome")
    assert report.screenshot.path.startswith(str(settings.PRIVATE_MEDIA_ROOT))
    assert "Ali" not in report.screenshot.name


def test_guest_can_report_without_screenshot(api_client):
    response = api_client.post(URL, {"text": "Can't log in"})

    assert response.status_code == 201
    assert ProblemReport.objects.get().user is None


def test_bad_reports(api_client):
    fake = SimpleUploadedFile("a.png", b"not an image", content_type="image/png")

    assert api_client.post(URL, {"text": ""}).status_code == 400
    assert api_client.post(URL, {"text": "x", "screenshot": fake}, format="multipart").status_code == 400
    assert api_client.get(URL).status_code == 405


def test_report_limit(api_client):
    for _ in range(10):
        assert api_client.post(URL, {"text": "Problem"}).status_code == 201

    assert api_client.post(URL, {"text": "Problem"}).status_code == 429


def test_only_staff_with_permission_sees_screenshot(client, report):
    url = f"/admin/core/problemreport/{report.pk}/screenshot/"
    staff = User.objects.create_user("+992901111111", is_staff=True)
    assert client.get(url).status_code == 302

    login_staff(client, staff)
    assert client.get(url).status_code == 403

    staff.groups.add(Group.objects.get(name="Moderator"))
    assert client.get(url).status_code == 200


def test_admin_pages_open(client, admin_user, report):
    login_staff(client, admin_user)
    assert client.get("/admin/core/problemreport/").status_code == 200
    assert client.get(f"/admin/core/problemreport/{report.pk}/change/").status_code == 200
