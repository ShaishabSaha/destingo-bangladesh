from django.contrib import admin

from .models import LocationUpdate


@admin.register(LocationUpdate)
class LocationUpdateAdmin(admin.ModelAdmin):
    list_display = ("bus", "latitude", "longitude", "accuracy_m", "recorded_at", "received_at")
    list_filter = ("bus",)
    readonly_fields = [f.name for f in LocationUpdate._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
