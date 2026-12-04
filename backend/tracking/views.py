from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.contrib.auth.decorators import login_required
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.decorators import role_required
from core.ratelimit import ratelimit
from transport.models import Bus, CrowdStatus, RouteStop, Stop
from transport.services import latest_crowd, set_crowd

from .eta import estimate_eta
from .serializers import CrowdSerializer, LocationSerializer
from .services import LocationRejected, bus_state, get_driver_bus, record_location


def can_view_bus(user, bus):
    """Public-facing buses (operational) are visible to any signed-in user; others only to their company."""
    if bus.is_operational:
        return True
    company = user.operator_company
    return user.role == "admin" or (company is not None and company.pk == bus.company_id)


def _visible_bus_or_404(user, bus_id):
    bus = get_object_or_404(Bus.objects.select_related("route", "company"), bus_id=bus_id)
    if not can_view_bus(user, bus):
        raise PermissionDenied
    return bus


class LocationIngestView(APIView):
    """POST a GPS fix from the authenticated driver's device. Bus comes from the driver's assignment."""

    @ratelimit("loc", 60, 60, by="user", api=True)
    def post(self, request):
        if request.user.role != "driver":
            return Response({"detail": "Only drivers can send bus locations."}, status=403)
        serializer = LocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            update = record_location(request.user, **serializer.validated_data)
        except LocationRejected as exc:
            return Response({"detail": str(exc)}, status=exc.status)
        return Response({"ok": True, "received_at": update.received_at.isoformat()}, status=201)


class BusStateView(APIView):
    @ratelimit("busstate", 120, 60, by="user", api=True)
    def get(self, request, bus_id):
        bus = _visible_bus_or_404(request.user, bus_id)
        crowd = latest_crowd(bus)
        data = bus_state(bus)
        data["crowd"] = dict(CrowdStatus.Level.choices)[crowd.level] if crowd else None
        data["crowd_text"] = data["crowd"] or "Crowd information unavailable"
        return Response(data)


class BusEtaView(APIView):
    @ratelimit("eta", 30, 60, by="user", api=True)
    def get(self, request, bus_id):
        bus = _visible_bus_or_404(request.user, bus_id)
        stop = get_object_or_404(Stop, pk=request.query_params.get("stop"))
        if not bus.route_id or not RouteStop.objects.filter(route_id=bus.route_id, stop=stop).exists():
            return Response({"detail": "That stop is not on this bus's route."}, status=400)
        return Response(estimate_eta(bus, stop))


class CrowdUpdateView(APIView):
    """Authorised driver/conductor (for their bus) reports the crowd level."""

    @ratelimit("crowd", 30, 60, by="user", api=True)
    def post(self, request):
        bus = get_driver_bus(request.user)
        if bus is None:
            return Response({"detail": "You are not assigned to an active bus."}, status=403)
        serializer = CrowdSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        set_crowd(bus, serializer.validated_data["level"], request.user)
        return Response({"ok": True}, status=201)


@login_required
def bus_detail(request, bus_id):
    bus = _visible_bus_or_404(request.user, bus_id)
    stops = []
    if bus.route_id:
        stops = list(RouteStop.objects.filter(route_id=bus.route_id).select_related("stop"))
    stop_json = [
        {"id": rs.stop_id, "name": rs.stop.name, "order": rs.order, "lat": rs.stop.latitude, "lng": rs.stop.longitude}
        for rs in stops
    ]
    return render(
        request,
        "tracking/bus_detail.html",
        {"bus": bus, "stops": stops, "stop_json": stop_json, "selected_stop": request.GET.get("stop", "")},
    )


@role_required("driver")
def driver_share(request):
    bus = get_driver_bus(request.user)
    return render(
        request,
        "tracking/driver.html",
        {"bus": bus, "levels": CrowdStatus.Level.choices, "state": bus_state(bus) if bus else None},
    )
