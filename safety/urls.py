from django.urls import path

from . import views

urlpatterns = [
    path("complaints", views.ComplaintListCreateView.as_view(), name="complaints"),
]
