from dataclasses import dataclass
from decimal import Decimal


class ProviderError(Exception):
    """The provider could not be reached or rejected the request."""


@dataclass
class ConfirmResult:
    success: bool
    provider_reference: str = ""
    amount: Decimal | None = None
    currency: str = ""
    reason: str = ""


class PaymentProvider:
    """Interface every payment gateway implements. Money is only credited after confirm() succeeds."""

    name = ""

    def is_configured(self):
        raise NotImplementedError

    def initiate(self, payment, user, urls):
        """Start a payment; return the URL to redirect the passenger to. `urls` has success/fail/cancel/ipn."""
        raise NotImplementedError

    def confirm(self, payment, params):
        """Server-to-server confirmation with the provider. Never trust browser-supplied status."""
        raise NotImplementedError


class NullProvider(PaymentProvider):
    """Used when no real gateway is configured. Wallet funding is unavailable - nothing is simulated."""

    name = "none"

    def is_configured(self):
        return False

    def initiate(self, payment, user, urls):
        raise ProviderError("No payment provider is configured.")

    def confirm(self, payment, params):
        return ConfirmResult(success=False, reason="No payment provider is configured.")
