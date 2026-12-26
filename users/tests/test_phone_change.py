import pytest
from django.core.cache import cache

from conftest import client_for
from core.models import AuditLog
from core.sms import SmsProvider
from safety.models import BlacklistEntry
from users.models import User
from users.services import OTP_MAX_ATTEMPTS, OTP_REQUEST_LIMIT

pytestmark = pytest.mark.django_db

REQUEST_URL = "/api/v1/me/phone/request"
CONFIRM_URL = "/api/v1/me/phone/confirm"
OLD_PHONE = "+992901234567"
NEW_PHONE = "+992907654321"


class NoDebugSmsProvider(SmsProvider):
    def send(self, phone, message):
        pass


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def request_codes(client):
    response = client.post(REQUEST_URL, {"new_phone": NEW_PHONE})
    assert response.status_code == 200
    return response.data["debug_old_code"], response.data["debug_new_code"]


def test_change_phone(auth_client, user, caplog):
    with caplog.at_level("INFO"):
        old_code, new_code = request_codes(auth_client)
    assert f"SMS to {OLD_PHONE}" in caplog.text
    assert f"SMS to {NEW_PHONE}" in caplog.text

    response = auth_client.post(CONFIRM_URL, {"old_code": old_code, "new_code": new_code})

    assert response.status_code == 200
    assert response.data["phone"] == NEW_PHONE
    user.refresh_from_db()
    assert user.phone == NEW_PHONE
    log = AuditLog.objects.get(action="change_phone")
    assert log.details == {"old_phone": OLD_PHONE, "new_phone": NEW_PHONE}
    assert auth_client.get("/api/v1/me").status_code == 200


@pytest.mark.parametrize("wrong_field", ["old_code", "new_code"])
def test_both_codes_must_be_right(auth_client, user, wrong_field):
    old_code, new_code = request_codes(auth_client)
    codes = {"old_code": old_code, "new_code": new_code}
    codes[wrong_field] = wrong(codes[wrong_field])

    response = auth_client.post(CONFIRM_URL, codes)

    assert response.status_code == 400
    assert list(response.data["fields"]) == [wrong_field]
    user.refresh_from_db()
    assert user.phone == OLD_PHONE


def test_codes_work_once(auth_client):
    old_code, new_code = request_codes(auth_client)
    codes = {"old_code": old_code, "new_code": new_code}

    assert auth_client.post(CONFIRM_URL, codes).status_code == 200
    assert auth_client.post(CONFIRM_URL, codes).status_code == 400


def test_codes_do_not_work_for_login(auth_client, api_client):
    _old_code, new_code = request_codes(auth_client)

    response = api_client.post("/api/v1/auth/otp/verify", {"phone": NEW_PHONE, "code": new_code})

    assert response.status_code == 400


def test_codes_of_another_user_do_not_work(auth_client):
    old_code, new_code = request_codes(auth_client)
    other = User.objects.create_user("+992900000001")

    response = client_for(other).post(CONFIRM_URL, {"old_code": old_code, "new_code": new_code})

    assert response.status_code == 400


def test_lock_after_too_many_wrong_attempts(auth_client):
    old_code, new_code = request_codes(auth_client)
    for _ in range(OTP_MAX_ATTEMPTS):
        auth_client.post(CONFIRM_URL, {"old_code": wrong(old_code), "new_code": new_code})

    response = auth_client.post(CONFIRM_URL, {"old_code": old_code, "new_code": new_code})

    assert response.status_code == 429


def test_request_limit(auth_client):
    for number in range(OTP_REQUEST_LIMIT):
        assert auth_client.post(REQUEST_URL, {"new_phone": f"+99290000000{number}"}).status_code == 200

    assert auth_client.post(REQUEST_URL, {"new_phone": NEW_PHONE}).status_code == 429


def test_taken_or_same_or_bad_number(auth_client):
    User.objects.create_user(NEW_PHONE)

    for phone in (NEW_PHONE, OLD_PHONE, "123"):
        response = auth_client.post(REQUEST_URL, {"new_phone": phone})
        assert response.status_code == 400
        assert "new_phone" in response.data["fields"]


def test_number_taken_while_waiting_for_codes(auth_client, user):
    old_code, new_code = request_codes(auth_client)
    User.objects.create_user(NEW_PHONE)

    response = auth_client.post(CONFIRM_URL, {"old_code": old_code, "new_code": new_code})

    assert response.status_code == 400
    user.refresh_from_db()
    assert user.phone == OLD_PHONE
    assert not AuditLog.objects.filter(action="change_phone").exists()


def test_blacklisted_number(auth_client):
    BlacklistEntry.objects.create(phone=NEW_PHONE, reason="Fraud")

    assert auth_client.post(REQUEST_URL, {"new_phone": NEW_PHONE}).status_code == 403


def test_needs_login(api_client):
    assert api_client.post(REQUEST_URL, {"new_phone": NEW_PHONE}).status_code == 401
    assert api_client.post(CONFIRM_URL, {}).status_code == 401


def test_codes_are_not_returned_with_a_real_sms_provider(auth_client, user, monkeypatch):
    monkeypatch.setattr("users.phone_change.get_sms_provider", NoDebugSmsProvider)

    response = auth_client.post(REQUEST_URL, {"new_phone": NEW_PHONE})

    assert list(response.data) == ["detail"]
    assert cache.get(f"phone-change:pending:{user.id}") is not None


def test_error_is_translated(auth_client):
    response = auth_client.post(REQUEST_URL, {"new_phone": OLD_PHONE}, HTTP_ACCEPT_LANGUAGE="tg")

    assert response.data["fields"]["new_phone"] == ["Ин аллакай рақами шумост."]
