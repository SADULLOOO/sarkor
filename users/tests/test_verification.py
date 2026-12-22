import os

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from rest_framework.exceptions import PermissionDenied, ValidationError

from conftest import client_for, login_staff, make_image
from core.models import AuditLog
from users import services
from users.models import User, Verification

pytestmark = pytest.mark.django_db

URL = "/api/v1/me/verification"


def documents():
    return {
        "passport_front": make_image("front.png"),
        "passport_back": make_image("back.png"),
        "selfie_with_passport": make_image("selfie.png"),
    }


@pytest.fixture
def executor():
    return User.objects.create_user("+992901111111", name="Ali", is_executor=True)


@pytest.fixture
def moderator():
    user = User.objects.create_user("+992902222222", is_staff=True)
    user.groups.add(Group.objects.get(name="Moderator"))
    return user


@pytest.fixture
def verification(executor):
    return services.submit_verification(executor, **documents())


def test_submit_documents(executor):
    response = client_for(executor).post(URL, documents(), format="multipart")

    assert response.status_code == 201
    assert response.data["status"] == "pending"
    assert "passport_front" not in response.data


def test_files_are_stored_outside_media(verification):
    path = verification.passport_front.path

    assert path.startswith(str(settings.PRIVATE_MEDIA_ROOT))
    assert not path.startswith(str(settings.MEDIA_ROOT))
    assert "front" not in path


def test_all_three_photos_are_required(executor):
    response = client_for(executor).post(URL, {"passport_front": make_image()}, format="multipart")

    assert response.status_code == 400
    assert {"passport_back", "selfie_with_passport"} <= set(response.data["fields"])


def test_cannot_submit_twice_while_pending(executor, verification):
    response = client_for(executor).post(URL, documents(), format="multipart")

    assert response.status_code == 409


def test_get_status(executor, verification):
    response = client_for(executor).get(URL)

    assert response.data["status"] == "pending"


def test_get_status_without_documents(executor):
    assert client_for(executor).get(URL).status_code == 404


def test_approve_makes_user_verified(verification, moderator, executor):
    services.approve_verification(verification.pk, moderator)

    executor.refresh_from_db()
    verification.refresh_from_db()
    assert executor.trust_level == User.TrustLevel.VERIFIED
    assert verification.moderator == moderator
    assert AuditLog.objects.filter(action="approve_verification", actor=moderator).exists()


def test_reject_needs_reason(verification, moderator):
    with pytest.raises(ValidationError):
        services.reject_verification(verification.pk, moderator, "  ")

    services.reject_verification(verification.pk, moderator, "Photo is blurry")

    verification.refresh_from_db()
    assert verification.status == Verification.Status.REJECTED
    assert verification.reject_reason == "Photo is blurry"


def test_can_send_again_after_reject(executor, verification, moderator):
    services.reject_verification(verification.pk, moderator, "Photo is blurry")

    response = client_for(executor).post(URL, documents(), format="multipart")

    assert response.status_code == 201


def test_regular_user_cannot_approve(verification, executor):
    stranger = User.objects.create_user("+992903333333")

    with pytest.raises(PermissionDenied):
        services.approve_verification(verification.pk, stranger)

    executor.refresh_from_db()
    assert executor.trust_level == User.TrustLevel.NEWBIE


def test_caution_level_is_kept(verification, moderator, executor):
    executor.trust_level = User.TrustLevel.CAUTION
    executor.save()

    services.approve_verification(verification.pk, moderator)

    executor.refresh_from_db()
    assert executor.trust_level == User.TrustLevel.CAUTION


def test_moderator_sees_passport_in_admin_and_it_is_logged(client, verification, moderator):
    login_staff(client, moderator)

    response = client.get(f"/admin/users/verification/{verification.pk}/file/passport_front/")

    assert response.status_code == 200
    assert AuditLog.objects.filter(action="view_passport", actor=moderator).count() == 1


def test_regular_staff_cannot_see_passport(client, verification):
    staff = User.objects.create_user("+992904444444", is_staff=True)
    login_staff(client, staff)

    response = client.get(f"/admin/users/verification/{verification.pk}/file/passport_front/")

    assert response.status_code == 403


def test_admin_approve_button(client, verification, moderator, executor):
    login_staff(client, moderator)

    response = client.post(f"/admin/users/verification/{verification.pk}/change/", {"_approve": "1"})

    assert response.status_code == 302
    executor.refresh_from_db()
    assert executor.trust_level == User.TrustLevel.VERIFIED


def test_admin_reject_button(client, verification, moderator):
    login_staff(client, moderator)

    client.post(
        f"/admin/users/verification/{verification.pk}/change/",
        {"_reject": "1", "reject_reason": "Not readable"},
    )

    verification.refresh_from_db()
    assert verification.status == Verification.Status.REJECTED


def test_files_are_deleted_with_verification(verification):
    path = verification.passport_front.path

    verification.delete()

    assert not os.path.exists(path)
