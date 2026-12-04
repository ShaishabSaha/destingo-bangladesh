from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.models import Notification
from core.services import notify
from payments import services as wallet_services
from payments.models import LedgerEntry

from .models import PassRedemption, RoutePass


class PassError(Exception):
    pass


@transaction.atomic
def purchase_pass(user, plan, purchase_key):
    """Buy a pass from the wallet. Idempotent per purchase_key."""
    existing = RoutePass.objects.filter(purchase_key=purchase_key, user=user).first()
    if existing:
        return existing, False
    if not plan.is_active or not plan.route.is_published or not plan.company.is_approved:
        raise PassError("This pass is not available.")
    entry = wallet_services.debit(
        user, plan.price, LedgerEntry.Reason.PASS, f"pass:{purchase_key}", note=f"{plan.name} ({plan.route.code})"
    )
    route_pass = RoutePass.objects.create(
        user=user,
        plan=plan,
        route=plan.route,
        tokens_total=plan.token_count,
        tokens_remaining=plan.token_count,
        price_paid=plan.price,
        purchase_key=purchase_key,
        ledger_entry=entry,
        expires_at=timezone.now() + timedelta(days=plan.validity_days),
    )
    notify(user, Notification.Kind.PASS, "Route pass purchased", f"{plan.name}: {plan.token_count} trips on {plan.route.name}.")
    return route_pass, True


def redeem_tokens(user, pass_id, route, tokens, ticket):
    """Atomically take `tokens` from a pass for a trip on `route`. Call inside the ticket transaction."""
    route_pass = RoutePass.objects.select_for_update().filter(pk=pass_id, user=user).first()
    if route_pass is None:
        raise PassError("Route pass not found.")
    if route_pass.route_id != route.pk:
        raise PassError("This pass is for a different route.")
    if route_pass.expires_at <= timezone.now():
        raise PassError("This pass has expired.")
    if route_pass.tokens_remaining < tokens:
        raise PassError("Not enough tokens left on this pass.")
    route_pass.tokens_remaining -= tokens
    route_pass.save(update_fields=["tokens_remaining"])
    return PassRedemption.objects.create(route_pass=route_pass, ticket=ticket, tokens_used=tokens)
