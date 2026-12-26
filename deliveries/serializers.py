import math

from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from catalog.models import District
from core.validators import validate_image_size
from tasks.models import Task
from users.models import phone_validator

from .models import Delivery
from .services import tracking_url
from .tracking import last_location, minutes_to_arrival


class DeliveryCreateSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=2000)
    from_district = serializers.PrimaryKeyRelatedField(queryset=District.objects.all())
    from_address = serializers.CharField(max_length=255)
    from_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    from_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    to_address = serializers.CharField(max_length=255)
    to_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    to_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    cargo_photo = serializers.ImageField(validators=[validate_image_size])
    declared_value = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    recipient_name = serializers.CharField(max_length=100)
    recipient_phone = serializers.CharField(validators=[phone_validator])
    deadline = serializers.DateTimeField(required=False)
    budget = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, min_value=1)

    def validate_deadline(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError(_("Deadline must be in the future."))
        return value


class DeliverySerializer(serializers.ModelSerializer):
    task_id = serializers.IntegerField(read_only=True)
    status = serializers.CharField(source="task.status", read_only=True)

    class Meta:
        model = Delivery
        fields = [
            "id",
            "task_id",
            "status",
            "from_address",
            "from_latitude",
            "from_longitude",
            "to_address",
            "to_latitude",
            "to_longitude",
            "cargo_photo",
            "declared_value",
            "recipient_name",
            "recipient_phone",
            "deadline",
            "pickup_photo",
            "handover_photo",
            "picked_up_at",
            "delivered_at",
        ]

    def to_representation(self, delivery):
        data = super().to_representation(delivery)
        user = self.context["request"].user

        # Only the sender sees the pickup code and the link to share with the recipient.
        if delivery.task.customer_id == user.id:
            data["pickup_code"] = delivery.pickup_code
            data["tracking_url"] = tracking_url(delivery)
        return data


class CodeWithPhotoSerializer(serializers.Serializer):
    code = serializers.RegexField(r"^\d{4}$")
    photo = serializers.ImageField(validators=[validate_image_size])


class LocationSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    accuracy = serializers.FloatField(min_value=0, max_value=100_000, required=False, allow_null=True)

    def validate(self, attrs):
        for value in attrs.values():
            if value is not None and not math.isfinite(value):
                raise serializers.ValidationError(_("Wrong coordinates."))
        if attrs.get("accuracy") is not None:
            attrs["accuracy"] = round(attrs["accuracy"])
        return attrs


class TrackingSerializer(serializers.Serializer):
    STATUS_NAMES = {
        Task.Status.OPEN: "searching_courier",
        Task.Status.ASSIGNED: "courier_assigned",
        Task.Status.IN_PROGRESS: "in_transit",
    }

    def to_representation(self, delivery):
        task = delivery.task
        courier = None
        if task.executor:
            courier = {
                "name": task.executor.name,
                "trust_level": task.executor.trust_level,
                "phone": task.executor.phone,
            }

        location = None
        minutes = None
        point = last_location(delivery)
        if point:
            location = {
                "latitude": point.latitude,
                "longitude": point.longitude,
                "accuracy": point.accuracy,
                "seconds_ago": int((timezone.now() - point.created_at).total_seconds()),
            }
            minutes = minutes_to_arrival(delivery, point)

        return {
            "status": self.STATUS_NAMES.get(task.status, task.status),
            "recipient_name": delivery.recipient_name,
            "deadline": delivery.deadline,
            "picked_up_at": delivery.picked_up_at,
            "courier": courier,
            "location": location,
            "minutes_to_arrival": minutes,
        }
