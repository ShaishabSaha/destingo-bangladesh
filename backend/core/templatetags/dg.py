from django import template

register = template.Library()


@register.filter
def attr(obj, name):
    """Read an attribute (or call a no-arg method) by name; used by the generic list template."""
    value = getattr(obj, name, "")
    return value() if callable(value) else value


@register.filter
def taka(value):
    try:
        return f"৳{float(value):,.2f}"
    except (TypeError, ValueError):
        return "—"
