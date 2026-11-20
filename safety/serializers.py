from django.utils.translation import gettext as _
from rest_framework import serializers

from .models import Complaint


class ComplaintSerializer(serializers.ModelSerializer):
    class Meta:
        model = Complaint
        fields = [
            "id",
            "target_user",
            "task",
            "vacancy",
            "reason",
            "text",
            "status",
            "resolution",
            "created_at",
        ]
        read_only_fields = ["status", "resolution", "created_at"]

    def validate(self, attrs):
        if not attrs.get("target_user") and not attrs.get("task") and not attrs.get("vacancy"):
            raise serializers.ValidationError(_("Choose who or what you complain about."))
        if attrs.get("target_user") == self.context["request"].user:
            raise serializers.ValidationError({"target_user": [_("You can't complain about yourself.")]})
        return attrs
