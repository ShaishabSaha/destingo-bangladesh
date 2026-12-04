from django.contrib import admin

from .models import Ticket


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("reference", "user", "bus", "route", "fare_total", "payment_method", "status", "issued_at")
    list_filter = ("status", "payment_method")
    search_fields = ("reference", "user__username", "bus__bus_id")
    readonly_fields = [f.name for f in Ticket._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
