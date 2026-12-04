from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.models import Notification
from core.services import notify
from passes.services import PassError, redeem_tokens
from payments import services as wallet_services
from payments.models import LedgerEntry
from transport.models import Bus, RouteStop
from transport.services import FareError, calculate_fare

from .models import Ticket


class TicketError(Exception):
    pass


def bus_for_boarding(token_or_code):
    """Find an operational bus from its QR token or typed boarding code. None if unknown/rotated."""
    value = (token_or_code or "").strip()
    if not value:
        return None
    bus = (
        Bus.objects.select_related("route", "company")
        .filter(qr_token=value)
        .first()
        or Bus.objects.select_related("route", "company").filter(boarding_code=value.upper()).first()
    )
    if bus is None or not bus.is_operational:
        return None
    return bus


def issue_ticket(user, bus, boarding_stop_id, destination_stop_id, passengers, method, idempotency_key, pass_id=None):
    """Create a ticket after payment (wallet debit) or pass redemption. Returns (ticket, created).

    Everything happens in one transaction: if payment fails, no ticket exists; if the ticket cannot be
    saved, no money moves.
    """
    existing = Ticket.objects.filter(user=user, idempotency_key=idempotency_key).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            return _issue(user, bus, boarding_stop_id, destination_stop_id, passengers, method, idempotency_key, pass_id), True
    except IntegrityError:
        # A concurrent request with the same idempotency key won the race; return its ticket.
        existing = Ticket.objects.filter(user=user, idempotency_key=idempotency_key).first()
        if existing:
            return existing, False
        raise


def _issue(user, bus, boarding_stop_id, destination_stop_id, passengers, method, idempotency_key, pass_id):
    bus = Bus.objects.select_related("route", "company").get(pk=bus.pk)
    if not bus.is_operational:
        raise TicketError("This bus is not available for boarding.")
    stops = {
        rs.stop_id: rs
        for rs in RouteStop.objects.filter(route=bus.route, stop_id__in=[boarding_stop_id, destination_stop_id])
    }
    boarding = stops.get(boarding_stop_id)
    destination = stops.get(destination_stop_id)
    if boarding is None or destination is None:
        raise TicketError("Choose stops that belong to this bus's route.")
    try:
        fare = calculate_fare(bus.route, boarding.order, destination.order, passengers)
    except FareError as exc:
        raise TicketError(str(exc)) from exc

    ticket = Ticket(
        user=user,
        bus=bus,
        route=bus.route,
        boarding_stop=boarding.stop,
        destination_stop=destination.stop,
        passengers=passengers,
        fare_total=fare,
        payment_method=method,
        idempotency_key=idempotency_key,
        expires_at=timezone.now() + timedelta(minutes=settings.TICKET_VALID_MINUTES),
    )
    ticket.save()
    if method == Ticket.Method.WALLET:
        try:
            ticket.ledger_entry = wallet_services.debit(
                user, fare, LedgerEntry.Reason.TICKET, f"ticket:{ticket.reference}", note=f"{bus.route.code} {bus.bus_id}"
            )
        except wallet_services.InsufficientFunds as exc:
            raise TicketError("Not enough wallet balance for this trip.") from exc
        ticket.save(update_fields=["ledger_entry"])
    elif method == Ticket.Method.PASS:
        try:
            redeem_tokens(user, pass_id, bus.route, passengers, ticket)
        except PassError as exc:
            raise TicketError(str(exc)) from exc
    else:
        raise TicketError("Unknown payment method.")
    notify(
        user,
        Notification.Kind.TICKET,
        "Ticket issued",
        f"{ticket.reference}: {ticket.boarding_stop.name} to {ticket.destination_stop.name} on {bus.bus_id}.",
    )
    return ticket


def can_verify(user, ticket):
    company = user.operator_company
    return company is not None and company.pk == ticket.bus.company_id and company.is_approved


@transaction.atomic
def redeem_ticket(user, reference):
    """Mark a ticket used (one-time). Returns (ticket, message) where message is None on success."""
    ticket = Ticket.objects.select_for_update().select_related("bus", "route").filter(reference=reference).first()
    if ticket is None:
        return None, "Ticket not found."
    if not can_verify(user, ticket):
        return ticket, "You are not allowed to verify tickets for this bus."
    state = ticket.effective_status
    if state == "used":
        return ticket, "This ticket has already been used."
    if state == "expired":
        return ticket, "This ticket has expired."
    if state != "valid":
        return ticket, "This ticket is not valid."
    ticket.status = Ticket.Status.USED
    ticket.used_at = timezone.now()
    ticket.verified_by = user
    ticket.save(update_fields=["status", "used_at", "verified_by"])
    return ticket, None
