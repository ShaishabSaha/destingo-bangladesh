from django.contrib import admin
from django.utils import timezone

from core.services import audit

from .models import Complaint


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("subject", "kind", "user", "company", "status", "created_at")
    list_filter = ("status", "kind", "company")
    search_fields = ("subject", "message", "user__username")
    readonly_fields = ("user", "company", "bus", "kind", "subject", "message", "created_at", "updated_at", "responded_by", "responded_at")

    def save_model(self, request, obj, form, change):
        if change and ("status" in form.changed_data or "response" in form.changed_data):
            obj.responded_by = request.user
            obj.responded_at = timezone.now()
            audit(request.user, "complaint.update", obj, {"status": obj.status})
        super().save_model(request, obj, form, change)

    def has_add_permission(self, request):
        return False
