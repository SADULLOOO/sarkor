from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from django.db import DatabaseError, connection
from django.db.models import ProtectedError

from conftest import client_for
from core.models import AuditLog
from tasks.tests.factories import make_user
from wallet.models import Transaction
from wallet.services import NotEnoughMoney, add_transaction, get_balance

pytestmark = pytest.mark.django_db

Kind = Transaction.Kind
ADD_URL = "/admin/wallet/transaction/add/"


def topup(user, amount, reference="pay-1"):
    return add_transaction(user, Decimal(amount), Kind.TOPUP, reference)


def test_balance_is_the_sum_of_transactions(user):
    assert get_balance(user) == 0

    topup(user, "100.50")
    add_transaction(user, Decimal("-30.25"), Kind.RESPONSE_FEE, "response-1")

    assert get_balance(user) == Decimal("70.25")
    assert get_balance(make_user()) == 0


def test_cannot_spend_more_than_there_is(user):
    topup(user, "10")

    with pytest.raises(NotEnoughMoney):
        add_transaction(user, Decimal("-10.01"), Kind.RESPONSE_FEE, "response-1")
    assert get_balance(user) == 10

    add_transaction(user, Decimal("-10"), Kind.RESPONSE_FEE, "response-1")
    assert get_balance(user) == 0


def test_same_payment_is_counted_once(user):
    first = topup(user, "100")
    second = topup(user, "100")

    assert first == second
    assert get_balance(user) == 100


def test_same_reference_with_other_data_is_an_error(user):
    topup(user, "100")

    with pytest.raises(ValueError):
        topup(user, "200")
    with pytest.raises(ValueError):
        topup(make_user(), "100")


def test_transaction_cannot_be_changed(user):
    item = topup(user, "100")

    with pytest.raises(DatabaseError, match="can not be changed"):
        Transaction.objects.filter(pk=item.pk).update(amount=1000)


def test_transaction_cannot_be_deleted(user):
    item = topup(user, "100")

    with pytest.raises(DatabaseError, match="can not be changed"):
        item.delete()


def test_user_with_transactions_cannot_be_deleted(user):
    topup(user, "100")

    with pytest.raises(ProtectedError):
        user.delete()


@pytest.mark.django_db(transaction=True)
def test_parallel_payments_do_not_overspend():
    user = make_user()
    topup(user, "100")

    def pay(number):
        try:
            add_transaction(user, Decimal("-60"), Kind.RESPONSE_FEE, f"response-{number}")
            return True
        except NotEnoughMoney:
            return False
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(pay, range(5)))

    assert results.count(True) == 1
    assert get_balance(user) == 40


def test_api_shows_only_my_money(user, auth_client):
    topup(user, "100")
    topup(make_user(), "999", reference="pay-2")

    assert auth_client.get("/api/v1/wallet").data == {"balance": "100.00"}
    items = auth_client.get("/api/v1/wallet/transactions").data["results"]
    assert len(items) == 1
    assert items[0]["amount"] == "100.00"
    assert items[0]["kind"] == "topup"


def test_api_needs_login_and_is_read_only(api_client, user):
    assert api_client.get("/api/v1/wallet").status_code == 401
    assert api_client.get("/api/v1/wallet/transactions").status_code == 401
    client = client_for(user)
    assert client.post("/api/v1/wallet", {"balance": 1000}).status_code == 405
    assert client.post("/api/v1/wallet/transactions", {"amount": 1000}).status_code == 405


def test_staff_correction_is_written_to_audit_log(admin_client, admin_user, user):
    data = {"user": user.pk, "amount": "50", "comment": "Bank transfer by hand"}

    response = admin_client.post(ADD_URL, data)

    assert response.status_code == 302
    item = Transaction.objects.get()
    assert (item.amount, item.kind, item.created_by) == (50, Kind.ADJUSTMENT, admin_user)
    assert AuditLog.objects.filter(action="adjust_balance", actor=admin_user).exists()


@pytest.mark.parametrize(
    "data", [{"amount": "50"}, {"amount": "-1", "comment": "x"}, {"amount": "0", "comment": "x"}]
)
def test_bad_staff_correction(admin_client, user, data):
    response = admin_client.post(ADD_URL, {"user": user.pk, **data})

    assert response.status_code == 200
    assert not Transaction.objects.exists()


def test_transaction_is_read_only_in_admin(admin_client, user):
    item = topup(user, "100")

    assert admin_client.get(f"/admin/wallet/transaction/{item.pk}/change/").status_code == 200
    assert admin_client.post(f"/admin/wallet/transaction/{item.pk}/change/", {}).status_code == 403
    assert admin_client.post(f"/admin/wallet/transaction/{item.pk}/delete/", {}).status_code == 403
