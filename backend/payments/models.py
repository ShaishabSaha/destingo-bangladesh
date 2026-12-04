import secrets
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


def new_payment_reference():
    return "PAY-" + uuid.uuid4().hex[:20].upper()


class Wallet(models.Model):
    """One wallet per user. There is deliberately NO stored balance: it is the sum of ledger entries."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Wallet of {self.user_id}"


class Payment(models.Model):
    """A request to collect money through an external provider (wallet top-up)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    reference = models.CharField(max_length=30, unique=True, default=new_payment_reference, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("1"))])
    currency = models.CharField(max_length=3, default="BDT")
    provider = models.CharField(max_length=30)
    provider_reference = models.CharField(max_length=80, blank=True, help_text="Provider's id (e.g. validation id).")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    failure_reason = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive")]

    def __str__(self):
        return f"{self.reference} {self.amount} {self.status}"


class LedgerQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise RuntimeError("Wallet ledger entries are immutable.")

    def delete(self):
        raise RuntimeError("Wallet ledger entries are immutable.")


class LedgerEntry(models.Model):
    """Immutable credit/debit line. Corrections are made with a new, opposite entry."""

    class Type(models.TextChoices):
        CREDIT = "credit", "Credit"
        DEBIT = "debit", "Debit"

    class Reason(models.TextChoices):
        TOPUP = "topup", "Wallet top-up"
        TICKET = "ticket", "Ticket payment"
        PASS = "pass", "Route pass purchase"
        ADMIN = "admin_adjustment", "Administrative adjustment"

    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="entries")
    entry_type = models.CharField(max_length=6, choices=Type.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    # Unique: the same business event can never be recorded twice (idempotency).
    reference = models.CharField(max_length=60, unique=True)
    payment = models.ForeignKey(Payment, null=True, blank=True, on_delete=models.PROTECT, related_name="entries")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = LedgerQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["wallet", "-created_at"])]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="ledger_amount_positive")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Wallet ledger entries are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Wallet ledger entries are immutable.")

    @property
    def signed_amount(self):
        return self.amount if self.entry_type == self.Type.CREDIT else -self.amount
