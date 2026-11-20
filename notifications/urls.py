from django.urls import path

from . import views

urlpatterns = [
    path("notifications", views.NotificationListView.as_view(), name="notification-list"),
    path("notifications/read", views.MarkReadView.as_view(), name="notification-read"),
    path("notifications/settings", views.NotificationSettingsView.as_view(), name="notification-settings"),
    path("push/public-key", views.PushPublicKeyView.as_view(), name="push-public-key"),
    path("push/subscribe", views.PushSubscribeView.as_view(), name="push-subscribe"),
    path("push/unsubscribe", views.PushUnsubscribeView.as_view(), name="push-unsubscribe"),
]
