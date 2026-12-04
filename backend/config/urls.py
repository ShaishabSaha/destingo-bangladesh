from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("operators/", include("operators.urls")),
    path("search/", include("transport.urls")),
    path("tracking/", include("tracking.urls")),
    path("payments/", include("payments.urls")),
    path("tickets/", include("tickets.urls")),
    path("passes/", include("passes.urls")),
    path("feedback/", include("feedback.urls")),
    path("reports/", include("reports.urls")),
]

handler403 = "core.views.permission_denied"
