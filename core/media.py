from pathlib import Path

from django.conf import settings
from django.views.static import serve

# Only these files open in the browser. Anything else is downloaded: an uploaded
# HTML page must not run on the same domain as the admin.
SAFE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
}


def media_file(request, path):
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    if response.status_code != 200:
        return response

    content_type = SAFE_TYPES.get(Path(path).suffix.lower())
    if content_type:
        response["Content-Type"] = content_type
        response["Cache-Control"] = "public, max-age=86400"
    else:
        response["Content-Type"] = "application/octet-stream"
        response["Content-Disposition"] = "attachment"
    return response
