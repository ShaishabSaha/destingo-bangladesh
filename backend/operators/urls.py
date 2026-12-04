from django.urls import path

from . import views as v

app_name = "operators"


def crud(prefix, key, views):
    return [
        path(f"{prefix}/", views["list"], name=f"{key}_list"),
        path(f"{prefix}/new/", views["create"], name=f"{key}_create"),
        path(f"{prefix}/<int:pk>/edit/", views["edit"], name=f"{key}_edit"),
        path(f"{prefix}/<int:pk>/delete/", views["delete"], name=f"{key}_delete"),
    ]


urlpatterns = (
    [
        path("", v.dashboard, name="dashboard"),
        path("routes/<int:pk>/stops/", v.route_stops, name="route_stops"),
        path("routes/<int:pk>/stops/<int:rs_id>/remove/", v.route_stop_remove, name="route_stop_remove"),
        path("buses/<int:pk>/qr/", v.bus_qr, name="bus_qr"),
        path("buses/<int:pk>/crowd/", v.bus_crowd, name="bus_crowd"),
        path("drivers/", v.drivers, name="drivers"),
        path("drivers/new/", v.driver_create, name="driver_create"),
        path("drivers/<int:pk>/toggle/", v.driver_toggle, name="driver_toggle"),
        path("tickets/", v.tickets, name="tickets"),
    ]
    + crud("stops", "stop", v.stops)
    + crud("routes", "route", v.routes)
    + crud("buses", "bus", v.buses)
    + crud("plans", "plan", v.plans)
)
