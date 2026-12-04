from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib import admin, messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from accounts.models import User

from .models import LedgerEntry, Payment, Wallet
from .services import InsufficientFunds, admin_adjustment, wallet_balance


class AdjustForm(forms.Form):
    direction = forms.ChoiceField(choices=LedgerEntry.Type.choices)
    amount = forms.DecimalField(min_value=Decimal("0.01"), max_digits=10, decimal_places=2)
    note = forms.CharField(max_length=200, help_text="Required. Stored in the ledger and audit log.")


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ("reference", "user", "amount", "provider", "status", "created_at", "completed_at")
    list_filter = ("status", "provider")
    search_fields = ("reference", "provider_reference", "user__username")


@admin.register(LedgerEntry)
class LedgerEntryAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "wallet", "entry_type", "amount", "reason", "reference")
    list_filter = ("entry_type", "reason")
    search_fields = ("reference", "wallet__user__username")


@admin.register(Wallet)
class WalletAdmin(ReadOnlyAdmin):
    list_display = ("user", "balance_display", "adjust_link", "created_at")
    search_fields = ("user__username",)

    @admin.display(description="Balance (from ledger)")
    def balance_display(self, obj):
        return wallet_balance(obj)

    @admin.display(description="Adjust")
    def adjust_link(self, obj):
        return format_html('<a href="{}">Adjust balance</a>', reverse("admin:payments_wallet_adjust", args=[obj.pk]))

    def get_urls(self):
        return [
            path("<int:wallet_id>/adjust/", self.admin_site.admin_view(self.adjust_view), name="payments_wallet_adjust")
        ] + super().get_urls()

    def adjust_view(self, request, wallet_id):
        if not request.user.is_superuser:
            messages.error(request, "Only superusers can adjust wallets.")
            return redirect("admin:payments_wallet_changelist")
        wallet = Wallet.objects.select_related("user").get(pk=wallet_id)
        form = AdjustForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                admin_adjustment(request.user, wallet.user, form.cleaned_data["amount"], form.cleaned_data["direction"], form.cleaned_data["note"])
                messages.success(request, "Adjustment recorded in the ledger and audit log.")
                return redirect("admin:payments_wallet_change", wallet.pk)
            except InsufficientFunds:
                form.add_error("amount", "Debit is larger than the wallet balance.")
        context = {**self.admin_site.each_context(request), "form": form, "wallet": wallet, "title": f"Adjust wallet of {wallet.user}"}
        return TemplateResponse(request, "admin/wallet_adjust.html", context)
