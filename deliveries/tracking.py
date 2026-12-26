import math
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied

from core.exceptions import WrongStatus
from core.models import AuditLog
from notifications import events
from tasks.models import Task

from .models import Delivery, LocationPoint

SIGNAL_LOST_AFTER = timedelta(minutes=2)
STOPPED_AFTER = timedelta(minutes=15)
STOP_RADIUS = 100
DESTINATION_RADIUS = 200
# Phones often stop sending when the screen is off, don't write about it every minute.
REPEAT_ALERT_AFTER = timedelta(minutes=30)
KEEP_POINTS = timedelta(days=30)

# Roads are longer than a straight line, city traffic is slow.
ROAD_FACTOR = 1.4
SPEED_KM_H = 20


def save_location(delivery_id, courier, latitude, longitude, accuracy=None):
    delivery = Delivery.objects.select_related("task").filter(pk=delivery_id).first()
    if delivery is None or delivery.task.executor_id != courier.id:
        raise PermissionDenied(_("You are not the courier of this delivery."))
    # The courier is visible only between the pickup and the handover.
    if delivery.task.status != Task.Status.IN_PROGRESS:
        raise WrongStatus
    return LocationPoint.objects.create(
        delivery=delivery, latitude=latitude, longitude=longitude, accuracy=accuracy
    )


def last_location(delivery):
    if delivery.task.status != Task.Status.IN_PROGRESS:
        return None
    return delivery.locations.first()


def distance_in_meters(latitude1, longitude1, latitude2, longitude2):
    latitude1, longitude1 = math.radians(latitude1), math.radians(longitude1)
    latitude2, longitude2 = math.radians(latitude2), math.radians(longitude2)
    a = (
        math.sin((latitude2 - latitude1) / 2) ** 2
        + math.cos(latitude1) * math.cos(latitude2) * math.sin((longitude2 - longitude1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


def meters_to_destination(delivery, point):
    if delivery.to_latitude is None or delivery.to_longitude is None:
        return None
    return distance_in_meters(
        point.latitude, point.longitude, float(delivery.to_latitude), float(delivery.to_longitude)
    )


def minutes_to_arrival(delivery, point):
    """A rough estimate, we don't know the real route."""
    meters = meters_to_destination(delivery, point)
    if meters is None:
        return None
    hours = meters * ROAD_FACTOR / 1000 / SPEED_KM_H
    return max(1, math.ceil(hours * 60))


def check_couriers():
    """Warn about couriers who disappeared from the map or stand still for too long."""
    now = timezone.now()
    count = 0
    deliveries = Delivery.objects.filter(task__status=Task.Status.IN_PROGRESS)
    for delivery in deliveries.select_related("task__customer"):
        point = delivery.locations.first()
        # No points at all: the courier's app doesn't share the location.
        if point is None:
            continue

        if now - point.created_at > SIGNAL_LOST_AFTER:
            if _can_alert(delivery.signal_alert_at, now):
                _alert(delivery, "signal_alert_at", "courier_signal_lost", now)
                events.courier_signal_lost(delivery)
                count += 1
        elif _is_stopped(delivery, point, now) and _can_alert(delivery.stop_alert_at, now):
            _alert(delivery, "stop_alert_at", "courier_stopped", now)
            events.courier_stopped(delivery)
            count += 1
    return count


def _can_alert(last_alert, now):
    return last_alert is None or now - last_alert > REPEAT_ALERT_AFTER


@transaction.atomic
def _alert(delivery, field, action, now):
    setattr(delivery, field, now)
    if not delivery.flagged_at:
        delivery.flagged_at = now
    delivery.save(update_fields=[field, "flagged_at"])
    AuditLog.record(None, action, delivery)


def _is_stopped(delivery, point, now):
    meters = meters_to_destination(delivery, point)
    if meters is None or meters <= DESTINATION_RADIUS:
        return False

    started = now - STOPPED_AFTER
    before = delivery.locations.filter(created_at__lte=started).first()
    if before is None:
        return False
    recent = list(delivery.locations.filter(created_at__gt=started))
    for other in [before, *recent]:
        moved = distance_in_meters(point.latitude, point.longitude, other.latitude, other.longitude)
        if moved > STOP_RADIUS:
            return False
    return True


def delete_old_locations():
    deleted, _details = LocationPoint.objects.filter(created_at__lt=timezone.now() - KEEP_POINTS).delete()
    return deleted
