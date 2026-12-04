from django.contrib import admin
from django.utils import timezone

from core.models import Notification
from core.services import audit, notify

from .models import BusCompany


@admin.register(BusCompany)
class BusCompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "status", "license_number", "created_at", "reviewed_at")
    list_filter = ("status",)
    search_fields = ("name", "license_number", "owner__username")
    readonly_fields = ("reviewed_by", "reviewed_at", "created_at")
    actions = ["approve", "reject", "suspend"]

    def _set_status(self, request, queryset, status, default_reason=""):
        for company in queryset:
            old = company.status
            company.status = status
            company.reviewed_by = request.user
            company.reviewed_at = timezone.now()
            if status == BusCompany.Status.APPROVED:
                company.rejection_reason = ""
            elif not company.rejection_reason:
                company.rejection_reason = default_reason
            company.save()
            audit(request.user, f"company.{status}", company, {"from": old, "to": status})
            notify(
                company.owner,
                Notification.Kind.COMPANY,
                f"Company {company.get_status_display().lower()}",
                f"{company.name}: status is now '{company.get_status_display()}'. {company.rejection_reason}".strip(),
            )

    @admin.action(description="Approve selected companies")
    def approve(self, request, queryset):
        self._set_status(request, queryset, BusCompany.Status.APPROVED)

    @admin.action(description="Reject selected companies")
    def reject(self, request, queryset):
        self._set_status(request, queryset, BusCompany.Status.REJECTED, "Rejected by administrator.")

    @admin.action(description="Suspend selected companies")
    def suspend(self, request, queryset):
        self._set_status(request, queryset, BusCompany.Status.SUSPENDED, "Suspended by administrator.")

    def save_model(self, request, obj, form, change):
        if change and "status" in form.changed_data:
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
            audit(request.user, f"company.{obj.status}", obj, {"via": "edit form"})
        super().save_model(request, obj, form, change)
