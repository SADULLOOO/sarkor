from django.urls import path

from . import views

urlpatterns = [
    path("ai/classify", views.ClassifyView.as_view(), name="ai-classify"),
]
