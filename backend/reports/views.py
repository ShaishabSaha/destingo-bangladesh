"""Reports computed from stored records only."""
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone

from core.decorators import approved_operator_required
from feedback.models import Complaint
from operators.models import BusCompany
from payments.models import LedgerEntry, Payment
from tickets.models import Ticket
from transport.models import Bus, Route

from accounts.models import User


def _range(request):
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET.get("from", ""))
    except ValueError:
        start = today - timedelta(days=29)
    try:
        end = date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        end = today
    return start, end


def _tickets_in_range(qs, start, end):
    return qs.filter(issued_at__date__gte=start, issued_at__date__lte=end)


@approved_operator_required
def operator_report(request):
    start, end = _range(request)
    tickets = _tickets_in_range(Ticket.objects.filter(bus__company=request.company), start, end)
    totals = tickets.aggregate(count=Count("id"), passengers=Sum("passengers"), revenue=Sum("fare_total"))
    by_route = tickets.values("route__name", "route__code").annotate(count=Count("id"), passengers=Sum("passengers"), revenue=Sum("fare_total")).order_by("-revenue")
    by_day = tickets.annotate(day=TruncDate("issued_at")).values("day").annotate(count=Count("id"), revenue=Sum("fare_total")).order_by("day")
    by_method = tickets.values("payment_method").annotate(count=Count("id"), revenue=Sum("fare_total"))
    return render(
        request,
        "reports/operator.html",
        {"start": start, "end": end, "totals": totals, "by_route": by_route, "by_day": by_day, "by_method": by_method},
    )


@login_required
def admin_report(request):
    if request.user.role != "admin":
        raise PermissionDenied
    start, end = _range(request)
    tickets = _tickets_in_range(Ticket.objects.all(), start, end)
    context = {
        "start": start,
        "end": end,
        "ticket_totals": tickets.aggregate(count=Count("id"), revenue=Sum("fare_total")),
        "by_company": tickets.values("bus__company__name").annotate(count=Count("id"), revenue=Sum("fare_total")).order_by("-revenue"),
        "company_status": BusCompany.objects.values("status").annotate(n=Count("id")),
        "counts": {
            "passengers": User.objects.filter(role="passenger").count(),
            "operators": User.objects.filter(role="operator").count(),
            "buses": Bus.objects.count(),
            "routes": Route.objects.count(),
        },
        "pending_companies": BusCompany.objects.filter(status="pending").count(),
        "payments_by_status": Payment.objects.values("status").annotate(n=Count("id"), total=Sum("amount")),
        "ledger_totals": LedgerEntry.objects.values("entry_type").annotate(total=Sum("amount")),
        "open_complaints": Complaint.objects.filter(status="open").count(),
    }
    return render(request, "reports/admin.html", context)
