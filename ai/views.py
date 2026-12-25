from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .serializers import ClassifyResponseSerializer, ClassifySerializer


class ClassifyView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai"

    @extend_schema(
        request=ClassifySerializer,
        responses=ClassifyResponseSerializer,
        description="Suggests a category for the order text. Category is null when AI can't help.",
    )
    def post(self, request):
        serializer = ClassifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category, is_urgent = services.suggest_category(serializer.validated_data["text"])
        data = {"category": category, "is_urgent": is_urgent}
        return Response(ClassifyResponseSerializer(data).data)
