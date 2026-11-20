from rest_framework import serializers

from core.validators import validate_image_size

from .models import Conversation, Message


class MessageSerializer(serializers.ModelSerializer):
    photo = serializers.ImageField(required=False, validators=[validate_image_size])

    class Meta:
        model = Message
        fields = ["id", "author", "text", "photo", "is_masked", "read_at", "created_at"]
        read_only_fields = ["author", "is_masked", "read_at", "created_at"]


class ConversationSerializer(serializers.ModelSerializer):
    task_id = serializers.IntegerField(source="task_response.task_id", read_only=True)
    last_message = serializers.SerializerMethodField()
    unread_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "task_id",
            "task_response",
            "vacancy_application",
            "customer",
            "executor",
            "last_message",
            "unread_count",
            "updated_at",
        ]

    def get_last_message(self, conversation) -> dict | None:
        message = conversation.messages.order_by("-created_at").first()
        if message is None:
            return None
        return MessageSerializer(message, context=self.context).data


class StartConversationSerializer(serializers.Serializer):
    response = serializers.IntegerField(required=False)
    application = serializers.IntegerField(required=False)

    def validate(self, attrs):
        if not attrs.get("response") and not attrs.get("application"):
            raise serializers.ValidationError("Send response or application id.")
        return attrs
