import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from catalog.models import Category
from core.exceptions import WrongStatus
from core.models import AuditLog, PlatformSettings
from core.sms import get_sms_provider
from notifications import events
from safety import services as safety
from safety.models import RiskSignal
from tasks.models import Task
from tasks.services import mark_completed

from .models import Delivery

MAX_WRONG_CODES = 5


@transaction.atomic
def create_delivery(customer, data) -> Delivery:
    task = Task.objects.create(
        customer=customer,
        type=Task.Type.DELIVERY,
        category=Category.objects.get(slug="delivery"),
        description=data["description"],
        district=data["from_district"],
        address=data["from_address"],
        latitude=data.get("from_latitude"),
        longitude=data.get("from_longitude"),
        timing=Task.Timing.URGENT,
        budget=data.get("budget"),
    )

    delivery = Delivery(
        task=task,
        from_address=data["from_address"],
        from_latitude=data.get("from_latitude"),
        from_longitude=data.get("from_longitude"),
        to_address=data["to_address"],
        to_latitude=data.get("to_latitude"),
        to_longitude=data.get("to_longitude"),
        cargo_photo=data["cargo_photo"],
        declared_value=data["declared_value"],
        recipient_name=data["recipient_name"],
        recipient_phone=data["recipient_phone"],
    )
    if data.get("deadline"):
        delivery.deadline = data["deadline"]
    delivery.save()

    if not customer.is_customer:
        customer.is_customer = True
        customer.save(update_fields=["is_customer"])

    is_valuable = delivery.declared_value > PlatformSettings.load().valuable_cargo_limit
    if is_valuable and safety.is_new_account(customer):
        safety.add_signal(customer, RiskSignal.Kind.NEW_ACCOUNT_VALUABLE, task=task)
    return delivery


def tracking_url(delivery: Delivery) -> str:
    return f"{settings.FRONTEND_URL}/track/{delivery.tracking_token}"


def notify_recipient(delivery: Delivery) -> None:
    # The recipient has no account, so we don't know their language. Russian is the default.
    with translation.override("ru"):
        message = _("Sarkor: a courier is on the way. Code for the courier: %(code)s. Status: %(url)s") % {
            "code": delivery.delivery_code,
            "url": tracking_url(delivery),
        }
    get_sms_provider().send(delivery.recipient_phone, message)


def _lock_delivery_for_courier(delivery_id: int, courier) -> Delivery:
    delivery = Delivery.objects.select_for_update().select_related("task").get(pk=delivery_id)
    if delivery.task.executor_id != courier.id:
        raise PermissionDenied(_("You are not the courier of this delivery."))
    if delivery.wrong_code_attempts >= MAX_WRONG_CODES:
        raise WrongStatus(_("Too many wrong codes. Please contact support."))
    return delivery


def _register_wrong_code(delivery: Delivery, courier) -> None:
    delivery.wrong_code_attempts += 1
    fields = ["wrong_code_attempts"]
    if delivery.wrong_code_attempts >= MAX_WRONG_CODES:
        delivery.flagged_at = timezone.now()
        fields.append("flagged_at")
        AuditLog.record(courier, "delivery_wrong_codes", delivery, attempts=delivery.wrong_code_attempts)
        safety.add_signal(courier, RiskSignal.Kind.WRONG_CODES, task=delivery.task)
    delivery.save(update_fields=fields)


def confirm_pickup(delivery_id: int, courier, code: str, photo) -> Delivery:
    # Not a decorator: a wrong code must still be counted, so the transaction
    # is committed first and the error is raised after it.
    with transaction.atomic():
        delivery = _lock_delivery_for_courier(delivery_id, courier)
        if delivery.task.status != Task.Status.ASSIGNED:
            raise WrongStatus

        code_is_correct = secrets.compare_digest(delivery.pickup_code, code)
        if code_is_correct:
            delivery.pickup_photo = photo
            delivery.picked_up_at = timezone.now()
            delivery.wrong_code_attempts = 0
            delivery.save(update_fields=["pickup_photo", "picked_up_at", "wrong_code_attempts"])

            task = delivery.task
            task.status = Task.Status.IN_PROGRESS
            task.started_at = delivery.picked_up_at
            task.save(update_fields=["status", "started_at", "updated_at"])
            events.delivery_status(delivery)
        else:
            _register_wrong_code(delivery, courier)

    if not code_is_correct:
        raise ValidationError({"code": [_("Wrong pickup code.")]})
    return delivery


def confirm_handover(delivery_id: int, courier, code: str, photo) -> Delivery:
    with transaction.atomic():
        delivery = _lock_delivery_for_courier(delivery_id, courier)
        if delivery.task.status != Task.Status.IN_PROGRESS:
            raise WrongStatus

        code_is_correct = secrets.compare_digest(delivery.delivery_code, code)
        if code_is_correct:
            delivery.handover_photo = photo
            delivery.delivered_at = timezone.now()
            delivery.save(update_fields=["handover_photo", "delivered_at"])
            mark_completed(delivery.task)
            events.delivery_status(delivery)
        else:
            _register_wrong_code(delivery, courier)

    if not code_is_correct:
        raise ValidationError({"code": [_("Wrong delivery code.")]})
    return delivery


def check_deadlines() -> int:
    """Warn the customer and flag the delivery for moderators when the deadline is missed."""
    late_deliveries = Delivery.objects.select_related("task__customer", "task__executor").filter(
        delivered_at__isnull=True,
        deadline_alert_sent_at__isnull=True,
        deadline__lt=timezone.now(),
        task__status__in=[Task.Status.ASSIGNED, Task.Status.IN_PROGRESS],
    )

    count = 0
    for delivery in late_deliveries:
        customer = delivery.task.customer
        with translation.override(customer.language):
            message = _("Sarkor: delivery #%(id)s is late. We are checking it.") % {"id": delivery.task_id}
        get_sms_provider().send(customer.phone, message)

        delivery.deadline_alert_sent_at = timezone.now()
        if not delivery.flagged_at:
            delivery.flagged_at = delivery.deadline_alert_sent_at
        delivery.save(update_fields=["deadline_alert_sent_at", "flagged_at"])
        AuditLog.record(None, "delivery_deadline_missed", delivery)
        if delivery.task.executor:
            safety.add_signal(delivery.task.executor, RiskSignal.Kind.LATE_DELIVERY, task=delivery.task)
        count += 1
    return count
