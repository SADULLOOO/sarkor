from rest_framework import serializers

from .models import ProblemReport
from .validators import validate_image_size


class ProblemReportSerializer(serializers.ModelSerializer):
    screenshot = serializers.ImageField(required=False, write_only=True, validators=[validate_image_size])

    class Meta:
        model = ProblemReport
        fields = ["id", "text", "screenshot", "page"]
