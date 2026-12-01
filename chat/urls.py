from django.urls import path

from . import views

urlpatterns = [
    path("conversations", views.ConversationListView.as_view(), name="conversation-list"),
    path("conversations/<int:pk>/messages", views.MessageListView.as_view(), name="message-list"),
    path("conversations/<int:pk>/read", views.MarkReadView.as_view(), name="conversation-read"),
]
