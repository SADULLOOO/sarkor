from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register("vacancies", views.VacancyViewSet, basename="vacancy")

urlpatterns = [
    path("vacancy-templates", views.VacancyTemplateListView.as_view(), name="vacancy-templates"),
    *router.urls,
]
