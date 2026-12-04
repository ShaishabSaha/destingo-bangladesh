from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Notification


def home(request):
    return render(request, "core/home.html")


def permission_denied(request, exception=None):
    return render(request, "403.html", status=403)


@login_required
def notifications(request):
    items = list(request.user.notifications.all()[:100])
    return render(request, "core/notifications.html", {"items": items})


@login_required
@require_POST
def mark_all_read(request):
    request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
    return redirect("core:notifications")
