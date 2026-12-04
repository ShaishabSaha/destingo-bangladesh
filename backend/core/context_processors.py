from django.conf import settings


def site(request):
    unread = 0
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        unread = user.notifications.filter(read_at__isnull=True).count()
    from payments.providers import get_provider

    return {
        "BARIKOI_API_KEY": settings.BARIKOI_API_KEY,
        "BARIKOI_MAP_STYLE": settings.BARIKOI_MAP_STYLE,
        "unread_notifications": unread,
        "payments_enabled": get_provider().is_configured(),
    }
