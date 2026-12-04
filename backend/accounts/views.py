from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator

from core.ratelimit import ratelimit
from passes.models import RoutePass
from payments.services import get_balance
from tickets.models import Ticket

from .forms import OperatorRegisterForm, PassengerRegisterForm, ProfileForm


@method_decorator(ratelimit("login", 10, 300), name="post")
class RateLimitedLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


def register(request):
    form = PassengerRegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to DestinGo! Your account is ready.")
        return redirect("accounts:dashboard")
    return render(request, "accounts/register.html", {"form": form, "title": "Passenger registration"})


def register_operator(request):
    form = OperatorRegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Company submitted. An administrator must approve it before you can operate buses.")
        return redirect("operators:dashboard")
    return render(request, "accounts/register.html", {"form": form, "title": "Bus company registration"})


@login_required
def dashboard(request):
    user = request.user
    if user.role == user.Role.OPERATOR:
        return redirect("operators:dashboard")
    if user.role == user.Role.DRIVER:
        return redirect("tracking:driver")
    if user.role == user.Role.ADMIN:
        return redirect("reports:admin")
    tickets = Ticket.objects.filter(user=user).select_related("route", "bus")[:5]
    passes = RoutePass.objects.filter(user=user).select_related("route")[:5]
    return render(
        request,
        "accounts/dashboard.html",
        {"balance": get_balance(user), "tickets": tickets, "passes": passes},
    )


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})
