from django.contrib import messages
from django.forms import Form
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.models import User
from core.decorators import approved_operator_required, role_required
from core.services import audit
from passes.models import PassPlan
from tickets.models import Ticket
from tickets.qr import qr_svg
from tracking.services import bus_state
from transport.models import Bus, CrowdStatus, FareRule, Route, RouteStop, Stop
from transport.services import latest_crowd, set_crowd

from django.conf import settings

from .forms import BusForm, DriverForm, FareRuleForm, PassPlanForm, RouteForm, RouteStopForm, StopForm


@role_required("operator")
def dashboard(request):
    company = request.user.operator_company
    if company is None:
        raise PermissionDenied
    context = {"company": company}
    if company.is_approved:
        labels = dict(CrowdStatus.Level.choices)
        rows = []
        for bus in Bus.objects.filter(company=company).select_related("route", "driver"):
            crowd = latest_crowd(bus)
            rows.append({"bus": bus, "state": bus_state(bus), "crowd": labels[crowd.level] if crowd else None})
        context.update(
            rows=rows,
            levels=CrowdStatus.Level.choices,
            recent_tickets=Ticket.objects.filter(bus__company=company).select_related("bus", "route")[:10],
            open_complaints=company.complaints.filter(status="open").count(),
        )
    return render(request, "operators/dashboard.html", context)


# ---- generic company-scoped CRUD -------------------------------------------------------------
class ScopedMixin:
    model = None
    form_class = None
    title = ""
    list_url = ""
    columns = []
    create_url = ""
    edit_url = ""
    delete_url = ""

    def get_queryset(self):
        return self.model.objects.filter(company=self.request.company)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(title=self.title, columns=self.columns, create_url=self.create_url, edit_url=self.edit_url,
                   delete_url=self.delete_url, list_url=self.list_url)
        return ctx

    def get_success_url(self):
        return reverse_lazy(self.list_url)


class ScopedFormMixin(ScopedMixin):
    template_name = "operators/object_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["company"] = self.request.company
        return kwargs

    def form_valid(self, form):
        form.instance.company = self.request.company
        response = super().form_valid(form)
        messages.success(self.request, "Saved.")
        return response


class ScopedList(ScopedMixin, ListView):
    template_name = "operators/object_list.html"


class ScopedCreate(ScopedFormMixin, CreateView):
    pass


class ScopedUpdate(ScopedFormMixin, UpdateView):
    pass


class ScopedDelete(ScopedMixin, DeleteView):
    template_name = "operators/confirm_delete.html"
    form_class = Form

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, "This record is in use (for example by tickets or routes) and cannot be deleted. Deactivate it instead.")
            return redirect(self.list_url)
        messages.success(self.request, "Deleted.")
        return response


def _crud(model, form, key, title, columns):
    """Build list/create/edit/delete views for one model."""
    names = {k: f"operators:{key}_{k}" for k in ("list", "create", "edit", "delete")}
    common = dict(model=model, title=title, list_url=names["list"], create_url=names["create"],
                  edit_url=names["edit"], delete_url=names["delete"], columns=columns)
    return {
        "list": approved_operator_required(type(f"{key}List", (ScopedList,), common).as_view()),
        "create": approved_operator_required(type(f"{key}Create", (ScopedCreate,), {**common, "form_class": form}).as_view()),
        "edit": approved_operator_required(type(f"{key}Edit", (ScopedUpdate,), {**common, "form_class": form}).as_view()),
        "delete": approved_operator_required(type(f"{key}Delete", (ScopedDelete,), common).as_view()),
    }


stops = _crud(Stop, StopForm, "stop", "Stops", [("Name", "name"), ("Latitude", "latitude"), ("Longitude", "longitude")])
routes = _crud(Route, RouteForm, "route", "Routes", [("Name", "name"), ("Code", "code"), ("Published", "is_published")])
buses = _crud(Bus, BusForm, "bus", "Buses", [("Bus ID", "bus_id"), ("Plate", "plate_number"), ("Route", "route"), ("Driver", "driver"), ("Active", "is_active")])
plans = _crud(PassPlan, PassPlanForm, "plan", "Route pass plans", [("Plan", "name"), ("Route", "route"), ("Trips", "token_count"), ("Price (BDT)", "price"), ("Active", "is_active")])


# ---- routes: ordered stops and fare rule ----------------------------------------------------
@approved_operator_required
def route_stops(request, pk):
    route = get_object_or_404(Route, pk=pk, company=request.company)
    stop_form = RouteStopForm(route=route, prefix="stop")
    try:
        fare = route.fare_rule
    except FareRule.DoesNotExist:
        fare = None
    fare_form = FareRuleForm(instance=fare, prefix="fare")
    if request.method == "POST":
        if "add_stop" in request.POST:
            stop_form = RouteStopForm(request.POST, route=route, prefix="stop")
            if stop_form.is_valid():
                rs = stop_form.save(commit=False)
                rs.route = route
                rs.save()
                messages.success(request, "Stop added to route.")
                return redirect("operators:route_stops", pk=route.pk)
        elif "save_fare" in request.POST:
            fare_form = FareRuleForm(request.POST, instance=fare, prefix="fare")
            if fare_form.is_valid():
                rule = fare_form.save(commit=False)
                rule.route = route
                rule.save()
                messages.success(request, "Fare rule saved.")
                return redirect("operators:route_stops", pk=route.pk)
    return render(
        request,
        "operators/route_stops.html",
        {"route": route, "route_stops": route.route_stops.select_related("stop"), "stop_form": stop_form,
         "fare_form": fare_form, "problems": route.publish_problems()},
    )


@approved_operator_required
@require_POST
def route_stop_remove(request, pk, rs_id):
    route = get_object_or_404(Route, pk=pk, company=request.company)
    get_object_or_404(RouteStop, pk=rs_id, route=route).delete()
    messages.success(request, "Stop removed from route.")
    return redirect("operators:route_stops", pk=route.pk)


# ---- buses: QR, crowd -------------------------------------------------------------------------
@approved_operator_required
def bus_qr(request, pk):
    bus = get_object_or_404(Bus, pk=pk, company=request.company)
    if request.method == "POST":
        bus.rotate_qr()
        audit(request.user, "bus.qr_rotate", bus)
        messages.success(request, "New QR code generated. Old printed codes no longer work.")
        return redirect("operators:bus_qr", pk=bus.pk)
    url = f"{settings.SITE_BASE_URL}/tickets/board/{bus.qr_token}/"
    return render(request, "operators/bus_qr.html", {"bus": bus, "qr": qr_svg(url)})


@approved_operator_required
@require_POST
def bus_crowd(request, pk):
    bus = get_object_or_404(Bus, pk=pk, company=request.company)
    try:
        set_crowd(bus, request.POST.get("level", ""), request.user)
        messages.success(request, "Crowd level updated.")
    except ValueError:
        messages.error(request, "Invalid crowd level.")
    return redirect("operators:dashboard")


# ---- drivers / conductors --------------------------------------------------------------------
@approved_operator_required
def drivers(request):
    items = User.objects.filter(role=User.Role.DRIVER, company=request.company)
    return render(request, "operators/drivers.html", {"items": items})


@approved_operator_required
def driver_create(request):
    form = DriverForm(request.POST or None, company=request.company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Driver account created. Assign the driver to a bus on the Buses page.")
        return redirect("operators:drivers")
    return render(request, "operators/object_form.html", {"form": form, "title": "New driver / conductor", "list_url": "operators:drivers"})


@approved_operator_required
@require_POST
def driver_toggle(request, pk):
    driver = get_object_or_404(User, pk=pk, role=User.Role.DRIVER, company=request.company)
    driver.is_active = not driver.is_active
    driver.save(update_fields=["is_active"])
    messages.success(request, "Driver account updated.")
    return redirect("operators:drivers")


# ---- tickets ----------------------------------------------------------------------------------
@approved_operator_required
def tickets(request):
    items = Ticket.objects.filter(bus__company=request.company).select_related(
        "bus", "route", "boarding_stop", "destination_stop", "ledger_entry", "user"
    )[:200]
    return render(request, "operators/tickets.html", {"items": items})
