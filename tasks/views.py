from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.exceptions import WrongStatus
from core.models import PlatformSettings
from core.pagination import NewestFirstPagination
from core.throttling import GuestBrowseThrottle
from safety import services as safety
from safety.models import RiskSignal
from users.permissions import IsExecutor, IsNotBlocked

from . import services
from .models import Response as TaskResponse
from .models import Review, Task
from .serializers import (
    ResponseSerializer,
    ReviewSerializer,
    SelectExecutorSerializer,
    TaskFilterSerializer,
    TaskPhotoSerializer,
    TaskSerializer,
    TaskWriteSerializer,
)
from .tasks import WIDEN_URGENT_AFTER, broadcast_urgent_task, widen_urgent_task

GUEST_ACTIONS = ("list", "retrieve")


def tasks_with_details():
    return (
        Task.objects.select_related("category", "district", "customer", "executor", "delivery")
        .prefetch_related("photos")
        .annotate(responses_count=Count("responses"))
    )


@extend_schema_view(
    list=extend_schema(
        description="Feed of open tasks of other customers. Works without login.",
        parameters=[
            OpenApiParameter("search", OpenApiTypes.STR, description="2-100 characters, ru or tg"),
            OpenApiParameter("category", OpenApiTypes.INT, description="Includes subcategories"),
            OpenApiParameter("district", OpenApiTypes.INT),
            OpenApiParameter("type", OpenApiTypes.STR, enum=Task.Type.values),
        ],
    ),
    retrieve=extend_schema(description="Open tasks work without login."),
    create=extend_schema(responses={201: TaskSerializer}),
    partial_update=extend_schema(responses=TaskSerializer),
    my=extend_schema(description="Tasks where I am the customer."),
    assigned=extend_schema(description="Tasks where I am the selected executor."),
    delete_photo=extend_schema(responses={204: None}),
    withdraw_response=extend_schema(responses={204: None}),
    select=extend_schema(request=SelectExecutorSerializer, responses=TaskSerializer),
    start=extend_schema(request=None, responses=TaskSerializer),
    complete=extend_schema(request=None, responses=TaskSerializer),
    cancel=extend_schema(request=None, responses=TaskSerializer),
    no_show=extend_schema(request=None, responses=TaskSerializer),
)
class TaskViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    pagination_class = NewestFirstPagination
    http_method_names = ["get", "post", "patch", "delete"]

    def get_permissions(self):
        if self.action in GUEST_ACTIONS:
            return [AllowAny(), IsNotBlocked()]
        return super().get_permissions()

    def get_throttles(self):
        if self.action in GUEST_ACTIONS:
            return [GuestBrowseThrottle()]
        return super().get_throttles()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Task.objects.none()

        user = self.request.user
        queryset = tasks_with_details()

        if self.action == "list":
            queryset = queryset.filter(status=Task.Status.OPEN)
            if user.is_authenticated:
                queryset = queryset.exclude(customer=user)
            return self._apply_filters(queryset)
        if self.action == "my":
            return queryset.filter(customer=user)
        if self.action == "assigned":
            return queryset.filter(executor=user)

        # A single task: open ones are public, the rest only for participants.
        if not user.is_authenticated:
            return queryset.filter(status=Task.Status.OPEN)
        return queryset.filter(Q(status=Task.Status.OPEN) | Q(customer=user) | Q(executor=user))

    def _apply_filters(self, queryset):
        # Empty values (?category=) mean "no filter".
        raw = {}
        for key, value in self.request.query_params.items():
            if value:
                raw[key] = value
        serializer = TaskFilterSerializer(data=raw)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data

        if "category" in filters:
            category = filters["category"]
            queryset = queryset.filter(Q(category_id=category) | Q(category__parent_id=category))
        if "district" in filters:
            queryset = queryset.filter(district_id=filters["district"])
        if "type" in filters:
            queryset = queryset.filter(type=filters["type"])
        if "search" in filters:
            text = filters["search"]
            queryset = queryset.filter(
                Q(description__icontains=text)
                | Q(category__name_ru__icontains=text)
                | Q(category__name_tg__icontains=text)
            )
        return queryset

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return TaskWriteSerializer
        if self.action == "add_photo":
            return TaskPhotoSerializer
        if self.action == "responses":
            return ResponseSerializer
        if self.action == "reviews":
            return ReviewSerializer
        return TaskSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = serializer.save(customer=request.user)

        if not request.user.is_customer:
            request.user.is_customer = True
            request.user.save(update_fields=["is_customer"])

        budget_limit = PlatformSettings.load().newbie_budget_limit
        if task.budget and task.budget > budget_limit and safety.is_new_account(request.user):
            safety.add_signal(request.user, RiskSignal.Kind.NEW_ACCOUNT_VALUABLE, task=task)

        if task.type == Task.Type.URGENT:
            broadcast_urgent_task.delay(task.id)
            widen_urgent_task.apply_async(args=[task.id], countdown=WIDEN_URGENT_AFTER)

        return Response(self._read(task), status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        task = self._get_own_open_task()
        serializer = self.get_serializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(text_checked_at=None)
        return Response(self._read(task))

    @action(detail=False)
    def my(self, request):
        return self.list(request)

    @action(detail=False)
    def assigned(self, request):
        return self.list(request)

    @action(detail=True, methods=["post"], url_path="photos")
    def add_photo(self, request, pk=None):
        task = self._get_own_open_task()
        if task.photos.count() >= PlatformSettings.load().max_task_photos:
            raise ValidationError({"image": [_("Too many photos.")]})

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(task=task)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["delete"], url_path=r"photos/(?P<photo_id>\d+)")
    def delete_photo(self, request, pk=None, photo_id=None):
        task = self._get_own_open_task()
        photo = get_object_or_404(task.photos, pk=photo_id)
        photo.image.delete(save=False)
        photo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        methods=["GET"],
        responses=ResponseSerializer(many=True),
        parameters=[OpenApiParameter("verified_only", OpenApiTypes.BOOL)],
        description="Customer gets all responses (reliable and verified first), executor only their own.",
    )
    @extend_schema(methods=["POST"], responses={201: ResponseSerializer})
    @action(detail=True, methods=["get", "post"])
    def responses(self, request, pk=None):
        task = self.get_object()

        if request.method == "POST":
            if not IsExecutor().has_permission(request, self):
                raise PermissionDenied(IsExecutor.message)
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            response = services.create_response(task.pk, request.user, **serializer.validated_data)
            return Response(self.get_serializer(response).data, status=status.HTTP_201_CREATED)

        if task.customer_id == request.user.id:
            verified_only = request.query_params.get("verified_only") == "true"
            queryset = services.responses_for_customer(task, verified_only=verified_only)
        else:
            # Executors see only their own response.
            queryset = task.responses.filter(executor=request.user)

        queryset = queryset.prefetch_related("executor__executor_profile__portfolio")
        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=True, methods=["delete"], url_path=r"responses/(?P<response_id>\d+)")
    def withdraw_response(self, request, pk=None, response_id=None):
        task = self.get_object()
        response = get_object_or_404(task.responses, pk=response_id, executor=request.user)
        if response.status != TaskResponse.Status.PENDING or task.status != Task.Status.OPEN:
            raise WrongStatus
        response.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def select(self, request, pk=None):
        serializer = SelectExecutorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = services.select_executor(
            self.get_object().pk, request.user, serializer.validated_data["response"]
        )
        return Response(self._read(task))

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        task = services.start_task(self.get_object().pk, request.user)
        return Response(self._read(task))

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        task = services.complete_task(self.get_object().pk, request.user)
        return Response(self._read(task))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        task = services.cancel_task(self.get_object().pk, request.user)
        return Response(self._read(task))

    @action(detail=True, methods=["post"], url_path="no-show")
    def no_show(self, request, pk=None):
        task = services.report_no_show(self.get_object().pk, request.user)
        return Response(self._read(task))

    @action(detail=True, methods=["post"])
    def reviews(self, request, pk=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = services.leave_review(self.get_object().pk, request.user, **serializer.validated_data)
        return Response(self.get_serializer(review).data, status=status.HTTP_201_CREATED)

    def _get_own_open_task(self):
        task = self.get_object()
        if task.customer_id != self.request.user.id:
            raise PermissionDenied(_("This is not your task."))
        if task.status != Task.Status.OPEN:
            raise WrongStatus(_("The task can't be changed after an executor is selected."))
        return task

    def _read(self, task):
        task = tasks_with_details().get(pk=task.pk)
        return TaskSerializer(task, context=self.get_serializer_context()).data


class ExecutorReviewListView(generics.ListAPIView):
    """Reviews an executor got for their work."""

    serializer_class = ReviewSerializer
    pagination_class = NewestFirstPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Review.objects.none()
        executor_id = self.kwargs["user_id"]
        return Review.objects.filter(target_id=executor_id, task__executor_id=executor_id).select_related(
            "author"
        )
