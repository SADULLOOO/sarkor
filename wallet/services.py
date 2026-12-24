from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException

from users.models import User

from .models import Transaction


class NotEnoughMoney(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = _("Not enough money on the balance.")
    default_code = "not_enough_money"


def get_balance(user):
    total = Transaction.objects.filter(user=user).aggregate(total=Sum("amount"))["total"]
    return total or Decimal("0.00")


@transaction.atomic
def add_transaction(user, amount, kind, reference, comment="", created_by=None):
    """The only way to move money.

    Safe to repeat: a second call with the same kind and reference changes nothing.
    """
    # One operation per user at a time, otherwise two payments could spend the same money.
    User.objects.select_for_update(no_key=True).get(pk=user.pk)

    existing = Transaction.objects.filter(kind=kind, reference=reference).first()
    if existing:
        if existing.user_id != user.pk or existing.amount != amount:
            raise ValueError(f"Operation {kind} {reference} already exists with other data")
        return existing

    if amount < 0 and get_balance(user) + amount < 0:
        raise NotEnoughMoney

    return Transaction.objects.create(
        user=user,
        amount=amount,
        kind=kind,
        reference=reference,
        comment=comment,
        created_by=created_by,
    )
