from django.conf import settings
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import NewestFirstPagination

from . import services
from .models import Notification, PushSubscription
from .serializers import (
    MarkReadSerializer,
    NotificationSerializer,
    NotificationSettingsSerializer,
    PushSubscribeSerializer,
    PushUnsubscribeSerializer,
)


class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer
    pagination_class = NewestFirstPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return Notification.objects.filter(user=self.request.user)


class MarkReadView(APIView):
    @extend_schema(
        request=MarkReadSerializer, responses={204: None}, description="Without ids marks all as read."
    )
    def post(self, request):
        serializer = MarkReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.mark_read(request.user, serializer.validated_data.get("ids"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationSettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = NotificationSettingsSerializer
    http_method_names = ["get", "patch"]

    def get_object(self):
        return services.get_settings(self.request.user)


class PushPublicKeyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({"public_key": settings.VAPID_PUBLIC_KEY})


class PushSubscribeView(APIView):
    @extend_schema(request=PushSubscribeSerializer, responses={201: None})
    def post(self, request):
        serializer = PushSubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        keys = serializer.validated_data["keys"]
        services.subscribe(request.user, serializer.validated_data["endpoint"], keys["p256dh"], keys["auth"])
        return Response(status=status.HTTP_201_CREATED)


class PushUnsubscribeView(APIView):
    @extend_schema(request=PushUnsubscribeSerializer, responses={204: None})
    def post(self, request):
        serializer = PushUnsubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        PushSubscription.objects.filter(
            user=request.user, endpoint=serializer.validated_data["endpoint"]
        ).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
