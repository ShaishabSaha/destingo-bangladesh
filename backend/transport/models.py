import secrets
import string
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Stop(models.Model):
    company = models.ForeignKey("operators.BusCompany", on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=120)
    latitude = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)])
    longitude = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-180), MaxValueValidator(180)])

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_stop_name_per_company", violation_error_message="You already have a stop with this name.")]

    def __str__(self):
        return self.name

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None


class Route(models.Model):
    company = models.ForeignKey("operators.BusCompany", on_delete=models.CASCADE, related_name="routes")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20)
    is_published = models.BooleanField(default=False, help_text="Only published routes appear in passenger search.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_route_code_per_company", violation_error_message="You already have a route with this code.")]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def publish_problems(self):
        """Reasons this route cannot be published yet (empty list = OK)."""
        problems = []
        if not self.company.is_approved:
            problems.append("Company is not approved.")
        if self.pk is None or self.route_stops.count() < 2:
            problems.append("Add at least two stops.")
        if self.pk is None or not hasattr(self, "fare_rule"):
            problems.append("Set a fare rule.")
        return problems


class RouteStop(models.Model):
    """A stop at a position (order) along a route. Direction is increasing order."""

    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="route_stops")
    stop = models.ForeignKey(Stop, on_delete=models.PROTECT, related_name="route_stops")
    order = models.PositiveIntegerField()

    class Meta:
        ordering = ["route", "order"]
        constraints = [
            models.UniqueConstraint(fields=["route", "order"], name="uniq_route_order"),
            models.UniqueConstraint(fields=["route", "stop"], name="uniq_route_stop"),
        ]

    def __str__(self):
        return f"{self.route.code} #{self.order} {self.stop.name}"


class FareRule(models.Model):
    """Fare = max(minimum_fare, base_fare + per_stop_fare x stops travelled), per passenger."""

    route = models.OneToOneField(Route, on_delete=models.CASCADE, related_name="fare_rule")
    base_fare = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    per_stop_fare = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    minimum_fare = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("1"))])

    def __str__(self):
        return f"Fare for {self.route.code}"


def _generate_bus_id():
    alphabet = string.ascii_uppercase + string.digits
    return "DG-" + "".join(secrets.choice(alphabet) for _ in range(6))


class Bus(models.Model):
    company = models.ForeignKey("operators.BusCompany", on_delete=models.CASCADE, related_name="buses")
    bus_id = models.CharField(max_length=12, unique=True, editable=False)
    plate_number = models.CharField(max_length=30)
    route = models.ForeignKey(Route, null=True, blank=True, on_delete=models.SET_NULL, related_name="buses")
    capacity = models.PositiveIntegerField(default=40)
    driver = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_bus"
    )
    is_active = models.BooleanField(default=True)
    # Secret in the boarding QR code. Rotating it invalidates previously printed QR codes.
    qr_token = models.CharField(max_length=40, unique=True, editable=False)
    qr_rotated_at = models.DateTimeField(default=timezone.now, editable=False)
    # Short code passengers can type when the camera cannot scan.
    boarding_code = models.CharField(max_length=10, unique=True, editable=False)

    class Meta:
        ordering = ["bus_id"]
        verbose_name_plural = "buses"
        constraints = [models.UniqueConstraint(fields=["company", "plate_number"], name="uniq_plate_per_company", violation_error_message="This plate number is already registered.")]

    def __str__(self):
        return f"{self.bus_id} ({self.plate_number})"

    def save(self, *args, **kwargs):
        if not self.bus_id:
            self.bus_id = self._unique("bus_id", _generate_bus_id)
        if not self.qr_token:
            self.qr_token = secrets.token_urlsafe(24)
        if not self.boarding_code:
            self.boarding_code = self._unique("boarding_code", lambda: "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(8)))
        super().save(*args, **kwargs)

    @classmethod
    def _unique(cls, field, factory):
        while True:
            value = factory()
            if not cls.objects.filter(**{field: value}).exists():
                return value

    def rotate_qr(self):
        self.qr_token = secrets.token_urlsafe(24)
        self.boarding_code = self._unique(
            "boarding_code", lambda: "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(8))
        )
        self.qr_rotated_at = timezone.now()
        self.save(update_fields=["qr_token", "boarding_code", "qr_rotated_at"])

    @property
    def is_operational(self):
        return bool(
            self.is_active and self.route_id and self.route.is_published and self.company.is_approved
        )


class CrowdStatus(models.Model):
    class Level(models.TextChoices):
        LESS = "less", "Less Crowded"
        MODERATE = "moderate", "Moderately Crowded"
        CROWDED = "crowded", "Crowded"

    bus = models.ForeignKey(Bus, on_delete=models.CASCADE, related_name="crowd_reports")
    level = models.CharField(max_length=10, choices=Level.choices)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reported_at"]
        indexes = [models.Index(fields=["bus", "-reported_at"])]
