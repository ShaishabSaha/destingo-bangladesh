"""Fare calculation, crowd lookup and route search. Pure database logic - no invented data."""
import math
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

from .models import Bus, CrowdStatus, RouteStop


class FareError(ValueError):
    pass


def calculate_fare(route, boarding_order, destination_order, passengers):
    """Server-side fare. Orders are RouteStop.order values on `route`."""
    if passengers < 1 or passengers > settings.MAX_PASSENGERS_PER_TICKET:
        raise FareError(f"Passengers must be between 1 and {settings.MAX_PASSENGERS_PER_TICKET}.")
    if destination_order <= boarding_order:
        raise FareError("Destination must come after the boarding stop on this route.")
    try:
        rule = route.fare_rule
    except ObjectDoesNotExist:
        raise FareError("This route has no fare rule.")
    hops = destination_order - boarding_order
    per_passenger = max(rule.minimum_fare, rule.base_fare + rule.per_stop_fare * hops)
    return (per_passenger * passengers).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def latest_crowd(bus):
    """Latest crowd level, or None if missing/stale ('Crowd information unavailable')."""
    report = bus.crowd_reports.order_by("-reported_at").first()
    if report is None:
        return None
    if timezone.now() - report.reported_at > timedelta(minutes=settings.CROWD_STALE_MINUTES):
        return None
    return report


def set_crowd(bus, level, user):
    if level not in CrowdStatus.Level.values:
        raise ValueError("Invalid crowd level.")
    return CrowdStatus.objects.create(bus=bus, level=level, reported_by=user)


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _matches(route_stop, text, latlng):
    stop = route_stop.stop
    name = stop.name.lower()
    text = (text or "").strip().lower()
    if text and (text in name or name in text):
        return True, 0.0
    if latlng and stop.has_coordinates:
        distance = haversine_km(latlng[0], latlng[1], stop.latitude, stop.longitude)
        if distance <= settings.STOP_MATCH_RADIUS_KM:
            return True, distance
    return False, None


def search_trips(origin_text, destination_text, origin_latlng=None, destination_latlng=None):
    """Find published routes (approved companies) that visit a matching origin before a matching destination.

    Returns a list of dicts. Nothing is invented: empty list when nothing matches.
    """
    route_stops = (
        RouteStop.objects.filter(route__is_published=True, route__company__status="approved", route__company__owner__is_active=True)
        .select_related("route", "route__company", "stop")
        .order_by("route_id", "order")
    )
    by_route = {}
    for rs in route_stops:
        by_route.setdefault(rs.route_id, []).append(rs)

    results = []
    for stops in by_route.values():
        origins = [(rs, d) for rs in stops for ok, d in [_matches(rs, origin_text, origin_latlng)] if ok]
        dests = [(rs, d) for rs in stops for ok, d in [_matches(rs, destination_text, destination_latlng)] if ok]
        best = None
        for o, od in origins:
            for d, dd in dests:
                if d.order > o.order:
                    key = (d.order - o.order, od + dd)
                    if best is None or key < best[0]:
                        best = (key, o, d)
        if not best:
            continue
        _, o, d = best
        route = o.route
        try:
            fare = calculate_fare(route, o.order, d.order, 1)
        except FareError:
            continue
        buses = list(Bus.objects.filter(route=route, is_active=True).select_related("route"))
        results.append({"route": route, "boarding": o, "destination": d, "fare": fare, "buses": buses, "hops": d.order - o.order})
    results.sort(key=lambda r: (r["destination"].order - r["boarding"].order, r["route"].name))
    return results
