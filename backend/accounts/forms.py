from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction

from operators.models import BusCompany

from .models import User


class PassengerRegisterForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True
        self.fields["first_name"].required = True

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.PASSENGER
        if commit:
            user.save()
        return user


class OperatorRegisterForm(UserCreationForm):
    company_name = forms.CharField(max_length=120)
    license_number = forms.CharField(max_length=60, label="Trade / transport licence number")
    company_phone = forms.CharField(max_length=20)
    address = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True
        self.fields["email"].required = True

    def clean_company_name(self):
        name = self.cleaned_data["company_name"].strip()
        if BusCompany.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("A company with this name is already registered.")
        return name

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.OPERATOR
        user.save()
        BusCompany.objects.create(
            owner=user,
            name=self.cleaned_data["company_name"],
            license_number=self.cleaned_data["license_number"],
            phone=self.cleaned_data["company_phone"],
            address=self.cleaned_data["address"],
        )
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")
