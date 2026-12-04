"""Wallet ledger and payment settlement. All money movement goes through here, inside transactions."""
import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.models import Notification
from core.services import notify

from .models import LedgerEntry, Payment, Wallet

log = logging.getLogger(__name__)
ZERO = Decimal("0.00")


class InsufficientFunds(Exception):
    pass


def get_wallet(user):
    wallet, _ = Wallet.objects.get_or_create(user=user)
    return wallet


def wallet_balance(wallet):
    totals = {
        row["entry_type"]: row["total"]
        for row in wallet.entries.values("entry_type").annotate(total=Sum("amount"))
    }
    return (totals.get(LedgerEntry.Type.CREDIT) or ZERO) - (totals.get(LedgerEntry.Type.DEBIT) or ZERO)


def get_balance(user):
    return wallet_balance(get_wallet(user))


def credit(wallet, amount, reason, reference, payment=None, created_by=None, note=""):
    return LedgerEntry.objects.create(
        wallet=wallet,
        entry_type=LedgerEntry.Type.CREDIT,
        amount=amount,
        reason=reason,
        reference=reference,
        payment=payment,
        created_by=created_by,
        note=note,
    )


@transaction.atomic
def debit(user, amount, reason, reference, note="", created_by=None):
    """Spend from the user's wallet. Locks the wallet row so concurrent spends cannot overdraw."""
    amount = Decimal(amount)
    if amount <= 0:
        raise ValueError("Amount must be positive.")
    get_wallet(user)
    wallet = Wallet.objects.select_for_update().get(user=user)
    if wallet_balance(wallet) < amount:
        raise InsufficientFunds("Not enough wallet balance.")
    return LedgerEntry.objects.create(
        wallet=wallet,
        entry_type=LedgerEntry.Type.DEBIT,
        amount=amount,
        reason=reason,
        reference=reference,
        note=note,
        created_by=created_by,
    )


@transaction.atomic
def admin_adjustment(admin_user, user, amount, direction, note):
    """Audited manual credit/debit by an administrator."""
    from core.services import audit

    if not note.strip():
        raise ValueError("A note is required for adjustments.")
    reference = f"adj:{timezone.now():%Y%m%d%H%M%S%f}:{user.pk}"
    if direction == LedgerEntry.Type.CREDIT:
        wallet = Wallet.objects.select_for_update().get(pk=get_wallet(user).pk)
        entry = credit(wallet, amount, LedgerEntry.Reason.ADMIN, reference, created_by=admin_user, note=note)
    else:
        entry = debit(user, amount, LedgerEntry.Reason.ADMIN, reference, note=note, created_by=admin_user)
    audit(admin_user, "wallet.adjust", user, {"direction": direction, "amount": str(amount), "note": note, "entry": entry.pk})
    return entry


@transaction.atomic
def settle_payment(payment_id, result):
    """Apply a provider confirmation. Idempotent: calling twice (duplicate callbacks) credits once.

    Returns (payment, newly_credited).
    """
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if payment.status == Payment.Status.SUCCEEDED:
        return payment, False

    if not result.success:
        if payment.status == Payment.Status.PENDING:
            payment.status = Payment.Status.FAILED
            payment.failure_reason = result.reason[:120]
            payment.completed_at = timezone.now()
            payment.save(update_fields=["status", "failure_reason", "completed_at"])
        return payment, False

    if result.amount != payment.amount or (result.currency and result.currency != payment.currency):
        payment.status = Payment.Status.FAILED
        payment.failure_reason = "Amount or currency mismatch"
        payment.completed_at = timezone.now()
        payment.save(update_fields=["status", "failure_reason", "completed_at"])
        log.error("Payment %s mismatch (provider amount differs).", payment.reference)
        return payment, False

    wallet = Wallet.objects.select_for_update().get(pk=get_wallet(payment.user).pk)
    credit(wallet, payment.amount, LedgerEntry.Reason.TOPUP, f"topup:{payment.reference}", payment=payment)
    payment.status = Payment.Status.SUCCEEDED
    payment.provider_reference = result.provider_reference[:80]
    payment.failure_reason = ""
    payment.completed_at = timezone.now()
    payment.save(update_fields=["status", "provider_reference", "failure_reason", "completed_at"])
    notify(
        payment.user,
        Notification.Kind.PAYMENT,
        "Wallet top-up confirmed",
        f"৳{payment.amount} was added to your wallet (ref {payment.reference}).",
    )
    return payment, True


def mark_cancelled(payment_id):
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        if payment.status == Payment.Status.PENDING:
            payment.status = Payment.Status.CANCELLED
            payment.completed_at = timezone.now()
            payment.save(update_fields=["status", "completed_at"])
    return payment
