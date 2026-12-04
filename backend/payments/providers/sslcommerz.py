"""SSLCommerz hosted-checkout integration.

STATUS: written from SSLCommerz's published session/validation API (session endpoint
/gwprocess/v4/api.php, validation endpoint /validator/api/validationserverAPI.php). It has NOT been
run against the sandbox or live gateway in this repository. Before going live, test with your sandbox
store credentials and compare with the current official docs: https://developer.sslcommerz.com/
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation

from django.conf import settings

from .base import ConfirmResult, PaymentProvider, ProviderError


class SSLCommerzProvider(PaymentProvider):
    name = "sslcommerz"

    @property
    def _base(self):
        return "https://sandbox.sslcommerz.com" if settings.SSLCOMMERZ_SANDBOX else "https://securepay.sslcommerz.com"

    def is_configured(self):
        return bool(settings.SSLCOMMERZ_STORE_ID and settings.SSLCOMMERZ_STORE_PASSWORD)

    def initiate(self, payment, user, urls):
        if not self.is_configured():
            raise ProviderError("SSLCommerz credentials are not configured.")
        data = {
            "store_id": settings.SSLCOMMERZ_STORE_ID,
            "store_passwd": settings.SSLCOMMERZ_STORE_PASSWORD,
            "total_amount": str(payment.amount),
            "currency": payment.currency,
            "tran_id": payment.reference,
            "success_url": urls["success"],
            "fail_url": urls["fail"],
            "cancel_url": urls["cancel"],
            "ipn_url": urls["ipn"],
            "cus_name": user.display_name,
            "cus_email": user.email or "noemail@destingo.invalid",
            "cus_add1": "Bangladesh",
            "cus_city": "Dhaka",
            "cus_country": "Bangladesh",
            "cus_phone": user.phone or "01000000000",
            "shipping_method": "NO",
            "product_name": "DestinGo wallet top-up",
            "product_category": "wallet",
            "product_profile": "non-physical-goods",
        }
        request = urllib.request.Request(
            f"{self._base}/gwprocess/v4/api.php", data=urllib.parse.urlencode(data).encode(), method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
                payload = json.load(response)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise ProviderError("Could not reach the payment gateway.") from exc
        if payload.get("status") != "SUCCESS" or not payload.get("GatewayPageURL"):
            raise ProviderError("The payment gateway rejected the request.")
        return payload["GatewayPageURL"]

    def confirm(self, payment, params):
        val_id = params.get("val_id")
        if not val_id:
            return ConfirmResult(False, reason="No validation id from provider.")
        query = urllib.parse.urlencode(
            {
                "val_id": val_id,
                "store_id": settings.SSLCOMMERZ_STORE_ID,
                "store_passwd": settings.SSLCOMMERZ_STORE_PASSWORD,
                "format": "json",
            }
        )
        try:
            with urllib.request.urlopen(  # noqa: S310
                f"{self._base}/validator/api/validationserverAPI.php?{query}", timeout=15
            ) as response:
                payload = json.load(response)
        except (urllib.error.URLError, TimeoutError, ValueError):
            return ConfirmResult(False, reason="Could not verify with the gateway; try again later.")
        if payload.get("status") not in ("VALID", "VALIDATED"):
            return ConfirmResult(False, reason=f"Gateway status: {payload.get('status', 'unknown')}")
        if payload.get("tran_id") != payment.reference:
            return ConfirmResult(False, reason="Transaction id mismatch.")
        try:
            amount = Decimal(str(payload.get("currency_amount") or payload.get("amount")))
        except InvalidOperation:
            return ConfirmResult(False, reason="Invalid amount from gateway.")
        currency = payload.get("currency_type") or payload.get("currency") or ""
        return ConfirmResult(True, provider_reference=str(val_id), amount=amount, currency=currency)
