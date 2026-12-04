from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from core.ratelimit import ratelimit

from .models import LedgerEntry, Payment
from .providers import get_provider
from .providers.base import ProviderError
from .services import get_balance, get_wallet, mark_cancelled, settle_payment


@login_required
def wallet(request):
    w = get_wallet(request.user)
    return render(
        request,
        "payments/wallet.html",
        {
            "balance": get_balance(request.user),
            "entries": w.entries.all()[:50],
            "payments": Payment.objects.filter(user=request.user)[:20],
            "min_topup": settings.MIN_TOPUP_AMOUNT,
            "max_topup": settings.MAX_TOPUP_AMOUNT,
        },
    )


@login_required
@require_POST
@ratelimit("topup", 10, 3600, by="user")
def topup(request):
    provider = get_provider()
    if not provider.is_configured():
        messages.error(request, "Wallet funding is unavailable: no payment provider is configured yet.")
        return redirect("payments:wallet")
    try:
        amount = Decimal(request.POST.get("amount", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        messages.error(request, "Enter a valid amount.")
        return redirect("payments:wallet")
    if not (settings.MIN_TOPUP_AMOUNT <= amount <= settings.MAX_TOPUP_AMOUNT):
        messages.error(request, f"Amount must be between ৳{settings.MIN_TOPUP_AMOUNT} and ৳{settings.MAX_TOPUP_AMOUNT}.")
        return redirect("payments:wallet")
    payment = Payment.objects.create(user=request.user, amount=amount, currency=settings.PAYMENT_CURRENCY, provider=provider.name)
    base = settings.SITE_BASE_URL
    urls = {
        "success": f"{base}/payments/callback/success/",
        "fail": f"{base}/payments/callback/fail/",
        "cancel": f"{base}/payments/callback/cancel/",
        "ipn": f"{base}/payments/callback/ipn/",
    }
    try:
        redirect_url = provider.initiate(payment, request.user, urls)
    except ProviderError as exc:
        payment.status = Payment.Status.FAILED
        payment.failure_reason = str(exc)[:120]
        payment.save(update_fields=["status", "failure_reason"])
        messages.error(request, "Could not start the payment. Nothing was charged. Please try again later.")
        return redirect("payments:wallet")
    return redirect(redirect_url)


def _payment_from_params(params):
    reference = params.get("tran_id", "")
    return Payment.objects.filter(reference=reference).first()


def _verify(payment, params):
    provider = get_provider()
    result = provider.confirm(payment, params)
    return settle_payment(payment.pk, result)


@csrf_exempt  # called by the payment gateway, not by our forms; authenticity comes from server-side confirmation
@require_http_methods(["POST", "GET"])
@ratelimit("pay_cb", 60, 60)
def callback_success(request):
    params = request.POST if request.method == "POST" else request.GET
    payment = _payment_from_params(params)
    if payment is None:
        return redirect("payments:wallet")
    payment, credited = _verify(payment, params)
    if payment.status == Payment.Status.SUCCEEDED:
        messages.success(request, "Payment confirmed. Your wallet has been credited.")
    elif payment.status == Payment.Status.PENDING:
        messages.info(request, "Payment is still being confirmed.")
    else:
        messages.error(request, "Payment could not be verified. You have not been charged by DestinGo.")
    if request.user.is_authenticated:
        return redirect("payments:wallet")
    return redirect("accounts:login")


@csrf_exempt
@require_http_methods(["POST", "GET"])
@ratelimit("pay_cb", 60, 60)
def callback_fail(request):
    params = request.POST if request.method == "POST" else request.GET
    payment = _payment_from_params(params)
    if payment and payment.status == Payment.Status.PENDING:
        # Do not trust the browser: confirm with the provider before marking failed.
        _verify(payment, params)
    messages.error(request, "The payment was not completed.")
    return redirect("payments:wallet")


@csrf_exempt
@require_http_methods(["POST", "GET"])
@ratelimit("pay_cb", 60, 60)
def callback_cancel(request):
    params = request.POST if request.method == "POST" else request.GET
    payment = _payment_from_params(params)
    if payment:
        mark_cancelled(payment.pk)
    messages.info(request, "Payment cancelled.")
    return redirect("payments:wallet")


@csrf_exempt
@require_http_methods(["POST"])
@ratelimit("pay_ipn", 120, 60)
def callback_ipn(request):
    """Server-to-server notification. Always re-verified with the provider; duplicates are harmless."""
    from django.http import HttpResponse

    payment = _payment_from_params(request.POST)
    if payment is not None:
        _verify(payment, request.POST)
    return HttpResponse("OK")


@login_required
def receipt(request, reference):
    entry = get_object_or_404(
        LedgerEntry.objects.select_related("wallet", "payment"), reference=reference, wallet__user=request.user
    )
    return render(request, "payments/receipt.html", {"entry": entry})
