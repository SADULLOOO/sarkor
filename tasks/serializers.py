from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from catalog.models import Category, District
from catalog.serializers import CategorySerializer, DistrictSerializer
from chat.masking import mask_contacts
from core.validators import MAX_ID, validate_image_size
from users.models import User
from users.public import public_name

from .models import Response, Review, Task, TaskPhoto


class TaskPhotoSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(validators=[validate_image_size])

    class Meta:
        model = TaskPhoto
        fields = ["id", "image"]


class TaskUserSerializer(serializers.Serializer):
    # Guests get null.
    id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    trust_level = serializers.CharField()


class TaskSerializer(serializers.ModelSerializer):
    category = CategorySerializer()
    district = DistrictSerializer()
    photos = TaskPhotoSerializer(many=True)
    customer = TaskUserSerializer()
    executor = TaskUserSerializer(allow_null=True)
    responses_count = serializers.IntegerField(read_only=True)
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = [
            "id",
            "type",
            "status",
            "category",
            "description",
            "photos",
            "voice",
            "district",
            "address",
            "latitude",
            "longitude",
            "timing",
            "scheduled_at",
            "budget",
            "customer",
            "executor",
            "responses_count",
            "is_mine",
            "created_at",
        ]

    def get_is_mine(self, task) -> bool:
        return task.customer_id == self.context["request"].user.id

    def to_representation(self, task):
        data = super().to_representation(task)
        user = self.context["request"].user

        # Exact address and phones are shown only to the customer and the selected executor.
        if task.is_participant(user):
            if task.executor_id:
                data["customer"]["phone"] = task.customer.phone
                data["executor"]["phone"] = task.executor.phone
        else:
            for field in ("address", "latitude", "longitude"):
                data[field] = None

        if task.type == Task.Type.DELIVERY:
            delivery = task.delivery
            data["delivery"] = {
                "id": delivery.id,
                "declared_value": str(delivery.declared_value),
                "deadline": delivery.deadline,
            }
            if task.is_participant(user):
                data["delivery"]["to_address"] = delivery.to_address

        if not user.is_authenticated:
            self._hide_from_guest(task, data)
        return data

    def _hide_from_guest(self, task, data):
        data["customer"]["id"] = None
        data["customer"]["name"] = public_name(task.customer)
        data["description"] = mask_contacts(task.description)[0]
        # The voice message can contain a phone or an address.
        data["voice"] = None


class TaskFilterSerializer(serializers.Serializer):
    search = serializers.CharField(min_length=2, max_length=100, required=False)
    category = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)
    district = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)
    type = serializers.ChoiceField(choices=Task.Type.choices, required=False)


class TaskWriteSerializer(serializers.ModelSerializer):
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True))
    district = serializers.PrimaryKeyRelatedField(queryset=District.objects.all())

    class Meta:
        model = Task
        fields = [
            "category",
            "description",
            "voice",
            "district",
            "address",
            "latitude",
            "longitude",
            "timing",
            "scheduled_at",
            "budget",
        ]

    def validate_budget(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError(_("Budget must be greater than zero."))
        return value

    def validate(self, attrs):
        timing = attrs.get("timing", getattr(self.instance, "timing", Task.Timing.TODAY))
        scheduled_at = attrs.get("scheduled_at", getattr(self.instance, "scheduled_at", None))

        if timing == Task.Timing.SCHEDULED:
            if not scheduled_at:
                raise serializers.ValidationError({"scheduled_at": [_("Choose date and time.")]})
            if scheduled_at <= timezone.now():
                raise serializers.ValidationError({"scheduled_at": [_("Date must be in the future.")]})
        else:
            attrs["scheduled_at"] = None

        if self.instance and self.instance.type == Task.Type.DELIVERY:
            return attrs
        if timing == Task.Timing.URGENT:
            attrs["type"] = Task.Type.URGENT
        else:
            attrs["type"] = Task.Type.ONE_OFF
        return attrs


class ResponseExecutorSerializer(serializers.Serializer):
    """Executor card inside a response: trust level and what is missing in the profile."""

    def _url(self, file):
        request = self.context.get("request")
        return request.build_absolute_uri(file.url) if request else file.url

    def to_representation(self, user):
        profile = getattr(user, "executor_profile", None)
        missing = []
        if not profile or not profile.photo:
            missing.append("photo")
        if not profile or not profile.reviews_count:
            missing.append("reviews")
        if user.trust_level not in (User.TrustLevel.VERIFIED, User.TrustLevel.RELIABLE):
            missing.append("verification")

        data = {
            "id": user.id,
            "name": user.name,
            "trust_level": user.trust_level,
            "photo": self._url(profile.photo) if profile and profile.photo else None,
            "rating": str(profile.rating) if profile else "0.00",
            "reviews_count": profile.reviews_count if profile else 0,
            "completed_count": profile.completed_count if profile else 0,
            "missing": missing,
        }
        # Portfolio is shown only for a filled profile and higher.
        if profile and user.trust_level != User.TrustLevel.NEWBIE:
            data["portfolio"] = [self._url(photo.image) for photo in profile.portfolio.all()[:6]]
        return data


class ResponseSerializer(serializers.ModelSerializer):
    executor = ResponseExecutorSerializer(read_only=True)

    class Meta:
        model = Response
        fields = ["id", "executor", "price", "comment", "status", "created_at"]
        read_only_fields = ["status"]


class SelectExecutorSerializer(serializers.Serializer):
    response = serializers.IntegerField()


class ReviewSerializer(serializers.ModelSerializer):
    author = TaskUserSerializer(read_only=True)
    rating = serializers.IntegerField(min_value=1, max_value=5)

    class Meta:
        model = Review
        fields = ["id", "task", "author", "rating", "text", "created_at"]
        read_only_fields = ["task"]
