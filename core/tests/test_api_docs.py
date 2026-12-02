import pytest

pytestmark = pytest.mark.django_db


def test_schema_is_public(api_client):
    response = api_client.get("/api/schema/")

    assert response.status_code == 200
    assert b"/api/v1/auth/otp/request" in response.content
    assert b"debug_code" in response.content
    assert b"/api/v1/tasks/{id}/select" in response.content


def test_swagger_page_opens(api_client):
    assert api_client.get("/api/docs/").status_code == 200


def test_docs_ignore_bad_token(api_client):
    api_client.credentials(HTTP_AUTHORIZATION="Bearer expired.or.wrong")

    assert api_client.get("/api/docs/").status_code == 200
    assert api_client.get("/api/schema/").status_code == 200
