from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

from core.media import media_file

urlpatterns = [
    path("admin/", admin.site.urls),
    path("media/<path:path>", media_file),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    path("api/v1/", include("ai.urls")),
    path("api/v1/", include("core.urls")),
    path("api/v1/", include("users.urls")),
    path("api/v1/", include("catalog.urls")),
    path("api/v1/", include("tasks.urls")),
    path("api/v1/", include("deliveries.urls")),
    path("api/v1/", include("chat.urls")),
    path("api/v1/", include("notifications.urls")),
    path("api/v1/", include("vacancies.urls")),
    path("api/v1/", include("safety.urls")),
]
