import uuid

from django import forms
from django.contrib import admin
from django.db import transaction

from core.models import AuditLog

from . import services
from .models import Transaction


class AdjustmentForm(forms.ModelForm):
    comment = forms.CharField(max_length=255, help_text="Why the balance is corrected")

    class Meta:
        model = Transaction
        fields = ("user", "amount", "comment")

    def clean(self):
        data = super().clean()
        user = data.get("user")
        amount = data.get("amount")
        if amount == 0:
            self.add_error("amount", "The amount can't be zero.")
        if user and amount and services.get_balance(user) + amount < 0:
            self.add_error("amount", services.NotEnoughMoney.default_detail)
        return data


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    form = AdjustmentForm
    list_display = ("created_at", "user", "amount", "kind", "reference", "created_by")
    list_filter = ("kind",)
    search_fields = ("user__phone", "reference")
    date_hierarchy = "created_at"
    raw_id_fields = ("user",)

    def get_fields(self, request, obj=None):
        if obj:
            return ("user", "amount", "kind", "reference", "comment", "created_by", "created_at")
        return ("user", "amount", "comment")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        saved = services.add_transaction(
            obj.user,
            obj.amount,
            Transaction.Kind.ADJUSTMENT,
            reference=uuid.uuid4().hex,
            comment=obj.comment,
            created_by=request.user,
        )
        obj.pk = saved.pk
        AuditLog.record(request.user, "adjust_balance", saved, amount=str(saved.amount))
