from django.conf import settings
from django.db import models


class Complaint(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_REVIEW = "in_review", "In review"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class Kind(models.TextChoices):
        COMPLAINT = "complaint", "Complaint"
        FEEDBACK = "feedback", "Feedback"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints")
    company = models.ForeignKey(
        "operators.BusCompany", null=True, blank=True, on_delete=models.SET_NULL, related_name="complaints"
    )
    bus = models.ForeignKey("transport.Bus", null=True, blank=True, on_delete=models.SET_NULL, related_name="complaints")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.COMPLAINT)
    subject = models.CharField(max_length=120)
    message = models.TextField(max_length=2000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    response = models.TextField(blank=True, max_length=2000)
    responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.subject}"
