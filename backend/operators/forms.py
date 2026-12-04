from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError

from accounts.models import User
from passes.models import PassPlan
from transport.models import Bus, FareRule, Route, RouteStop, Stop


class CompanyForm(forms.ModelForm):
    """Base for forms whose objects belong to the operator's company (set server-side, never from input)."""

    def __init__(self, *args, company=None, **kwargs):
        self.company = company
        super().__init__(*args, **kwargs)

    def _post_clean(self):
        super()._post_clean()
        self.instance.company = self.company
        try:
            self.instance.validate_constraints()
        except ValidationError as exc:
            self._update_errors(exc)


class StopForm(CompanyForm):
    class Meta:
        model = Stop
        fields = ("name", "latitude", "longitude")
        help_texts = {"latitude": "Optional, but needed for map display and matching by location.", "longitude": ""}

    def clean(self):
        data = super().clean()
        if (data.get("latitude") is None) != (data.get("longitude") is None):
            raise ValidationError("Enter both latitude and longitude, or leave both empty.")
        return data


class RouteForm(CompanyForm):
    class Meta:
        model = Route
        fields = ("name", "code", "is_published")

    def clean_is_published(self):
        publish = self.cleaned_data["is_published"]
        if publish:
            route = self.instance
            route.company = self.company
            problems = route.publish_problems()
            if problems:
                raise ValidationError("Cannot publish yet: " + " ".join(problems))
        return publish


class BusForm(CompanyForm):
    class Meta:
        model = Bus
        fields = ("plate_number", "route", "capacity", "driver", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["route"].queryset = Route.objects.filter(company=self.company)
        drivers = User.objects.filter(role=User.Role.DRIVER, company=self.company, is_active=True)
        self.fields["driver"].queryset = drivers
        self.fields["driver"].label = "Driver / conductor (shares the bus location)"


class RouteStopForm(forms.ModelForm):
    class Meta:
        model = RouteStop
        fields = ("stop", "order")

    def __init__(self, *args, route=None, **kwargs):
        self.route = route
        super().__init__(*args, **kwargs)
        self.fields["stop"].queryset = Stop.objects.filter(company=route.company)

    def _post_clean(self):
        super()._post_clean()
        self.instance.route = self.route
        try:
            self.instance.validate_constraints()
        except ValidationError:
            self.add_error(None, "That stop is already on the route, or that position number is taken.")


class FareRuleForm(forms.ModelForm):
    class Meta:
        model = FareRule
        fields = ("base_fare", "per_stop_fare", "minimum_fare")
        help_texts = {"base_fare": "Fare = max(minimum, base + per-stop x stops travelled), per passenger (BDT)."}


class PassPlanForm(CompanyForm):
    class Meta:
        model = PassPlan
        fields = ("route", "name", "token_count", "price", "validity_days", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["route"].queryset = Route.objects.filter(company=self.company)


class DriverForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "first_name", "phone")

    def __init__(self, *args, company=None, **kwargs):
        self.company = company
        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True
        self.fields["first_name"].required = True

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.DRIVER
        user.company = self.company
        user.save()
        return user
