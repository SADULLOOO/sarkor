from django.contrib.auth.models import update_last_login
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied, Throttled, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from safety import services as safety

from . import phone_change, services
from .models import ExecutorProfile, PortfolioPhoto
from .permissions import IsExecutor
from .profile import refresh_trust_level
from .serializers import (
    AuthTokensSerializer,
    AuthUserSerializer,
    ExecutorProfileSerializer,
    LogoutSerializer,
    MeSerializer,
    OtpRequestResponseSerializer,
    OtpRequestSerializer,
    OtpVerifySerializer,
    PhoneChangeConfirmSerializer,
    PhoneChangeRequestSerializer,
    PhoneChangeResponseSerializer,
    PortfolioPhotoSerializer,
    PublicExecutorSerializer,
    VerificationSerializer,
)

DEVICE_HEADER = "HTTP_X_DEVICE_FINGERPRINT"


def _check_blacklist(request, phone):
    device = request.META.get(DEVICE_HEADER, "")
    if safety.is_blacklisted(phone=phone, device_fingerprint=device):
        raise PermissionDenied(_("Access is denied. Please contact support."))


class OtpRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=OtpRequestSerializer, responses={200: OtpRequestResponseSerializer})
    def post(self, request):
        serializer = OtpRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _check_blacklist(request, serializer.validated_data["phone"])

        try:
            debug_code = services.request_otp(
                serializer.validated_data["phone"], language=request.LANGUAGE_CODE
            )
        except services.OtpRateLimitError as exc:
            raise Throttled(wait=exc.retry_after) from exc

        response_data = {"detail": _("The code has been sent.")}
        if debug_code is not None:
            response_data["debug_code"] = debug_code
        return Response(response_data)


class OtpVerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        request=OtpVerifySerializer,
        responses={200: AuthTokensSerializer, 201: AuthTokensSerializer},
        description="201 on the first login (user created), 200 for existing users.",
    )
    def post(self, request):
        serializer = OtpVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _check_blacklist(request, serializer.validated_data["phone"])

        try:
            user, created = services.verify_otp(**serializer.validated_data)
        except services.OtpRateLimitError as exc:
            raise Throttled(wait=exc.retry_after) from exc
        except services.OtpInvalidError as exc:
            raise ValidationError({"code": [_("Wrong or expired code.")]}) from exc

        if user.is_blocked or not user.is_active:
            raise PermissionDenied(_("Your account is blocked."))

        safety.remember_device(user, request.META.get(DEVICE_HEADER, ""))
        refresh = RefreshToken.for_user(user)
        update_last_login(None, user)

        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "is_new": created,
                "user": AuthUserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=LogoutSerializer, responses={204: None})
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            RefreshToken(serializer.validated_data["refresh"]).blacklist()
        except TokenError as exc:
            raise ValidationError({"refresh": [_("Invalid or expired token.")]}) from exc

        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = MeSerializer
    http_method_names = ["get", "patch"]

    def get_object(self):
        return self.request.user

    def perform_update(self, serializer):
        user = serializer.save()
        refresh_trust_level(user)


class PhoneChangeRequestView(APIView):
    @extend_schema(
        request=PhoneChangeRequestSerializer,
        responses=PhoneChangeResponseSerializer,
        description="Sends one code to the current number and another one to the new number.",
    )
    def post(self, request):
        serializer = PhoneChangeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_phone = serializer.validated_data["new_phone"]
        _check_blacklist(request, new_phone)

        try:
            debug_codes = phone_change.request_phone_change(request.user, new_phone)
        except services.OtpRateLimitError as exc:
            raise Throttled(wait=exc.retry_after) from exc

        response_data = {"detail": _("The codes have been sent to both numbers.")}
        if debug_codes is not None:
            response_data.update(debug_codes)
        return Response(response_data)


class PhoneChangeConfirmView(APIView):
    @extend_schema(request=PhoneChangeConfirmSerializer, responses=MeSerializer)
    def post(self, request):
        serializer = PhoneChangeConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            user = phone_change.confirm_phone_change(request.user, **serializer.validated_data)
        except services.OtpRateLimitError as exc:
            raise Throttled(wait=exc.retry_after) from exc
        return Response(MeSerializer(user, context={"request": request}).data)


class MyExecutorProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ExecutorProfileSerializer
    permission_classes = [IsExecutor]
    http_method_names = ["get", "patch"]

    def get_object(self):
        profile, _created = ExecutorProfile.objects.get_or_create(user=self.request.user)
        return profile

    def perform_update(self, serializer):
        serializer.save()
        refresh_trust_level(self.request.user)


class PortfolioPhotoListView(generics.CreateAPIView):
    serializer_class = PortfolioPhotoSerializer
    permission_classes = [IsExecutor]

    def perform_create(self, serializer):
        profile, _created = ExecutorProfile.objects.get_or_create(user=self.request.user)
        if profile.portfolio.count() >= ExecutorProfile.MAX_PORTFOLIO_PHOTOS:
            raise ValidationError(
                {"image": [_("Max %(max)s photos.") % {"max": ExecutorProfile.MAX_PORTFOLIO_PHOTOS}]}
            )
        serializer.save(profile=profile)
        refresh_trust_level(self.request.user)


class PortfolioPhotoDetailView(generics.DestroyAPIView):
    serializer_class = PortfolioPhotoSerializer
    permission_classes = [IsExecutor]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PortfolioPhoto.objects.none()
        return PortfolioPhoto.objects.filter(profile__user=self.request.user)

    def perform_destroy(self, instance):
        instance.image.delete(save=False)
        instance.delete()
        refresh_trust_level(self.request.user)


class ExecutorDetailView(generics.RetrieveAPIView):
    serializer_class = PublicExecutorSerializer
    lookup_field = "user_id"
    queryset = (
        ExecutorProfile.objects.filter(user__is_executor=True, user__is_blocked=False, user__is_active=True)
        .select_related("user")
        .prefetch_related("categories", "districts", "portfolio")
    )


class MyVerificationView(generics.GenericAPIView):
    serializer_class = VerificationSerializer

    @extend_schema(description="Status of the latest passport check. 404 if the user never sent documents.")
    def get(self, request):
        verification = request.user.verifications.order_by("-created_at").first()
        if verification is None:
            raise NotFound(_("You haven't sent documents yet."))
        return Response(self.get_serializer(verification).data)

    @extend_schema(request={"multipart/form-data": VerificationSerializer})
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        verification = services.submit_verification(request.user, **serializer.validated_data)
        return Response(self.get_serializer(verification).data, status=status.HTTP_201_CREATED)
