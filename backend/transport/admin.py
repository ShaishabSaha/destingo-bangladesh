from django.contrib import admin

from .models import Bus, CrowdStatus, FareRule, Route, RouteStop, Stop


class RouteStopInline(admin.TabularInline):
    model = RouteStop
    extra = 0


class FareRuleInline(admin.StackedInline):
    model = FareRule
    extra = 0


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "company", "is_published")
    list_filter = ("is_published", "company")
    search_fields = ("name", "code")
    inlines = [RouteStopInline, FareRuleInline]


@admin.register(Bus)
class BusAdmin(admin.ModelAdmin):
    list_display = ("bus_id", "plate_number", "company", "route", "driver", "is_active")
    list_filter = ("is_active", "company")
    search_fields = ("bus_id", "plate_number")
    readonly_fields = ("bus_id", "boarding_code", "qr_rotated_at")
    exclude = ("qr_token",)


@admin.register(Stop)
class StopAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "latitude", "longitude")
    search_fields = ("name",)


@admin.register(CrowdStatus)
class CrowdStatusAdmin(admin.ModelAdmin):
    list_display = ("bus", "level", "reported_by", "reported_at")
    readonly_fields = [f.name for f in CrowdStatus._meta.fields]

    def has_add_permission(self, request):
        return False
