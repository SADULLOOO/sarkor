import logging
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.utils import timezone

from catalog.models import District
from conftest import client_for, make_image
from deliveries.models import Delivery
from tasks.models import Response, Task
from tasks.tests.factories import make_user
from users.models import ExecutorProfile, User

pytestmark = pytest.mark.django_db


def delivery_payload(**overrides):
    payload = {
        "description": "Documents in an envelope",
        "from_district": District.objects.get(slug="sino").id,
        "from_address": "Rudaki 10",
        "to_address": "Somoni 25",
        "cargo_photo": make_image(),
        "declared_value": "100",
        "recipient_name": "Firuz",
        "recipient_phone": "+992905555555",
    }
    payload.update(overrides)
    return payload


def make_courier(trust_level=User.TrustLevel.NEWBIE):
    courier = make_user(is_executor=True, trust_level=trust_level)
    ExecutorProfile.objects.create(user=courier)
    return courier


@pytest.fixture
def customer():
    return make_user()


@pytest.fixture
def delivery(customer):
    response = client_for(customer).post("/api/v1/deliveries", delivery_payload(), format="multipart")
    return Delivery.objects.get(pk=response.data["id"])


@pytest.fixture
def courier():
    return make_courier()


def assign(delivery, courier):
    response = Response.objects.create(task=delivery.task, executor=courier, price=50)
    client_for(delivery.task.customer).post(
        f"/api/v1/tasks/{delivery.task_id}/select", {"response": response.id}
    )
    delivery.refresh_from_db()


def pickup(delivery, courier, code=None):
    return client_for(courier).post(
        f"/api/v1/deliveries/{delivery.id}/pickup",
        {"code": code or delivery.pickup_code, "photo": make_image()},
        format="multipart",
    )


def handover(delivery, courier, code=None):
    return client_for(courier).post(
        f"/api/v1/deliveries/{delivery.id}/handover",
        {"code": code or delivery.delivery_code, "photo": make_image()},
        format="multipart",
    )


def wrong_code(code):
    return f"{(int(code) + 1) % 10000:04d}"


def test_create_delivery(customer):
    response = client_for(customer).post("/api/v1/deliveries", delivery_payload(), format="multipart")

    assert response.status_code == 201
    assert len(response.data["pickup_code"]) == 4
    assert "/track/" in response.data["tracking_url"]
    assert "delivery_code" not in response.data

    task = Task.objects.get(pk=response.data["task_id"])
    assert task.type == Task.Type.DELIVERY
    assert task.category.slug == "delivery"


def test_default_deadline_is_three_hours(delivery):
    hours = (delivery.deadline - timezone.now()).total_seconds() / 3600
    assert 2.9 < hours <= 3


def test_courier_does_not_see_pickup_code(delivery, courier):
    assign(delivery, courier)

    response = client_for(courier).get(f"/api/v1/deliveries/{delivery.id}")

    assert response.status_code == 200
    assert "pickup_code" not in response.data
    assert response.data["recipient_phone"] == "+992905555555"


def test_newbie_cannot_take_valuable_cargo(customer):
    data = (
        client_for(customer)
        .post("/api/v1/deliveries", delivery_payload(declared_value="800"), format="multipart")
        .data
    )
    url = f"/api/v1/tasks/{data['task_id']}/responses"

    newbie = client_for(make_courier()).post(url, {"price": "50"})
    verified = client_for(make_courier(User.TrustLevel.VERIFIED)).post(url, {"price": "50"})

    assert newbie.status_code == 403
    assert verified.status_code == 201


def test_recipient_gets_sms_when_courier_is_assigned(
    delivery, courier, caplog, django_capture_on_commit_callbacks
):
    with caplog.at_level(logging.INFO), django_capture_on_commit_callbacks(execute=True):
        assign(delivery, courier)

    assert "+992905555555" in caplog.text
    assert delivery.delivery_code in caplog.text
    assert delivery.tracking_token in caplog.text


def test_full_delivery_flow(delivery, courier):
    assign(delivery, courier)

    assert pickup(delivery, courier).status_code == 200
    delivery.task.refresh_from_db()
    assert delivery.task.status == Task.Status.IN_PROGRESS

    assert handover(delivery, courier).status_code == 200
    delivery.task.refresh_from_db()
    assert delivery.task.status == Task.Status.COMPLETED
    courier.executor_profile.refresh_from_db()
    assert courier.executor_profile.completed_count == 1


def test_wrong_code_is_counted(delivery, courier):
    assign(delivery, courier)

    response = pickup(delivery, courier, code=wrong_code(delivery.pickup_code))

    assert response.status_code == 400
    delivery.refresh_from_db()
    assert delivery.wrong_code_attempts == 1


def test_five_wrong_codes_flag_the_delivery(delivery, courier):
    assign(delivery, courier)
    for _ in range(5):
        pickup(delivery, courier, code=wrong_code(delivery.pickup_code))

    delivery.refresh_from_db()
    assert delivery.flagged_at is not None
    # Even the right code doesn't work now, a moderator has to look at it.
    assert pickup(delivery, courier).status_code == 409


def test_other_courier_cannot_pickup(delivery, courier):
    assign(delivery, courier)

    response = pickup(delivery, make_courier())

    assert response.status_code == 403


def test_regular_start_and_complete_are_blocked(delivery, courier):
    assign(delivery, courier)

    assert client_for(courier).post(f"/api/v1/tasks/{delivery.task_id}/start").status_code == 409
    assert (
        client_for(delivery.task.customer).post(f"/api/v1/tasks/{delivery.task_id}/complete").status_code
        == 409
    )


def test_tracking_page_without_login(api_client, delivery, courier):
    assign(delivery, courier)
    pickup(delivery, courier)

    response = api_client.get(f"/api/v1/track/{delivery.tracking_token}")

    assert response.status_code == 200
    assert response.data["status"] == "in_transit"
    assert response.data["courier"]["phone"] == courier.phone
    assert "pickup_code" not in response.data


def test_tracking_link_stops_after_handover(api_client, delivery, courier):
    assign(delivery, courier)
    pickup(delivery, courier)
    handover(delivery, courier)

    assert api_client.get(f"/api/v1/track/{delivery.tracking_token}").status_code == 404


def test_unknown_tracking_token(api_client):
    assert api_client.get("/api/v1/track/nope").status_code == 404


def test_late_delivery_alert_is_sent_once(delivery, courier, caplog):
    assign(delivery, courier)
    Delivery.objects.filter(pk=delivery.pk).update(deadline=timezone.now() - timedelta(minutes=5))

    with caplog.at_level(logging.INFO):
        call_command("check_delivery_deadlines")
        call_command("check_delivery_deadlines")

    delivery.refresh_from_db()
    assert delivery.flagged_at is not None
    assert caplog.text.count(delivery.task.customer.phone) == 1


def test_late_courier_can_still_hand_over(delivery, courier):
    assign(delivery, courier)
    pickup(delivery, courier)
    Delivery.objects.filter(pk=delivery.pk).update(deadline=timezone.now() - timedelta(minutes=5))
    call_command("check_delivery_deadlines")

    assert handover(delivery, courier).status_code == 200


def test_declared_value_is_decimal(delivery):
    assert delivery.declared_value == Decimal("100")


def test_feed_shows_cargo_value_but_not_address(delivery):
    response = client_for(make_courier()).get("/api/v1/tasks", {"type": "delivery"})

    item = response.data["results"][0]
    assert item["delivery"]["declared_value"] == "100.00"
    assert "to_address" not in item["delivery"]
