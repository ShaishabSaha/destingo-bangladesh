from .models import AuditLog, Notification


def notify(user, kind, title, message, dedupe_key=""):
    """Create an in-app notification. Returns None if this dedupe_key was already sent."""
    if dedupe_key and Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists():
        return None
    return Notification.objects.create(user=user, kind=kind, title=title, message=message, dedupe_key=dedupe_key)


def audit(actor, action, target, details=None):
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None,
        action=action,
        target_type=target.__class__.__name__,
        target_id=str(getattr(target, "pk", "")),
        details=details or {},
    )
