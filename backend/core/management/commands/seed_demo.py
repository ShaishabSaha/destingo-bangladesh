"""Create demo accounts, companies, routes, buses and wallet money so every screen can be tried.

Safe to run more than once. Demo GPS fixes are only created with --with-locations.
"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from operators.models import BusCompany
from passes.models import PassPlan
from passes.services import purchase_pass
from payments import services as wallet
from payments.models import LedgerEntry
from tickets.models import Ticket
from tickets.services import issue_ticket
from tracking.models import LocationUpdate
from transport.models import Bus, CrowdStatus, FareRule, Route, RouteStop, Stop

User = get_user_model()
PASSWORD = "Demo@12345"

STOPS = {
    "Mirpur 10": (23.8069, 90.3687),
    "Kazipara": (23.7975, 90.3730),
    "Shewrapara": (23.7905, 90.3756),
    "Agargaon": (23.7778, 90.3800),
    "Farmgate": (23.7561, 90.3872),
    "Shahbag": (23.7389, 90.3955),
    "Gulistan": (23.7298, 90.4120),
    "Motijheel": (23.7330, 90.4172),
    "Uttara Azampur": (23.8680, 90.4000),
    "Airport": (23.8513, 90.4087),
    "Khilkhet": (23.8296, 90.4204),
    "Kuril": (23.8193, 90.4210),
    "Banani": (23.7937, 90.4066),
    "Mohakhali": (23.7780, 90.4050),
    "Moghbazar": (23.7490, 90.4030),
    "Malibagh": (23.7480, 90.4130),
    "Gabtoli": (23.7788, 90.3440),
    "Technical": (23.7826, 90.3532),
    "Asad Gate": (23.7614, 90.3710),
    "Karwan Bazar": (23.7512, 90.3935),
    "Press Club": (23.7312, 90.4098),
}

COMPANIES = [
    {
        "owner": ("greenline_owner", "Rafiq", "Ahmed", "01711000001"),
        "name": "Green Line Paribahan",
        "license": "DHK-BUS-2019-0412",
        "phone": "01711000001",
        "address": "House 12, Road 5, Mirpur 10, Dhaka",
        "status": "approved",
        "routes": [
            ("Mirpur 10 - Motijheel", "GL-1", ["Mirpur 10", "Kazipara", "Shewrapara", "Agargaon", "Farmgate", "Shahbag", "Gulistan", "Motijheel"], ("20", "4", "20")),
            ("Uttara - Gulistan", "GL-2", ["Uttara Azampur", "Airport", "Khilkhet", "Kuril", "Banani", "Mohakhali", "Moghbazar", "Malibagh", "Gulistan"], ("25", "4", "25")),
        ],
        "drivers": [("gl_driver1", "Karim", "Mia", "01811000001"), ("gl_driver2", "Jamal", "Uddin", "01811000002"), ("gl_driver3", "Sohel", "Rana", "01811000003")],
        "buses": [("DHAKA-METRO-BA-11-2201", "GL-1", 0), ("DHAKA-METRO-BA-11-2202", "GL-1", 1), ("DHAKA-METRO-BA-11-2203", "GL-2", 2), ("DHAKA-METRO-BA-11-2204", "GL-2", None)],
    },
    {
        "owner": ("bihanga_owner", "Nasrin", "Sultana", "01711000002"),
        "name": "Bihanga Transport",
        "license": "DHK-BUS-2017-0188",
        "phone": "01711000002",
        "address": "Plot 7, Gabtoli Bus Terminal, Dhaka",
        "status": "approved",
        "routes": [
            ("Gabtoli - Press Club", "BH-7", ["Gabtoli", "Technical", "Agargaon", "Asad Gate", "Farmgate", "Karwan Bazar", "Shahbag", "Press Club"], ("15", "5", "20")),
        ],
        "drivers": [("bh_driver1", "Abdul", "Malek", "01811000004"), ("bh_driver2", "Shamim", "Hossain", "01811000005")],
        "buses": [("DHAKA-METRO-HA-64-3301", "BH-7", 0), ("DHAKA-METRO-HA-64-3302", "BH-7", 1)],
    },
    {
        "owner": ("sky_owner", "Tanvir", "Hasan", "01711000003"),
        "name": "Skyline Express",
        "license": "DHK-BUS-2024-0931",
        "phone": "01711000003",
        "address": "Level 3, Uttara Sector 7, Dhaka",
        "status": "pending",
        "routes": [],
        "drivers": [],
        "buses": [],
    },
]

PASSENGERS = [
    ("passenger1", "Shaila", "Akter", "01911000001", "1500"),
    ("passenger2", "Imran", "Hossain", "01911000002", "600"),
    ("passenger3", "Mitu", "Rahman", "01911000003", "0"),
]


class Command(BaseCommand):
    help = "Seed demo users, companies, routes, buses, wallet balances, passes and tickets."

    def add_arguments(self, parser):
        parser.add_argument("--with-locations", action="store_true", help="Also create demo GPS fixes for assigned buses (labelled demo only; real use needs a driver phone).")

    @transaction.atomic
    def handle(self, *args, **options):
        admin = self._admin()
        stops_by_company = {}
        buses = []
        for spec in COMPANIES:
            company = self._company(spec, admin)
            drivers = [self._user(u, User.Role.DRIVER, company=company) for u in spec["drivers"]]
            stops = {}
            for rspec in spec["routes"]:
                for name in rspec[2]:
                    if name not in stops:
                        lat, lng = STOPS[name]
                        stops[name], _ = Stop.objects.get_or_create(company=company, name=name, defaults={"latitude": lat, "longitude": lng})
            routes = {}
            for name, code, stop_names, (base, per_stop, minimum) in spec["routes"]:
                route, _ = Route.objects.get_or_create(company=company, code=code, defaults={"name": name})
                if not route.route_stops.exists():
                    for i, sn in enumerate(stop_names, start=1):
                        RouteStop.objects.create(route=route, stop=stops[sn], order=i)
                FareRule.objects.get_or_create(route=route, defaults={"base_fare": Decimal(base), "per_stop_fare": Decimal(per_stop), "minimum_fare": Decimal(minimum)})
                if company.is_approved and not route.is_published:
                    route.is_published = True
                    route.save(update_fields=["is_published"])
                routes[code] = route
                PassPlan.objects.get_or_create(company=company, route=route, name="10-trip pass", defaults={"token_count": 10, "price": Decimal("180"), "validity_days": 30})
                PassPlan.objects.get_or_create(company=company, route=route, name="30-trip pass", defaults={"token_count": 30, "price": Decimal("480"), "validity_days": 60})
            for plate, code, di in spec["buses"]:
                bus, created = Bus.objects.get_or_create(company=company, plate_number=plate, defaults={"route": routes[code], "capacity": 45})
                if created and di is not None:
                    bus.driver = drivers[di]
                    bus.save(update_fields=["driver"])
                if not bus.crowd_reports.exists():
                    level = [CrowdStatus.Level.LESS, CrowdStatus.Level.MODERATE, CrowdStatus.Level.CROWDED][len(buses) % 3]
                    CrowdStatus.objects.create(bus=bus, level=level, reported_by=bus.driver)
                buses.append(bus)

        passengers = [self._passenger(p) for p in PASSENGERS]
        self._demo_activity(passengers, buses)
        if options["with_locations"]:
            self._locations(buses)
        self._print(buses, options["with_locations"])

    def _admin(self):
        user, created = User.objects.get_or_create(username="admin", defaults={"email": "admin@destingo.test", "is_staff": True, "is_superuser": True, "first_name": "Demo", "last_name": "Admin"})
        if created:
            user.set_password(PASSWORD)
            user.save()
        return user

    def _user(self, spec, role, company=None):
        username, first, last, phone = spec
        user, created = User.objects.get_or_create(username=username, defaults={"first_name": first, "last_name": last, "phone": phone, "role": role, "email": f"{username}@destingo.test"})
        if created:
            user.set_password(PASSWORD)
        if company is not None and user.company_id != company.id:
            user.company = company
        user.save()
        return user

    def _company(self, spec, admin):
        owner = self._user(spec["owner"], User.Role.OPERATOR)
        company, created = BusCompany.objects.get_or_create(
            owner=owner,
            defaults={"name": spec["name"], "license_number": spec["license"], "phone": spec["phone"], "address": spec["address"]},
        )
        if created and spec["status"] == "approved":
            company.status = BusCompany.Status.APPROVED
            company.reviewed_by = admin
            company.reviewed_at = timezone.now()
            company.save()
        return company

    def _passenger(self, spec):
        username, first, last, phone, money = spec
        user = self._user((username, first, last, phone), User.Role.PASSENGER)
        w = wallet.get_wallet(user)
        ref = f"demo-topup:{username}"
        if Decimal(money) > 0 and not LedgerEntry.objects.filter(reference=ref).exists():
            wallet.credit(w, Decimal(money), LedgerEntry.Reason.TOPUP, ref, note="Demo balance")
        return user

    def _demo_activity(self, passengers, buses):
        first = passengers[0]
        gl_bus = next((b for b in buses if b.route and b.route.code == "GL-1" and b.driver_id), None)
        if gl_bus is None:
            return
        stops = list(gl_bus.route.route_stops.select_related("stop"))
        if len(stops) >= 5 and not Ticket.objects.filter(user=first).exists():
            issue_ticket(first, gl_bus, stops[0].stop_id, stops[4].stop_id, 2, Ticket.Method.WALLET, uuid.uuid5(uuid.NAMESPACE_DNS, f"demo-ticket-{first.pk}"))
        plan = PassPlan.objects.filter(route=gl_bus.route, token_count=10).first()
        if plan and not first.route_passes.exists():
            purchase_pass(first, plan, uuid.uuid5(uuid.NAMESPACE_DNS, f"demo-pass-{first.pk}"))

    def _locations(self, buses):
        now = timezone.now()
        for bus in buses:
            if not bus.driver_id or not bus.route_id:
                continue
            stops = list(bus.route.route_stops.select_related("stop"))
            idx = (bus.pk % max(len(stops) - 2, 1)) + 1
            a, b = stops[idx].stop, stops[min(idx + 1, len(stops) - 1)].stop
            LocationUpdate.objects.create(
                bus=bus, driver=bus.driver, accuracy_m=15,
                latitude=(a.latitude + b.latitude) / 2, longitude=(a.longitude + b.longitude) / 2,
                recorded_at=now - timedelta(seconds=5),
            )

    def _print(self, buses, located):
        out = self.stdout.write
        out(self.style.SUCCESS("Demo data ready. Every account uses the password: " + PASSWORD))
        out("")
        out("  admin (superuser)  admin            -> /admin/ and /reports/admin/")
        out("  operators          greenline_owner, bihanga_owner (approved); sky_owner (pending, approve it in /admin/)")
        out("  drivers            gl_driver1..3 (Green Line), bh_driver1..2 (Bihanga)")
        out("  passengers         passenger1 (৳ wallet + ticket + pass), passenger2 (৳600), passenger3 (empty wallet)")
        out("")
        out("  Buses (boarding code, for the 'enter code' screen):")
        for b in buses:
            out(f"    {b.bus_id}  {b.plate_number}  route {b.route.code if b.route else '-'}  driver {b.driver.username if b.driver else '-'}  code {b.boarding_code}")
        out("")
        if located:
            out("  Demo GPS fixes were created (they go stale after 60 s; rerun the command to refresh).")
        else:
            out("  No GPS fixes created. Log in as a driver and tap 'Start sharing', or rerun with --with-locations.")
