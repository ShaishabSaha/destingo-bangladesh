from django.contrib import admin

from .models import PassPlan, PassRedemption, RoutePass


@admin.register(PassPlan)
class PassPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "route", "token_count", "price", "is_active")
    list_filter = ("is_active", "company")


@admin.register(RoutePass)
class RoutePassAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "route", "tokens_remaining", "tokens_total", "expires_at")
    readonly_fields = [f.name for f in RoutePass._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PassRedemption)
class PassRedemptionAdmin(admin.ModelAdmin):
    list_display = ("route_pass", "ticket", "tokens_used", "created_at")
    readonly_fields = [f.name for f in PassRedemption._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
