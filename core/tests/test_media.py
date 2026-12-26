import pytest


def save_file(folder, name, content=b"data"):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@pytest.mark.parametrize(
    ("name", "content_type"),
    [("crane.jpg", "image/jpeg"), ("crane.PNG", "image/png"), ("crane.webp", "image/webp")],
)
def test_photo_opens_without_debug(client, settings, name, content_type):
    assert settings.DEBUG is False
    save_file(settings.MEDIA_ROOT, f"tasks/photos/{name}", b"photo")

    response = client.get(f"/media/tasks/photos/{name}")

    assert response.status_code == 200
    assert response["Content-Type"] == content_type
    assert "attachment" not in response["Content-Disposition"]
    assert b"".join(response.streaming_content) == b"photo"


@pytest.mark.parametrize("name", ["page.html", "image.svg", "script.js", "noextension"])
def test_other_files_are_only_downloaded(client, settings, name):
    save_file(settings.MEDIA_ROOT, f"tasks/voice/{name}", b"<script>alert(1)</script>")

    response = client.get(f"/media/tasks/voice/{name}")

    assert response["Content-Type"] == "application/octet-stream"
    assert response["Content-Disposition"] == "attachment"
    assert response["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("path", ["nothing.jpg", "tasks/"])
def test_missing_file_is_not_found(client, settings, path):
    save_file(settings.MEDIA_ROOT, "tasks/photo.jpg")

    assert client.get(f"/media/{path}").status_code == 404


@pytest.mark.parametrize("folder", ["..", "%2e%2e"])
def test_private_files_are_closed(client, settings, folder):
    save_file(settings.PRIVATE_MEDIA_ROOT, "passport.jpg")

    assert client.get(f"/media/{folder}/private_media/passport.jpg").status_code == 400
