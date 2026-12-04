from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

bd_phone = RegexValidator(r"^(\+8801|01)[3-9]\d{8}$", "Enter a valid Bangladesh mobile number, e.g. 01712345678.")


class User(AbstractUser):
    class Role(models.TextChoices):
        PASSENGER = "passenger", "Passenger"
        OPERATOR = "operator", "Bus operator"
        DRIVER = "driver", "Driver / conductor"
        ADMIN = "admin", "Administrator"

    role = models.CharField(max_length=12, choices=Role.choices, default=Role.PASSENGER, db_index=True)
    phone = models.CharField(max_length=20, blank=True, validators=[bd_phone])
    # Only set for drivers/conductors: the company they work for (operators own a company instead).
    company = models.ForeignKey(
        "operators.BusCompany", null=True, blank=True, on_delete=models.SET_NULL, related_name="staff"
    )

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def operator_company(self):
        """The company this user works for (operator owner or driver), or None."""
        if self.role == self.Role.OPERATOR:
            return getattr(self, "owned_company", None)
        if self.role == self.Role.DRIVER:
            return self.company
        return None

    @property
    def display_name(self):
        return self.get_full_name() or self.username
