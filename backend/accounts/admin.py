from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin

from core.services import audit

from .models import User


@admin.register(User)
class DGUserAdmin(UserAdmin):
    list_display = ("username", "role", "phone", "company", "is_active", "date_joined")
    list_filter = ("role", "is_active")
    search_fields = ("username", "phone", "email")
    fieldsets = UserAdmin.fieldsets + (("DestinGo", {"fields": ("role", "phone", "company")}),)
    actions = ["suspend_users", "reactivate_users"]

    @admin.action(description="Suspend selected accounts")
    def suspend_users(self, request, queryset):
        for user in queryset.exclude(pk=request.user.pk).exclude(is_superuser=True):
            user.is_active = False
            user.save(update_fields=["is_active"])
            audit(request.user, "user.suspend", user)
        self.message_user(request, "Selected accounts suspended (superusers and yourself are skipped).", messages.SUCCESS)

    @admin.action(description="Reactivate selected accounts")
    def reactivate_users(self, request, queryset):
        for user in queryset:
            user.is_active = True
            user.save(update_fields=["is_active"])
            audit(request.user, "user.reactivate", user)
