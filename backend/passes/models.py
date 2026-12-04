from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class PassPlan(models.Model):
    """A prepaid pass product defined by an operator for one of its routes."""

    company = models.ForeignKey("operators.BusCompany", on_delete=models.CASCADE, related_name="pass_plans")
    route = models.ForeignKey("transport.Route", on_delete=models.CASCADE, related_name="pass_plans")
    name = models.CharField(max_length=80)
    token_count = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("1"))])
    validity_days = models.PositiveIntegerField(default=30, validators=[MinValueValidator(1)])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["route__name", "token_count"]

    def __str__(self):
        return f"{self.name}: {self.token_count} trips on {self.route.code}"


class RoutePass(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="route_passes")
    plan = models.ForeignKey(PassPlan, on_delete=models.PROTECT, related_name="purchases")
    route = models.ForeignKey("transport.Route", on_delete=models.PROTECT, related_name="route_passes")
    tokens_total = models.PositiveIntegerField()
    tokens_remaining = models.PositiveIntegerField()
    price_paid = models.DecimalField(max_digits=8, decimal_places=2)
    purchase_key = models.UUIDField(unique=True)  # blocks double-submit of the purchase form
    ledger_entry = models.OneToOneField("payments.LedgerEntry", on_delete=models.PROTECT, related_name="route_pass")
    purchased_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-purchased_at"]
        constraints = [
            models.CheckConstraint(condition=Q(tokens_remaining__lte=F("tokens_total")), name="pass_tokens_within_total"),
        ]  # tokens_remaining is unsigned, so it can never go below zero at the database level either

    def __str__(self):
        return f"Pass {self.pk} ({self.tokens_remaining}/{self.tokens_total})"

    @property
    def status(self):
        if self.expires_at <= timezone.now():
            return "expired"
        if self.tokens_remaining == 0:
            return "used up"
        return "active"


class PassRedemption(models.Model):
    route_pass = models.ForeignKey(RoutePass, on_delete=models.PROTECT, related_name="redemptions")
    ticket = models.OneToOneField("tickets.Ticket", on_delete=models.PROTECT, related_name="pass_redemption")
    tokens_used = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
