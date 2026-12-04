"""Small cache-based rate limiter (fixed window)."""
import functools

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse


def client_ip(request):
    if settings.USE_X_FORWARDED_FOR:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def is_limited(key, limit, window_seconds):
    cache.add(key, 0, timeout=window_seconds)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        count = 1
    return count > limit


def ratelimit(scope, limit, window_seconds, by="ip", api=False):
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            # Works for function views (request first) and DRF/class methods (self, request).
            request = args[0] if hasattr(args[0], "META") else args[1]
            user = getattr(request, "user", None)
            ident = user.pk if by == "user" and user is not None and user.is_authenticated else client_ip(request)
            if is_limited(f"rl:{scope}:{ident}", limit, window_seconds):
                if api:
                    return JsonResponse({"detail": "Too many requests. Please slow down."}, status=429)
                return HttpResponse("Too many requests. Please wait a moment and try again.", status=429)
            return view(*args, **kwargs)

        return wrapped

    return decorator
