import secrets
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


def new_ticket_reference():
    return "TKT-" + secrets.token_hex(8).upper()


class Ticket(models.Model):
    class Status(models.TextChoices):
        VALID = "valid", "Valid"
        USED = "used", "Used"
        CANCELLED = "cancelled", "Cancelled"

    class Method(models.TextChoices):
        WALLET = "wallet", "Wallet"
        PASS = "route_pass", "Route pass"

    reference = models.CharField(max_length=24, unique=True, default=new_ticket_reference, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tickets")
    bus = models.ForeignKey("transport.Bus", on_delete=models.PROTECT, related_name="tickets")
    route = models.ForeignKey("transport.Route", on_delete=models.PROTECT, related_name="tickets")
    boarding_stop = models.ForeignKey("transport.Stop", on_delete=models.PROTECT, related_name="+")
    destination_stop = models.ForeignKey("transport.Stop", on_delete=models.PROTECT, related_name="+")
    passengers = models.PositiveSmallIntegerField()
    fare_total = models.DecimalField(max_digits=8, decimal_places=2)
    payment_method = models.CharField(max_length=12, choices=Method.choices)
    ledger_entry = models.OneToOneField(
        "payments.LedgerEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="ticket"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.VALID, db_index=True)
    # Client-generated key (one per checkout page load): submitting twice returns the same ticket.
    idempotency_key = models.UUIDField(default=uuid.uuid4)
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "idempotency_key"], name="uniq_ticket_idempotency"),
            models.CheckConstraint(condition=Q(passengers__gte=1), name="ticket_passengers_positive"),
        ]
        indexes = [models.Index(fields=["bus", "-issued_at"])]

    def __str__(self):
        return self.reference

    @property
    def effective_status(self):
        if self.status == self.Status.VALID and self.expires_at <= timezone.now():
            return "expired"
        return self.status

    @property
    def effective_status_label(self):
        return dict(self.Status.choices).get(self.effective_status, "Expired")
