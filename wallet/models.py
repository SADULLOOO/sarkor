from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Transaction(models.Model):
    """One money movement. The database refuses to change or delete these rows.

    There is no balance field: the balance is the sum of the user's transactions.
    """

    class Kind(models.TextChoices):
        TOPUP = "topup", _("Top-up")
        RESPONSE_FEE = "response_fee", _("Response fee")
        REFUND = "refund", _("Refund")
        ADJUSTMENT = "adjustment", _("Correction by staff")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="transactions")
    # Positive: money in, negative: money out.
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # What the money is for, for example a payment id. The same operation can't be written twice.
    reference = models.CharField(max_length=100)
    comment = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("transaction")
        verbose_name_plural = _("transactions")
        constraints = [
            models.UniqueConstraint(fields=["kind", "reference"], name="unique_operation"),
            models.CheckConstraint(condition=~models.Q(amount=0), name="amount_is_not_zero"),
        ]

    def __str__(self):
        return f"{self.user}: {self.amount} ({self.get_kind_display()})"
