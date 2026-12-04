from django import forms

from operators.models import BusCompany

from .models import Complaint


class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ("kind", "company", "subject", "message")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company"].queryset = BusCompany.objects.filter(status="approved")
        self.fields["company"].required = False
        self.fields["company"].empty_label = "Not about a specific company"
        self.fields["message"].widget = forms.Textarea(attrs={"rows": 5})


class ResponseForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ("status", "response")
        widgets = {"response": forms.Textarea(attrs={"rows": 4})}
