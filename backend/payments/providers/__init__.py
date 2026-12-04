from django.conf import settings

from .base import NullProvider
from .sslcommerz import SSLCommerzProvider


def get_provider():
    if settings.PAYMENT_PROVIDER == "sslcommerz":
        return SSLCommerzProvider()
    return NullProvider()
