from rest_framework import generics

from . import services
from .models import Complaint, RiskSignal
from .serializers import ComplaintSerializer


class ComplaintListCreateView(generics.ListCreateAPIView):
    """POST a complaint, GET the complaints I sent."""

    serializer_class = ComplaintSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Complaint.objects.none()
        return Complaint.objects.filter(author=self.request.user).order_by("-created_at")

    def perform_create(self, serializer):
        complaint = serializer.save(author=self.request.user)

        target = complaint.target_user
        if target is None and complaint.task:
            target = complaint.task.customer
        if target is None and complaint.vacancy:
            target = complaint.vacancy.employer

        if target:
            if complaint.target_user is None:
                complaint.target_user = target
                complaint.save(update_fields=["target_user"])
            services.add_signal(
                target, RiskSignal.Kind.COMPLAINT, task=complaint.task, complaint_id=complaint.id
            )
