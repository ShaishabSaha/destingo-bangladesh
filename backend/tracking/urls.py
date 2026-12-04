from django.urls import path

from . import views

app_name = "tracking"
urlpatterns = [
    path("api/location/", views.LocationIngestView.as_view(), name="api_location"),
    path("api/crowd/", views.CrowdUpdateView.as_view(), name="api_crowd"),
    path("api/buses/<str:bus_id>/", views.BusStateView.as_view(), name="api_bus"),
    path("api/buses/<str:bus_id>/eta/", views.BusEtaView.as_view(), name="api_eta"),
    path("bus/<str:bus_id>/", views.bus_detail, name="bus"),
    path("driver/", views.driver_share, name="driver"),
]
