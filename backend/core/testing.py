"""Test helpers that build real database records (no mocks of business logic)."""
from decimal import Decimal

from accounts.models import User
from operators.models import BusCompany
from payments import services as wallet
from payments.models import LedgerEntry
from transport.models import Bus, FareRule, Route, RouteStop, Stop

PW = "S3cure-pass-123"


def make_company(name="Alpha", username="op_alpha", status="approved", with_route=True):
    owner = User.objects.create_user(username, password=PW, role="operator", phone="01711111111", email=f"{username}@x.test")
    company = BusCompany.objects.create(
        owner=owner, name=name, license_number="L-1", phone="01711111111", address="Dhaka", status=status
    )
    data = {"owner": owner, "company": company}
    if with_route:
        stops = [
            Stop.objects.create(company=company, name=n, latitude=lat, longitude=lng)
            for n, lat, lng in [("Gabtoli", 23.78, 90.34), ("Mirpur 10", 23.807, 90.368), ("Farmgate", 23.757, 90.389), ("Motijheel", 23.733, 90.417)]
        ]
        route = Route.objects.create(company=company, name="Gabtoli-Motijheel", code="G1", is_published=True)
        for i, s in enumerate(stops, start=1):
            RouteStop.objects.create(route=route, stop=s, order=i)
        FareRule.objects.create(route=route, base_fare=Decimal("10"), per_stop_fare=Decimal("5"), minimum_fare=Decimal("15"))
        driver = User.objects.create_user(f"drv_{username}", password=PW, role="driver", company=company, phone="01722222222")
        bus = Bus.objects.create(company=company, plate_number=f"DHA-{username[-3:].upper()}", route=route, driver=driver)
        data.update(stops=stops, route=route, driver=driver, bus=bus)
    return data


def make_passenger(username="pax", balance=0):
    user = User.objects.create_user(username, password=PW, role="passenger", phone="01733333333")
    if balance:
        fund(user, balance)
    return user


def fund(user, amount, ref=None):
    w = wallet.get_wallet(user)
    return wallet.credit(w, Decimal(str(amount)), LedgerEntry.Reason.ADMIN, ref or f"test-fund:{user.pk}:{amount}:{LedgerEntry.objects.count()}", note="test funding")
