from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from core.models import AuditLog

from .models import BlacklistEntry, Complaint, RiskSignal, UserDevice

RISK_WINDOW_DAYS = 30
RISK_THRESHOLD = 50
CONFIRMED_COMPLAINTS_FOR_CAUTION = 2
NEW_ACCOUNT_DAYS = 7

SIGNAL_SCORES = {
    RiskSignal.Kind.NEW_ACCOUNT_VALUABLE: 20,
    RiskSignal.Kind.CANCELLATIONS: 15,
    RiskSignal.Kind.COMPLAINT: 10,
    RiskSignal.Kind.CONFIRMED_COMPLAINT: 30,
    RiskSignal.Kind.STOP_WORDS: 20,
    RiskSignal.Kind.CARD_IN_CHAT: 25,
    RiskSignal.Kind.SHARED_DEVICE: 20,
    RiskSignal.Kind.WRONG_CODES: 30,
    RiskSignal.Kind.LATE_DELIVERY: 10,
    # AI can be wrong, so this alone must not make anyone suspicious.
    RiskSignal.Kind.PROHIBITED_TEXT: 10,
}

STOP_WORDS = [
    "переведи на карту",
    "переведите на карту",
    "скинь на карту",
    "предоплат",
    "аванс",
    "ба корт",
    "пешпардохт",
]


def add_signal(user, kind, task=None, vacancy=None, **details):
    signal = RiskSignal.objects.create(
        user=user, task=task, vacancy=vacancy, kind=kind, score=SIGNAL_SCORES[kind], details=details
    )
    if risk_score(user) >= RISK_THRESHOLD:
        mark_caution(user, reason="risk_score")
    return signal


def risk_score(user):
    since = timezone.now() - timedelta(days=RISK_WINDOW_DAYS)
    total = RiskSignal.objects.filter(user=user, created_at__gte=since).aggregate(total=Sum("score"))["total"]
    return total or 0


def mark_caution(user, reason):
    from users.models import User

    if user.trust_level == User.TrustLevel.CAUTION:
        return
    user.trust_level = User.TrustLevel.CAUTION
    user.save(update_fields=["trust_level"])
    AuditLog.record(None, "set_caution", user, reason=reason)


def has_stop_words(text):
    lowered = text.lower()
    for word in STOP_WORDS:
        if word in lowered:
            return True
    return False


def is_new_account(user):
    return user.date_joined > timezone.now() - timedelta(days=NEW_ACCOUNT_DAYS)


def is_blacklisted(phone="", device_fingerprint=""):
    if phone and BlacklistEntry.objects.filter(phone=phone).exists():
        return True
    if device_fingerprint and BlacklistEntry.objects.filter(device_fingerprint=device_fingerprint).exists():
        return True
    return False


def remember_device(user, fingerprint):
    if not fingerprint:
        return
    device, created = UserDevice.objects.get_or_create(user=user, fingerprint=fingerprint[:128])
    if not created:
        device.save(update_fields=["last_seen"])
        return

    other_users = UserDevice.objects.filter(fingerprint=device.fingerprint).exclude(user=user).count()
    if other_users > 0:
        add_signal(user, RiskSignal.Kind.SHARED_DEVICE, accounts=other_users + 1)


def resolve_complaint(complaint, moderator, confirmed, resolution=""):
    complaint.status = Complaint.Status.CONFIRMED if confirmed else Complaint.Status.REJECTED
    complaint.resolution = resolution
    complaint.resolved_by = moderator
    complaint.resolved_at = timezone.now()
    complaint.save(update_fields=["status", "resolution", "resolved_by", "resolved_at"])
    AuditLog.record(moderator, f"complaint_{complaint.status}", complaint)

    target = complaint.target_user
    if confirmed and target:
        add_signal(
            target, RiskSignal.Kind.CONFIRMED_COMPLAINT, task=complaint.task, complaint_id=complaint.id
        )

        since = timezone.now() - timedelta(days=90)
        confirmed_count = Complaint.objects.filter(
            target_user=target, status=Complaint.Status.CONFIRMED, resolved_at__gte=since
        ).count()
        if confirmed_count >= CONFIRMED_COMPLAINTS_FOR_CAUTION:
            mark_caution(target, reason="complaints")
    return complaint
