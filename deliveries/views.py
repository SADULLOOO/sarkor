from django.db.models import Q
from django.http import Http404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from tasks.models import Task

from . import services, tracking
from .models import Delivery
from .serializers import (
    CodeWithPhotoSerializer,
    DeliveryCreateSerializer,
    DeliverySerializer,
    LocationSerializer,
    TrackingSerializer,
)


class DeliveryCreateView(generics.CreateAPIView):
    serializer_class = DeliveryCreateSerializer

    @extend_schema(
        request={"multipart/form-data": DeliveryCreateSerializer}, responses={201: DeliverySerializer}
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delivery = services.create_delivery(request.user, serializer.validated_data)
        data = DeliverySerializer(delivery, context={"request": request}).data
        return Response(data, status=status.HTTP_201_CREATED)


class DeliveryDetailView(generics.RetrieveAPIView):
    serializer_class = DeliverySerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Delivery.objects.none()
        user = self.request.user
        return Delivery.objects.select_related("task").filter(Q(task__customer=user) | Q(task__executor=user))


class PickupView(APIView):
    @extend_schema(request={"multipart/form-data": CodeWithPhotoSerializer}, responses=DeliverySerializer)
    def post(self, request, pk):
        serializer = CodeWithPhotoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delivery = services.confirm_pickup(pk, request.user, **serializer.validated_data)
        return Response(DeliverySerializer(delivery, context={"request": request}).data)


class HandoverView(APIView):
    @extend_schema(request={"multipart/form-data": CodeWithPhotoSerializer}, responses=DeliverySerializer)
    def post(self, request, pk):
        serializer = CodeWithPhotoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delivery = services.confirm_handover(pk, request.user, **serializer.validated_data)
        return Response(DeliverySerializer(delivery, context={"request": request}).data)


class LocationView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "location"

    @extend_schema(
        request=LocationSerializer,
        responses={204: None},
        description="The courier sends this every 10 seconds between the pickup and the handover.",
    )
    def post(self, request, pk):
        serializer = LocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tracking.save_location(pk, request.user, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TrackView(APIView):
    """Public page for the recipient. Works without login until the delivery is handed over."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "tracking"

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, token):
        delivery = (
            Delivery.objects.select_related("task__executor")
            .filter(tracking_token=token, delivered_at__isnull=True)
            .exclude(task__status=Task.Status.CANCELLED)
            .first()
        )
        if delivery is None:
            raise Http404
        return Response(TrackingSerializer(delivery).data)
