import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.ratelimit import ratelimit
from payments.services import InsufficientFunds, get_balance

from .models import PassPlan, RoutePass
from .services import PassError, purchase_pass


@role_required("passenger")
def plans(request):
    available = PassPlan.objects.filter(
        is_active=True, route__is_published=True, company__status="approved"
    ).select_related("route", "company")
    return render(
        request,
        "passes/plans.html",
        {"plans": available, "balance": get_balance(request.user), "purchase_key": uuid.uuid4()},
    )


@role_required("passenger")
@require_POST
@ratelimit("buypass", 20, 3600, by="user")
def buy(request, plan_id):
    plan = get_object_or_404(PassPlan.objects.select_related("route", "company"), pk=plan_id)
    try:
        key = uuid.UUID(request.POST.get("purchase_key", ""))
    except ValueError:
        messages.error(request, "Invalid request. Please try again.")
        return redirect("passes:plans")
    try:
        route_pass, created = purchase_pass(request.user, plan, key)
    except InsufficientFunds:
        messages.error(request, "Not enough wallet balance. Fund your wallet first.")
        return redirect("passes:plans")
    except PassError as exc:
        messages.error(request, str(exc))
        return redirect("passes:plans")
    messages.success(request, "Route pass purchased." if created else "This purchase was already completed.")
    return redirect("passes:detail", pk=route_pass.pk)


@role_required("passenger")
def my_passes(request):
    items = RoutePass.objects.filter(user=request.user).select_related("route", "plan")
    return render(request, "passes/my_passes.html", {"passes": items})


@role_required("passenger")
def detail(request, pk):
    route_pass = get_object_or_404(RoutePass.objects.select_related("route", "plan", "ledger_entry"), pk=pk, user=request.user)
    redemptions = route_pass.redemptions.select_related("ticket", "ticket__bus")
    return render(request, "passes/detail.html", {"rp": route_pass, "redemptions": redemptions})
