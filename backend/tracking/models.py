from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class LocationUpdate(models.Model):
    """One GPS fix sent by an authorised driver device. Never created by the server itself."""

    bus = models.ForeignKey("transport.Bus", on_delete=models.CASCADE, related_name="locations")
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    latitude = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    longitude = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    accuracy_m = models.FloatField(null=True, blank=True)
    recorded_at = models.DateTimeField(help_text="Time of the GPS fix reported by the device (validated).")
    received_at = models.DateTimeField(auto_now_add=True, help_text="Server time when the update arrived.")

    class Meta:
        ordering = ["-received_at"]
        indexes = [models.Index(fields=["bus", "-received_at"])]

    def __str__(self):
        return f"{self.bus_id} @ {self.received_at:%H:%M:%S}"
