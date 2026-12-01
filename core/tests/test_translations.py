import pytest
from django.utils import translation
from django.utils.translation import gettext as _

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "language, expected",
    [
        ("ru", "Ваш код Саркор: 123456"),
        ("tg", "Рамзи Саркори шумо: 123456"),
        ("en", "Your Sarkor code: 123456"),
    ],
)
def test_sms_text_is_translated(language, expected):
    with translation.override(language):
        assert _("Your Sarkor code: %(code)s") % {"code": "123456"} == expected


def test_api_errors_follow_accept_language(api_client):
    response = api_client.post("/api/v1/auth/otp/request", {"phone": "123"}, HTTP_ACCEPT_LANGUAGE="tg")

    assert response.data["message"] == "Маълумоти воридшударо санҷед."
