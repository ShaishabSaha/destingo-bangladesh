import functools

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(*roles):
    def decorator(view):
        @login_required
        @functools.wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


def approved_operator_required(view):
    """Operator with an approved company. Adds request.company."""

    @role_required("operator")
    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        company = request.user.operator_company
        if company is None:
            raise PermissionDenied
        if not company.is_approved:
            messages.warning(request, "Your company must be approved by an administrator before you can do this.")
            return redirect("operators:dashboard")
        request.company = company
        return view(request, *args, **kwargs)

    return wrapped
