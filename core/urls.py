from django.urls import path

from . import views

urlpatterns = [
    path("problem-reports", views.ProblemReportView.as_view(), name="problem-report"),
]
