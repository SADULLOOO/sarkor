from django.contrib import admin

from .models import Conversation, Message


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ("author", "text", "photo", "is_masked", "read_at", "created_at")


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "executor", "task_response", "updated_at")
    search_fields = ("customer__phone", "executor__phone")
    raw_id_fields = ("task_response", "customer", "executor")
    inlines = [MessageInline]
