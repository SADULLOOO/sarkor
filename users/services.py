import secrets

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.exceptions import WrongStatus
from core.models import AuditLog
from core.sms import ConsoleSmsProvider, get_sms_provider
from notifications import events

from .models import User, Verification
from .profile import refresh_trust_level

OTP_LENGTH = 6
OTP_TTL = 5 * 60
OTP_REQUEST_LIMIT = 3
OTP_REQUEST_WINDOW = 10 * 60
OTP_MAX_ATTEMPTS = 5
OTP_LOCK_TIME = 15 * 60


class OtpRateLimitError(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(f"Too many OTP requests, retry after {retry_after}s")


class OtpInvalidError(Exception):
    pass


def _code_key(phone: str) -> str:
    return f"otp:code:{phone}"


def _requests_key(phone: str) -> str:
    return f"otp:requests:{phone}"


def _attempts_key(phone: str) -> str:
    return f"otp:attempts:{phone}"


def _lock_key(phone: str) -> str:
    return f"otp:lock:{phone}"


def generate_otp() -> str:
    return f"{secrets.randbelow(10**OTP_LENGTH):0{OTP_LENGTH}d}"


def check_request_limit(phone: str) -> None:
    requests_key = _requests_key(phone)
    cache.add(requests_key, 0, OTP_REQUEST_WINDOW)
    if cache.incr(requests_key) > OTP_REQUEST_LIMIT:
        raise OtpRateLimitError(retry_after=cache.ttl(requests_key) or OTP_REQUEST_WINDOW)


def request_otp(phone: str, language: str = "ru") -> str | None:
    check_request_limit(phone)

    code = generate_otp()
    cache.set(_code_key(phone), code, OTP_TTL)

    with translation.override(language):
        message = _("Your Sarkor code: %(code)s") % {"code": code}
    provider = get_sms_provider()
    provider.send(phone, message)
    if isinstance(provider, ConsoleSmsProvider):
        return provider.get_debug_code(code)
    return None


def verify_otp(phone: str, code: str) -> tuple[User, bool]:
    """Check the code and return (user, created). The user is created on first login."""
    lock_key = _lock_key(phone)
    if cache.get(lock_key):
        raise OtpRateLimitError(retry_after=cache.ttl(lock_key) or OTP_LOCK_TIME)

    expected = cache.get(_code_key(phone))
    if expected is None or not secrets.compare_digest(expected, code):
        _register_failed_attempt(phone)
        raise OtpInvalidError

    cache.delete_many([_code_key(phone), _attempts_key(phone), _requests_key(phone)])

    user = User.objects.filter(phone=phone).first()
    if user:
        return user, False
    return User.objects.create_user(phone), True


def _register_failed_attempt(phone: str) -> None:
    attempts_key = _attempts_key(phone)
    cache.add(attempts_key, 0, OTP_LOCK_TIME)
    if cache.incr(attempts_key) >= OTP_MAX_ATTEMPTS:
        cache.set(_lock_key(phone), True, OTP_LOCK_TIME)
        cache.delete_many([_code_key(phone), attempts_key])


VERIFIED_LEVELS = {User.TrustLevel.VERIFIED, User.TrustLevel.RELIABLE}


def submit_verification(user, passport_front, passport_back, selfie_with_passport) -> Verification:
    if user.trust_level in VERIFIED_LEVELS:
        raise WrongStatus(_("Your identity is already verified."))
    if user.verifications.filter(status=Verification.Status.PENDING).exists():
        raise WrongStatus(_("Your documents are already being checked."))

    return Verification.objects.create(
        user=user,
        passport_front=passport_front,
        passport_back=passport_back,
        selfie_with_passport=selfie_with_passport,
    )


def _lock_pending_verification(verification_id: int, moderator: User) -> Verification:
    if not moderator.has_perm("users.change_verification"):
        raise PermissionDenied
    verification = Verification.objects.select_for_update().select_related("user").get(pk=verification_id)
    if verification.status != Verification.Status.PENDING:
        raise WrongStatus(_("This request is already decided."))
    return verification


@transaction.atomic
def approve_verification(verification_id: int, moderator: User) -> Verification:
    verification = _lock_pending_verification(verification_id, moderator)

    verification.status = Verification.Status.APPROVED
    verification.moderator = moderator
    verification.decided_at = timezone.now()
    verification.save(update_fields=["status", "moderator", "decided_at"])

    user = verification.user
    # "Caution" comes from complaints, a passport doesn't cancel it.
    if user.trust_level != User.TrustLevel.CAUTION:
        user.trust_level = User.TrustLevel.VERIFIED
        user.save(update_fields=["trust_level"])
        refresh_trust_level(user)

    AuditLog.record(moderator, "approve_verification", verification)
    events.verification_decided(verification)
    return verification


@transaction.atomic
def reject_verification(verification_id: int, moderator: User, reason: str) -> Verification:
    if not reason.strip():
        raise ValidationError({"reject_reason": [_("Tell the user why the documents were rejected.")]})
    verification = _lock_pending_verification(verification_id, moderator)

    verification.status = Verification.Status.REJECTED
    verification.reject_reason = reason.strip()
    verification.moderator = moderator
    verification.decided_at = timezone.now()
    verification.save(update_fields=["status", "reject_reason", "moderator", "decided_at"])

    AuditLog.record(moderator, "reject_verification", verification, reason=verification.reject_reason)
    events.verification_decided(verification)
    return verification
