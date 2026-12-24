import secrets

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import translation
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from core.models import AuditLog
from core.sms import ConsoleSmsProvider, get_sms_provider

from .models import User
from .services import (
    OTP_LOCK_TIME,
    OTP_MAX_ATTEMPTS,
    OTP_TTL,
    OtpRateLimitError,
    check_request_limit,
    generate_otp,
)


def _pending_key(user):
    return f"phone-change:pending:{user.id}"


def _attempts_key(user):
    return f"phone-change:attempts:{user.id}"


def _lock_key(user):
    return f"phone-change:lock:{user.id}"


def request_phone_change(user, new_phone):
    """Send different codes to the old and the new number.

    Returns both codes with the console SMS provider, otherwise None.
    """
    check_request_limit(user.phone)
    if new_phone == user.phone:
        raise ValidationError({"new_phone": [_("This is already your phone number.")]})
    if User.objects.filter(phone=new_phone).exists():
        raise ValidationError({"new_phone": [_("This phone number is already used.")]})
    check_request_limit(new_phone)

    old_code = generate_otp()
    new_code = generate_otp()
    pending = {"new_phone": new_phone, "old_code": old_code, "new_code": new_code}
    cache.set(_pending_key(user), pending, OTP_TTL)

    provider = get_sms_provider()
    with translation.override(user.language):
        text = _("Sarkor: code to change your phone number: %(code)s. Don't share it with anyone.")
    provider.send(user.phone, text % {"code": old_code})
    provider.send(new_phone, text % {"code": new_code})

    if isinstance(provider, ConsoleSmsProvider):
        return {"debug_old_code": old_code, "debug_new_code": new_code}
    return None


def confirm_phone_change(user, old_code, new_code):
    if cache.get(_lock_key(user)):
        raise OtpRateLimitError(retry_after=cache.ttl(_lock_key(user)) or OTP_LOCK_TIME)

    pending = cache.get(_pending_key(user))
    errors = {}
    if pending is None or not secrets.compare_digest(pending["old_code"], old_code):
        errors["old_code"] = [_("Wrong or expired code.")]
    if pending is None or not secrets.compare_digest(pending["new_code"], new_code):
        errors["new_code"] = [_("Wrong or expired code.")]
    if errors:
        _register_failed_attempt(user)
        raise ValidationError(errors)

    cache.delete_many([_pending_key(user), _attempts_key(user)])

    old_phone = user.phone
    user.phone = pending["new_phone"]
    try:
        with transaction.atomic():
            user.save(update_fields=["phone"])
            AuditLog.record(user, "change_phone", user, old_phone=old_phone, new_phone=user.phone)
    except IntegrityError as exc:
        # Someone signed up with this number while the codes were on their way.
        user.phone = old_phone
        raise ValidationError({"new_phone": [_("This phone number is already used.")]}) from exc
    return user


def _register_failed_attempt(user):
    cache.add(_attempts_key(user), 0, OTP_LOCK_TIME)
    if cache.incr(_attempts_key(user)) >= OTP_MAX_ATTEMPTS:
        cache.set(_lock_key(user), True, OTP_LOCK_TIME)
        cache.delete_many([_pending_key(user), _attempts_key(user)])
