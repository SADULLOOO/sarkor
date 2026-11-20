from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import NewestFirstPagination

from . import services
from .models import Conversation
from .serializers import ConversationSerializer, MessageSerializer, StartConversationSerializer


def my_conversations(user):
    return Conversation.objects.filter(Q(customer=user) | Q(executor=user)).select_related("task_response")


class ConversationListView(generics.ListAPIView):
    serializer_class = ConversationSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        user = self.request.user
        unread = Count("messages", filter=Q(messages__read_at__isnull=True) & ~Q(messages__author=user))
        return my_conversations(user).annotate(unread_count=unread)

    @extend_schema(request=StartConversationSerializer, responses=ConversationSerializer)
    def post(self, request):
        serializer = StartConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("response"):
            conversation = services.get_or_create_for_response(data["response"], request.user)
        else:
            conversation = services.get_or_create_for_application(data["application"], request.user)
        return Response(ConversationSerializer(conversation, context={"request": request}).data)


class MessageListView(generics.ListCreateAPIView):
    serializer_class = MessageSerializer
    pagination_class = NewestFirstPagination

    def get_conversation(self):
        return get_object_or_404(my_conversations(self.request.user), pk=self.kwargs["pk"])

    @extend_schema(
        parameters=[
            OpenApiParameter("after", OpenApiTypes.INT, description="Only messages newer than this id")
        ]
    )
    def get(self, request, *args, **kwargs):
        after = request.query_params.get("after")
        if after:
            # Polling: the app sends the last id it has and gets only new messages, oldest first.
            messages = self.get_conversation().messages.filter(id__gt=after).order_by("created_at")
            return Response(MessageSerializer(messages, many=True, context={"request": request}).data)
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        return self.get_conversation().messages.all()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = services.send_message(
            self.get_conversation(),
            request.user,
            text=serializer.validated_data.get("text", ""),
            photo=serializer.validated_data.get("photo"),
        )
        return Response(self.get_serializer(message).data, status=status.HTTP_201_CREATED)


class MarkReadView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        conversation = get_object_or_404(my_conversations(request.user), pk=pk)
        services.mark_as_read(conversation, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
