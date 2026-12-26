import logging

import pytest
import sentry_sdk
from django.core.cache import cache
from rest_framework.test import APIClient
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.transport import Transport

from core.sms import ConsoleSmsProvider
from server.sentry import setup_sentry

pytestmark = pytest.mark.django_db

PHONE = "+992901234567"
CODE = "482913"


class FakeTransport(Transport):
    def __init__(self):
        super().__init__()
        self.events = []
        self.sent = ""

    def capture_envelope(self, envelope):
        self.sent += envelope.serialize().decode()
        event = envelope.get_event()
        if event is not None:
            self.events.append(event)


@pytest.fixture
def sentry():
    transport = FakeTransport()
    setup_sentry("https://key@example.com/1", environment="test", transport=transport)
    yield transport
    sentry_sdk.init()


def fail_with_private_data(phone, language):
    code = CODE
    cache.set(f"otp:code:{phone}", code)
    ConsoleSmsProvider().send(phone, f"Your Sarkor code: {code}")
    logging.getLogger("other").warning("Gateway refused %s", phone)
    raise RuntimeError(f"Could not send SMS to {phone}")


def test_error_is_sent_without_private_data(sentry, monkeypatch):
    monkeypatch.setattr("users.services.request_otp", fail_with_private_data)
    client = APIClient(raise_request_exception=False)

    response = client.post(
        f"/api/v1/auth/otp/request?note={CODE}",
        {"phone": PHONE},
        format="json",
        HTTP_USER_AGENT="secret-agent",
        HTTP_COOKIE="session=secret-cookie",
        HTTP_X_DEVICE_FINGERPRINT="secret-device",
    )

    assert response.status_code == 500
    sentry_sdk.flush()
    assert len(sentry.events) == 1
    assert "Could not send SMS to +992*********" in sentry.sent
    assert "fail_with_private_data" in sentry.sent
    for private in ("901234567", CODE, "secret-agent", "secret-cookie", "secret-device"):
        assert private not in sentry.sent


def test_expected_errors_are_not_sent(sentry, api_client):
    assert api_client.get("/api/v1/me").status_code == 401
    assert api_client.get("/api/v1/tasks", {"category": "abc"}).status_code == 400

    assert sentry.events == []


def test_logs_are_not_sent(sentry):
    integration = sentry_sdk.get_client().get_integration(LoggingIntegration)

    assert integration._logs_handler is None
    assert integration._breadcrumb_handler is None
