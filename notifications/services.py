import json
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Notification, NotificationSettings, PushSubscription

logger = logging.getLogger(__name__)

SMS_FALLBACK_DELAY = 2 * 60


def notify(user, kind, title, body="", data=None, sms_fallback=False):
    """Save the notification and send a Web Push after the current transaction is committed.

    sms_fallback: send the text by SMS if the user doesn't open the notification in 2 minutes.
    """
    from . import tasks

    notification = Notification.objects.create(user=user, kind=kind, title=title, body=body, data=data or {})

    transaction.on_commit(lambda: tasks.send_push.delay(notification.id))
    if sms_fallback:
        transaction.on_commit(
            lambda: tasks.send_sms_if_unread.apply_async(args=[notification.id], countdown=SMS_FALLBACK_DELAY)
        )
    return notification


def get_settings(user):
    user_settings, _created = NotificationSettings.objects.get_or_create(user=user)
    return user_settings


def send_push(notification):
    user_settings = get_settings(notification.user)
    now_time = timezone.localtime().time()
    if not user_settings.allows(notification.kind, now_time):
        return 0

    if not settings.VAPID_PRIVATE_KEY:
        logger.info("Push to %s (VAPID keys not set): %s", notification.user, notification.title)
        return 0

    from pywebpush import WebPushException, webpush

    payload = json.dumps(
        {
            "id": notification.id,
            "kind": notification.kind,
            "title": notification.title,
            "body": notification.body,
            "data": notification.data,
        }
    )

    sent = 0
    for subscription in notification.user.push_subscriptions.all():
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                },
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": f"mailto:{settings.VAPID_ADMIN_EMAIL}"},
            )
            sent += 1
        except WebPushException as exc:
            status_code = getattr(exc.response, "status_code", None)
            if status_code in (404, 410):
                # The browser unsubscribed, the endpoint will never work again.
                subscription.delete()
            else:
                logger.warning("Push failed for %s: %s", notification.user, exc)
    return sent


def subscribe(user, endpoint, p256dh, auth):
    subscription, _created = PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={"user": user, "p256dh": p256dh, "auth": auth},
    )
    return subscription


def mark_read(user, ids=None):
    unread = Notification.objects.filter(user=user, read_at__isnull=True)
    if ids:
        unread = unread.filter(id__in=ids)
    return unread.update(read_at=timezone.now())
