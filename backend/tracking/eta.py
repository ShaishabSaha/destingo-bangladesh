"""ETA from the bus's real, live GPS fix using Barikoi Routing API."""
import json
import logging
import urllib.error
import urllib.request
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache

from .services import LIVE, bus_state

log = logging.getLogger(__name__)
ROUTES_URL = "https://barikoi.xyz/v2/api/route"


def estimate_eta(bus, stop):
    state = bus_state(bus)
    if not settings.BARIKOI_API_KEY:
        return {"available": False, "reason": "ETA is unavailable: Barikoi API key is not configured."}
    if state["state"] != LIVE:
        return {"available": False, "reason": "ETA is unavailable: the bus does not have a live location."}
    if not stop.has_coordinates:
        return {"available": False, "reason": "ETA is unavailable: this stop has no coordinates."}

    cache_key = f"eta:{bus.pk}:{stop.pk}:{round(state['latitude'], 3)}:{round(state['longitude'], 3)}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    coordinates = f"{state['longitude']},{state['latitude']};{stop.longitude},{stop.latitude}"
    url = f"{ROUTES_URL}/{coordinates}?" + urlencode({"api_key": settings.BARIKOI_API_KEY})
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=6) as response:  # noqa: S310 (fixed https URL)
            payload = json.load(response)
        route = payload["routes"][0]
        seconds = int(round(float(route["duration"])))
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as exc:
        log.warning("ETA lookup failed: %s", exc.__class__.__name__)  # never log the API key
        return {"available": False, "reason": "ETA is unavailable: the routing service did not respond."}

    result = {
        "available": True,
        "estimate": True,
        "seconds": seconds,
        "minutes": max(1, round(seconds / 60)),
        "distance_m": route.get("distance"),
        "note": "Estimated from the bus's live location and Barikoi road routing. Not a guarantee.",
    }
    cache.set(cache_key, result, 30)
    return result
