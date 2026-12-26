from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.utils import timezone

from catalog.models import Category, District
from conftest import client_for, login_staff, make_image
from deliveries import tracking
from deliveries.models import Delivery, LocationPoint
from notifications.models import Notification
from tasks.models import Task
from tasks.tests.factories import make_user

pytestmark = pytest.mark.django_db

HOME = (38.559800, 68.787000)
# About 1.1 km to the north.
DESTINATION = (38.569800, 68.787000)


@pytest.fixture
def delivery():
    task = Task.objects.create(
        customer=make_user(),
        executor=make_user(is_executor=True),
        type=Task.Type.DELIVERY,
        category=Category.objects.get(slug="delivery"),
        district=District.objects.get(slug="sino"),
        description="Documents",
        status=Task.Status.IN_PROGRESS,
    )
    return Delivery.objects.create(
        task=task,
        from_address="Rudaki 10",
        to_address="Somoni 25",
        to_latitude=DESTINATION[0],
        to_longitude=DESTINATION[1],
        cargo_photo=make_image(),
        declared_value=100,
        recipient_name="Firuz",
        recipient_phone="+992905555555",
        picked_up_at=timezone.now(),
    )


def send(delivery, user, latitude=HOME[0], longitude=HOME[1], **extra):
    data = {"latitude": latitude, "longitude": longitude, **extra}
    return client_for(user).post(f"/api/v1/deliveries/{delivery.id}/location", data, format="json")


def add_point(delivery, minutes_ago, place=HOME):
    point = LocationPoint.objects.create(delivery=delivery, latitude=place[0], longitude=place[1])
    created_at = timezone.now() - timedelta(minutes=minutes_ago)
    LocationPoint.objects.filter(pk=point.pk).update(created_at=created_at)


def set_status(delivery, status):
    Task.objects.filter(pk=delivery.task_id).update(status=status)


def track(api_client, delivery):
    return api_client.get(f"/api/v1/track/{delivery.tracking_token}")


def alerts(delivery):
    return Notification.objects.filter(user=delivery.task.customer).count()


def test_recipient_sees_the_courier(api_client, delivery):
    assert track(api_client, delivery).data["location"] is None

    # Browsers send more digits than we need.
    response = send(delivery, delivery.task.executor, 38.55980012345678, 68.78700098765432, accuracy=12.7)
    assert response.status_code == 204

    data = track(api_client, delivery).data
    assert data["location"]["latitude"] == pytest.approx(38.5598)
    assert data["location"]["accuracy"] == 13
    assert data["location"]["seconds_ago"] < 5
    assert data["minutes_to_arrival"] == 5


def test_only_the_last_place_is_shown(api_client, delivery):
    add_point(delivery, 5, HOME)
    add_point(delivery, 1, DESTINATION)

    data = track(api_client, delivery).data

    assert data["location"]["latitude"] == DESTINATION[0]
    assert 55 <= data["location"]["seconds_ago"] <= 65
    assert data["minutes_to_arrival"] == 1


def test_no_arrival_time_without_destination(api_client, delivery):
    Delivery.objects.filter(pk=delivery.pk).update(to_latitude=None, to_longitude=None)
    add_point(delivery, 0)

    data = track(api_client, delivery).data

    assert data["location"] is not None
    assert data["minutes_to_arrival"] is None


@pytest.mark.parametrize("status", [Task.Status.ASSIGNED, Task.Status.COMPLETED])
def test_courier_is_visible_only_on_the_way(api_client, delivery, status):
    add_point(delivery, 0)
    set_status(delivery, status)

    assert send(delivery, delivery.task.executor).status_code == 409
    assert track(api_client, delivery).data["location"] is None


def test_only_the_courier_can_send(api_client, delivery):
    assert send(delivery, delivery.task.customer).status_code == 403
    assert send(delivery, make_user(is_executor=True)).status_code == 403
    assert api_client.post(f"/api/v1/deliveries/{delivery.id}/location", {}).status_code == 401
    assert not LocationPoint.objects.exists()


@pytest.mark.parametrize(
    "place", [(91, 68), (38, 181), ("nan", 68), ("inf", 68), ("", 68), (None, None), ("north", 68)]
)
def test_bad_coordinates(delivery, place):
    assert send(delivery, delivery.task.executor, *place).status_code == 400


def test_alert_when_signal_is_lost(delivery):
    add_point(delivery, 1)
    assert tracking.check_couriers() == 0

    LocationPoint.objects.update(created_at=timezone.now() - timedelta(minutes=3))
    call_command("check_couriers")
    call_command("check_couriers")

    assert alerts(delivery) == 1
    delivery.refresh_from_db()
    assert delivery.flagged_at is not None


def test_alert_is_repeated_after_half_an_hour(delivery):
    add_point(delivery, 40)
    tracking.check_couriers()
    Delivery.objects.update(signal_alert_at=timezone.now() - timedelta(minutes=31))
    tracking.check_couriers()

    assert alerts(delivery) == 2


def test_no_alert_if_the_app_never_sent_a_place(delivery):
    assert tracking.check_couriers() == 0


def test_alert_when_courier_stands_still(delivery):
    for minutes in (16, 10, 5, 1):
        add_point(delivery, minutes)

    assert tracking.check_couriers() == 1
    assert tracking.check_couriers() == 0
    assert alerts(delivery) == 1


@pytest.mark.parametrize(
    "points",
    [
        [(16, HOME), (8, (38.5700, 68.7900)), (1, HOME)],
        [(10, HOME), (1, HOME)],
        [(16, DESTINATION), (8, DESTINATION), (1, DESTINATION)],
    ],
    ids=["was moving", "less than 15 minutes", "at the destination"],
)
def test_no_stop_alert(delivery, points):
    for minutes, place in points:
        add_point(delivery, minutes, place)

    assert tracking.check_couriers() == 0


def test_old_places_are_deleted(delivery):
    add_point(delivery, 31 * 24 * 60)
    add_point(delivery, 29 * 24 * 60)

    call_command("delete_old_locations")

    assert LocationPoint.objects.count() == 1


def test_moderator_sees_the_delivery_without_codes(client, delivery):
    add_point(delivery, 0)
    moderator = make_user(is_staff=True)
    moderator.groups.add(Group.objects.get(name="Moderator"))
    login_staff(client, moderator)

    page = client.get(f"/admin/deliveries/delivery/{delivery.pk}/change/").content.decode()

    assert "openstreetmap.org" in page
    assert "Somoni 25" in page
    assert delivery.tracking_token not in page
    assert "elivery code" not in page
    for url in ("tasks/task", "vacancies/vacancy", "deliveries/delivery"):
        assert client.get(f"/admin/{url}/").status_code == 200
