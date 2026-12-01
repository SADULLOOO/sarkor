from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema, extend_schema_view
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.exceptions import WrongStatus
from core.pagination import NewestFirstPagination

from . import services
from .models import Vacancy, VacancyApplication, VacancyTemplate
from .serializers import (
    ApplicationSerializer,
    ApplicationStatusSerializer,
    VacancySerializer,
    VacancyTemplateSerializer,
)


class VacancyTemplateListView(generics.ListAPIView):
    queryset = VacancyTemplate.objects.all()
    serializer_class = VacancyTemplateSerializer
    permission_classes = [AllowAny]


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("district", OpenApiTypes.INT),
            OpenApiParameter("schedule", OpenApiTypes.STR, enum=Vacancy.Schedule.values),
            OpenApiParameter("template", OpenApiTypes.INT),
        ]
    ),
    close=extend_schema(request=None),
    extend=extend_schema(request=None),
    apply=extend_schema(request=ApplicationSerializer, responses={201: ApplicationSerializer}),
    applications=extend_schema(responses=ApplicationSerializer(many=True)),
    change_application=extend_schema(request=ApplicationStatusSerializer, responses=ApplicationSerializer),
    my_applications=extend_schema(responses=ApplicationSerializer(many=True)),
)
class VacancyViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = VacancySerializer
    pagination_class = NewestFirstPagination
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Vacancy.objects.none()

        queryset = Vacancy.objects.select_related("district", "employer").annotate(
            applications_count=Count("applications")
        )
        if self.action == "my":
            return queryset.filter(employer=self.request.user)
        if self.action in ("list", "retrieve", "apply"):
            queryset = queryset.filter(status=Vacancy.Status.ACTIVE, expires_at__gt=timezone.now())
        if self.action == "list":
            queryset = self._apply_filters(queryset)
        if self.action in ("partial_update", "close", "extend", "applications", "change_application"):
            queryset = queryset.filter(employer=self.request.user)
        return queryset

    def _apply_filters(self, queryset):
        params = self.request.query_params
        if params.get("district"):
            queryset = queryset.filter(district_id=params["district"])
        if params.get("schedule"):
            queryset = queryset.filter(schedule=params["schedule"])
        if params.get("template"):
            queryset = queryset.filter(template_id=params["template"])
        return queryset

    def perform_create(self, serializer):
        serializer.save(employer=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.status != Vacancy.Status.ACTIVE:
            raise WrongStatus
        serializer.save()

    @action(detail=False)
    def my(self, request):
        return self.list(request)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        vacancy = services.close(self.get_object(), request.user)
        return Response(self.get_serializer(vacancy).data)

    @action(detail=True, methods=["post"])
    def extend(self, request, pk=None):
        vacancy = services.extend(self.get_object(), request.user)
        return Response(self.get_serializer(vacancy).data)

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        serializer = ApplicationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = services.apply(
            self.get_object(), request.user, serializer.validated_data.get("cover_text", "")
        )
        return Response(ApplicationSerializer(application).data, status=status.HTTP_201_CREATED)

    @action(detail=True)
    def applications(self, request, pk=None):
        vacancy = self.get_object()
        items = vacancy.applications.select_related("applicant__executor_profile", "vacancy")
        return Response(ApplicationSerializer(items, many=True).data)

    @action(detail=True, methods=["patch"], url_path=r"applications/(?P<application_id>\d+)")
    def change_application(self, request, pk=None, application_id=None):
        vacancy = self.get_object()
        application = get_object_or_404(vacancy.applications, pk=application_id)
        serializer = ApplicationStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = services.change_application_status(
            application, request.user, serializer.validated_data["status"]
        )
        return Response(ApplicationSerializer(application).data)

    @action(detail=False, url_path="applications/my")
    def my_applications(self, request):
        items = VacancyApplication.objects.filter(applicant=request.user).select_related("vacancy")
        return Response(ApplicationSerializer(items, many=True).data)
