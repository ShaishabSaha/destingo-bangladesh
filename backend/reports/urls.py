from django.urls import path

from . import views

app_name = "reports"
urlpatterns = [
    path("operator/", views.operator_report, name="operator"),
    path("admin/", views.admin_report, name="admin"),
]
