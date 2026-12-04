import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.ratelimit import ratelimit
from passes.models import RoutePass
from payments.services import get_balance
from transport.models import RouteStop

from .models import Ticket
from .qr import qr_svg
from .services import TicketError, bus_for_boarding, can_verify, issue_ticket, redeem_ticket


@role_required("passenger")
def scan(request):
    """Scan the bus QR with the camera, or type the boarding code."""
    code = request.GET.get("code", "").strip()
    if code:
        return redirect("tickets:board", token=code)
    return render(request, "tickets/scan.html")


@role_required("passenger")
@ratelimit("qr", 30, 60, by="user")
def board(request, token):
    bus = bus_for_boarding(token)
    if bus is None:
        messages.error(request, "This QR/code is not valid or the bus is not in service.")
        return redirect("tickets:scan")
    route_stops = list(RouteStop.objects.filter(route=bus.route).select_related("stop"))
    passes = [
        p
        for p in RoutePass.objects.filter(user=request.user, route=bus.route, tokens_remaining__gt=0)
        if p.status == "active"
    ]
    if request.method == "POST":
        try:
            key = uuid.UUID(request.POST.get("idempotency_key", ""))
            boarding_id = int(request.POST.get("boarding_stop", ""))
            destination_id = int(request.POST.get("destination_stop", ""))
            count = int(request.POST.get("passengers", "1"))
            method = request.POST.get("method", "")
            pass_id = int(request.POST["pass_id"]) if request.POST.get("pass_id") else None
        except (ValueError, TypeError):
            messages.error(request, "Please check the form and try again.")
            return redirect("tickets:board", token=token)
        try:
            ticket, created = issue_ticket(request.user, bus, boarding_id, destination_id, count, method, key, pass_id)
        except TicketError as exc:
            messages.error(request, str(exc))
            return redirect("tickets:board", token=token)
        if created:
            messages.success(request, "Payment complete. Here is your ticket.")
        return redirect("tickets:detail", reference=ticket.reference)
    return render(
        request,
        "tickets/board.html",
        {
            "bus": bus,
            "route_stops": route_stops,
            "passes": passes,
            "balance": get_balance(request.user),
            "idempotency_key": uuid.uuid4(),
            "max_passengers": settings.MAX_PASSENGERS_PER_TICKET,
            "token": token,
        },
    )


@role_required("passenger")
def detail(request, reference):
    ticket = get_object_or_404(
        Ticket.objects.select_related("bus", "route", "boarding_stop", "destination_stop", "ledger_entry"),
        reference=reference,
        user=request.user,
    )
    verify_url = f"{settings.SITE_BASE_URL}/tickets/verify/{ticket.reference}/"
    return render(request, "tickets/detail.html", {"ticket": ticket, "qr": qr_svg(verify_url)})


@role_required("passenger")
def history(request):
    tickets = Ticket.objects.filter(user=request.user).select_related("bus", "route", "boarding_stop", "destination_stop", "ledger_entry")
    return render(request, "tickets/history.html", {"tickets": tickets})


@login_required
@ratelimit("verify", 60, 60, by="user")
def verify(request, reference=None):
    """For the bus's own operator/driver: look up a ticket and mark it used."""
    if request.user.operator_company is None:
        raise PermissionDenied
    reference = reference or (request.POST.get("reference") or request.GET.get("reference") or "").strip().upper()
    ticket, problem, redeemed = None, None, False
    if reference:
        ticket = Ticket.objects.select_related("bus", "route", "boarding_stop", "destination_stop").filter(reference=reference).first()
        if ticket is None or not can_verify(request.user, ticket):
            ticket, problem = None, "Ticket not found for your company."
        elif request.method == "POST" and request.POST.get("action") == "redeem":
            ticket, problem = redeem_ticket(request.user, reference)
            redeemed = problem is None
            if ticket is not None:
                ticket.refresh_from_db()
    return render(
        request, "tickets/verify.html", {"ticket": ticket, "problem": problem, "redeemed": redeemed, "reference": reference}
    )
