from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle

from .serializers import ProblemReportSerializer


class ProblemReportView(generics.CreateAPIView):
    """The "Report a problem" button. Works without login."""

    serializer_class = ProblemReportSerializer
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "problem_report"

    @extend_schema(request={"multipart/form-data": ProblemReportSerializer})
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def perform_create(self, serializer):
        user = self.request.user if self.request.user.is_authenticated else None
        browser = self.request.headers.get("User-Agent", "")[:300]
        serializer.save(user=user, browser=browser)
