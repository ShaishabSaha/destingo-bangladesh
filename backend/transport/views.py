from django.shortcuts import render

from tracking.services import bus_state

from .models import CrowdStatus
from .services import latest_crowd, search_trips


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def results(request):
    origin = request.GET.get("origin", "").strip()
    destination = request.GET.get("destination", "").strip()
    if not origin or not destination:
        return render(request, "transport/results.html", {"searched": False})
    o_ll = (_float(request.GET.get("olat")), _float(request.GET.get("olng")))
    d_ll = (_float(request.GET.get("dlat")), _float(request.GET.get("dlng")))
    o_ll = o_ll if None not in o_ll else None
    d_ll = d_ll if None not in d_ll else None
    trips = search_trips(origin, destination, o_ll, d_ll)
    labels = dict(CrowdStatus.Level.choices)
    for trip in trips:
        rows = []
        for bus in trip["buses"]:
            crowd = latest_crowd(bus)
            rows.append({"bus": bus, "state": bus_state(bus), "crowd": labels[crowd.level] if crowd else None})
        trip["bus_rows"] = rows
    return render(
        request,
        "transport/results.html",
        {"searched": True, "origin": origin, "destination": destination, "trips": trips},
    )
