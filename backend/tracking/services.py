"""Location ingestion rules and freshness labels. Only real, authenticated driver updates are stored."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import LocationUpdate

LIVE, DELAYED, UNAVAILABLE = "live", "delayed", "unavailable"


class LocationRejected(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def freshness(received_at, now=None):
    """Return (state, age_seconds) for a location received at `received_at` (None = never)."""
    if received_at is None:
        return UNAVAILABLE, None
    now = now or timezone.now()
    age = max(0, int((now - received_at).total_seconds()))
    if age <= settings.LOCATION_LIVE_SECONDS:
        return LIVE, age
    if age <= settings.LOCATION_STALE_SECONDS:
        return DELAYED, age
    return UNAVAILABLE, age


def bus_state(bus):
    """Tracking state for a bus. Coordinates are only returned if the fix is live or delayed (stale)."""
    update = bus.locations.order_by("-received_at").first()
    state, age = freshness(update.received_at if update else None)
    data = {
        "bus_id": bus.bus_id,
        "state": state,
        "age_seconds": age,
        "last_update": update.received_at.isoformat() if update else None,
        "latitude": None,
        "longitude": None,
        "accuracy_m": None,
    }
    if update and state in (LIVE, DELAYED):
        data.update(latitude=update.latitude, longitude=update.longitude, accuracy_m=update.accuracy_m)
    labels = {
        LIVE: "Live",
        DELAYED: "Delayed - location is out of date",
        UNAVAILABLE: "No recent location" if update else "No location received yet",
    }
    data["label"] = labels[state]
    return data


def get_driver_bus(user):
    from transport.models import Bus

    if user.role != "driver":
        return None
    return (
        Bus.objects.filter(driver=user, is_active=True, company=user.company)
        .select_related("route", "company")
        .first()
    )


def record_location(user, latitude, longitude, accuracy_m=None, recorded_at=None):
    """Validate and store a location update from `user`. The bus is derived from the assignment,
    never from client input."""
    bus = get_driver_bus(user)
    if bus is None:
        raise LocationRejected("You are not assigned to an active bus.", status=403)
    if not bus.company.is_approved:
        raise LocationRejected("Your company is not approved.", status=403)
    now = timezone.now()
    recorded_at = recorded_at or now
    skew = timedelta(seconds=settings.LOCATION_MAX_CLOCK_SKEW_SECONDS)
    if recorded_at > now + skew or recorded_at < now - skew:
        raise LocationRejected("GPS timestamp is too far from server time. Check your device clock.")
    if accuracy_m is not None and accuracy_m > settings.LOCATION_MAX_ACCURACY_METERS:
        raise LocationRejected("GPS accuracy is too low to publish a bus location.")
    last = bus.locations.order_by("-received_at").first()
    if last and (now - last.received_at).total_seconds() < settings.LOCATION_MIN_INTERVAL_SECONDS:
        raise LocationRejected("Updates are arriving too quickly.", status=429)
    return LocationUpdate.objects.create(
        bus=bus,
        driver=user,
        latitude=latitude,
        longitude=longitude,
        accuracy_m=accuracy_m,
        recorded_at=recorded_at,
    )
