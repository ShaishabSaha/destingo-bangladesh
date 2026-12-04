"""Send in-app reminders for route passes that expire within 3 days. Run daily (cron / scheduler)."""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Notification
from core.services import notify
from passes.models import RoutePass


class Command(BaseCommand):
    help = "Create in-app notifications for route passes that are about to expire."

    def handle(self, *args, **options):
        now = timezone.now()
        soon = now + timedelta(days=3)
        sent = 0
        passes = RoutePass.objects.filter(
            tokens_remaining__gt=0, expires_at__isnull=False, expires_at__gt=now, expires_at__lte=soon
        ).select_related("user", "route")
        for rp in passes:
            created = notify(
                rp.user,
                Notification.Kind.PASS,
                "Route pass expiring soon",
                f"Your pass for {rp.route.name} has {rp.tokens_remaining} token(s) left and expires on "
                f"{timezone.localtime(rp.expires_at):%d %b %Y}.",
                dedupe_key=f"pass-expiry:{rp.pk}",
            )
            sent += 1 if created else 0
        self.stdout.write(f"Sent {sent} reminder(s).")
