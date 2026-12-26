import pytest
from django.contrib.auth.models import Group
from django_otp.plugins.otp_static.models import StaticDevice

from conftest import make_image
from core.models import AuditLog
from users import services
from users.models import User

pytestmark = pytest.mark.django_db

PASSWORD = "Very-strong-123"
TOKEN = "abc12345"


@pytest.fixture
def moderator():
    user = User.objects.create_user("+992902222222", is_staff=True)
    user.groups.add(Group.objects.get(name="Moderator"))
    user.set_password(PASSWORD)
    user.save()
    device = StaticDevice.objects.create(user=user, name="backup")
    device.token_set.create(token=TOKEN)
    return user


def submit_login(client, user, token=""):
    data = {
        "username": user.phone,
        "password": PASSWORD,
        "otp_device": StaticDevice.objects.get(user=user).persistent_id,
        "otp_token": token,
    }
    return client.post("/admin/login/?next=/admin/", data)


def test_password_alone_is_not_enough(client, moderator):
    submit_login(client, moderator)

    assert client.get("/admin/").status_code == 302


def test_wrong_code_is_rejected(client, moderator):
    submit_login(client, moderator, token="wrong")

    assert client.get("/admin/").status_code == 302


def test_right_code_opens_admin(client, moderator):
    submit_login(client, moderator, token=TOKEN)

    assert client.get("/admin/").status_code == 200


def test_passport_is_hidden_without_second_factor(client, moderator):
    executor = User.objects.create_user("+992901111111", is_executor=True)
    verification = services.submit_verification(executor, make_image(), make_image(), make_image())
    client.force_login(moderator)

    response = client.get(f"/admin/users/verification/{verification.pk}/file/passport_front/")

    assert response.status_code == 302
    assert not AuditLog.objects.filter(action="view_passport").exists()
