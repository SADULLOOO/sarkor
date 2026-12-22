from rest_framework import serializers

from catalog.models import District
from catalog.serializers import DistrictSerializer
from chat.masking import mask_contacts
from core.validators import MAX_ID
from users.public import public_name

from .models import Vacancy, VacancyApplication, VacancyTemplate


class VacancyTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = VacancyTemplate
        fields = ["id", "slug", "name"]


class VacancySerializer(serializers.ModelSerializer):
    district = DistrictSerializer(read_only=True)
    district_id = serializers.PrimaryKeyRelatedField(
        source="district", queryset=District.objects.all(), write_only=True
    )
    template = serializers.PrimaryKeyRelatedField(
        queryset=VacancyTemplate.objects.all(), required=False, allow_null=True
    )
    employer_name = serializers.CharField(source="employer.name", read_only=True)
    applications_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Vacancy
        fields = [
            "id",
            "template",
            "title",
            "salary",
            "district",
            "district_id",
            "schedule",
            "description",
            "requirements",
            "status",
            "expires_at",
            "employer_name",
            "applications_count",
            "created_at",
        ]
        read_only_fields = ["status", "expires_at", "created_at"]
        extra_kwargs = {"title": {"required": False}}

    def validate(self, attrs):
        # The title can come from a template: "Seller", "Driver"...
        template = attrs.get("template")
        if not attrs.get("title") and not getattr(self.instance, "title", ""):
            if template is None:
                raise serializers.ValidationError({"title": ["Choose a template or write the position."]})
            attrs["title"] = template.name
        return attrs

    def to_representation(self, vacancy):
        data = super().to_representation(vacancy)
        if not self.context["request"].user.is_authenticated:
            data["employer_name"] = public_name(vacancy.employer)
            for field in ("title", "description", "requirements"):
                data[field] = mask_contacts(data[field])[0]
        return data


class VacancyFilterSerializer(serializers.Serializer):
    search = serializers.CharField(min_length=2, max_length=100, required=False)
    district = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)
    schedule = serializers.ChoiceField(choices=Vacancy.Schedule.choices, required=False)
    template = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)


class ApplicantSerializer(serializers.Serializer):
    def to_representation(self, user):
        profile = getattr(user, "executor_profile", None)
        data = {
            "id": user.id,
            "name": user.name,
            "trust_level": user.trust_level,
            "rating": None,
            "completed_count": 0,
        }
        if profile:
            data["rating"] = str(profile.rating)
            data["completed_count"] = profile.completed_count
        return data


class ApplicationSerializer(serializers.ModelSerializer):
    applicant = ApplicantSerializer(read_only=True)
    vacancy_title = serializers.CharField(source="vacancy.title", read_only=True)

    class Meta:
        model = VacancyApplication
        fields = ["id", "vacancy", "vacancy_title", "applicant", "cover_text", "status", "created_at"]
        read_only_fields = ["vacancy", "status", "created_at"]


class ApplicationStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[VacancyApplication.Status.INVITED, VacancyApplication.Status.REJECTED]
    )
