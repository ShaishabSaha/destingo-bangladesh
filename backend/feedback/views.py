from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.decorators import approved_operator_required, role_required
from core.models import Notification
from core.ratelimit import ratelimit
from core.services import notify

from .forms import ComplaintForm, ResponseForm
from .models import Complaint


@role_required("passenger")
@ratelimit("complaint", 10, 3600, by="user", )
def submit(request):
    form = ComplaintForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        complaint = form.save(commit=False)
        complaint.user = request.user
        complaint.save()
        messages.success(request, "Thank you. We have received your message.")
        return redirect("feedback:mine")
    return render(request, "feedback/form.html", {"form": form})


@role_required("passenger")
def mine(request):
    return render(request, "feedback/mine.html", {"items": Complaint.objects.filter(user=request.user).select_related("company")})


@approved_operator_required
def company_list(request):
    items = Complaint.objects.filter(company=request.company).select_related("user")
    return render(request, "feedback/company_list.html", {"items": items})


@approved_operator_required
def respond(request, pk):
    complaint = get_object_or_404(Complaint, pk=pk, company=request.company)  # ownership check
    form = ResponseForm(request.POST or None, instance=complaint)
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        c.responded_by = request.user
        c.responded_at = timezone.now()
        c.save()
        notify(c.user, Notification.Kind.COMPLAINT, "Update on your complaint", f"'{c.subject}' is now {c.get_status_display()}.")
        messages.success(request, "Response saved.")
        return redirect("feedback:company_list")
    return render(request, "feedback/respond.html", {"form": form, "complaint": complaint})
