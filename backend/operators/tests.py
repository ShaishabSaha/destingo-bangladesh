import uuid
from decimal import Decimal

from django.contrib.admin.sites import site as admin_site
from django.test import RequestFactory, TestCase

from accounts.models import User
from core.models import AuditLog, Notification
from core.testing import PW, fund, make_company, make_passenger
from feedback.models import Complaint
from operators.admin import BusCompanyAdmin
from operators.models import BusCompany
from passes.models import PassPlan
from tickets.services import issue_ticket
from transport.models import Bus, Route, Stop


class RegistrationApprovalTests(TestCase):
    def test_operator_registers_as_pending_and_is_blocked_until_approved(self):
        r = self.client.post("/accounts/register/operator/", {
            "username": "newop", "first_name": "N", "last_name": "O", "email": "n@x.test", "phone": "01711111111",
            "password1": PW, "password2": PW, "company_name": "Gamma Paribahan", "license_number": "TL-9",
            "company_phone": "01811111111", "address": "Dhaka"})
        self.assertEqual(r.status_code, 302)
        company = BusCompany.objects.get(name="Gamma Paribahan")
        self.assertEqual(company.status, "pending")
        self.assertFalse(company.is_approved)
        page = self.client.get("/operators/")
        self.assertContains(page, "Pending approval")
        # management pages are blocked while pending
        self.assertRedirects(self.client.get("/operators/routes/"), "/operators/")
        self.assertRedirects(self.client.get("/operators/buses/new/"), "/operators/")

    def test_admin_approval_action_updates_status_audits_and_notifies(self):
        w = make_company("Pend", "op_pend", status="pending", with_route=False)
        admin = User.objects.create_superuser("root", "r@x.test", PW)
        request = RequestFactory().post("/")
        request.user = admin
        request.session = {}
        from django.contrib.messages.storage.fallback import FallbackStorage

        request._messages = FallbackStorage(request)
        ma = BusCompanyAdmin(BusCompany, admin_site)
        ma.approve(request, BusCompany.objects.filter(pk=w["company"].pk))
        w["company"].refresh_from_db()
        self.assertEqual(w["company"].status, "approved")
        self.assertEqual(w["company"].reviewed_by, admin)
        self.assertTrue(AuditLog.objects.filter(action="company.approved").exists())
        self.assertTrue(Notification.objects.filter(user=w["owner"], kind="company").exists())
        ma.reject(request, BusCompany.objects.filter(pk=w["company"].pk))
        w["company"].refresh_from_db()
        self.assertEqual(w["company"].status, "rejected")
        self.assertTrue(w["company"].rejection_reason)

    def test_pending_company_cannot_publish_route(self):
        w = make_company("Pend", "op_pend", status="pending", with_route=False)
        route = Route.objects.create(company=w["company"], name="X", code="X1")
        self.assertIn("Company is not approved.", route.publish_problems())


class OwnershipTests(TestCase):
    def setUp(self):
        self.a = make_company("Alpha", "op_alpha")
        self.b = make_company("Beta", "op_beta")
        self.client.force_login(self.b["owner"])

    def test_cannot_edit_or_delete_other_companys_records(self):
        stop = self.a["stops"][0]
        self.assertEqual(self.client.get(f"/operators/stops/{stop.pk}/edit/").status_code, 404)
        self.assertEqual(self.client.post(f"/operators/stops/{stop.pk}/delete/").status_code, 404)
        self.assertEqual(self.client.get(f"/operators/buses/{self.a['bus'].pk}/edit/").status_code, 404)
        self.assertEqual(self.client.get(f"/operators/buses/{self.a['bus'].pk}/qr/").status_code, 404)
        self.assertEqual(self.client.post(f"/operators/buses/{self.a['bus'].pk}/qr/").status_code, 404)
        self.assertEqual(self.client.get(f"/operators/routes/{self.a['route'].pk}/stops/").status_code, 404)
        self.assertEqual(self.client.post(f"/operators/buses/{self.a['bus'].pk}/crowd/", {"level": "less"}).status_code, 404)
        self.assertTrue(Stop.objects.filter(pk=stop.pk).exists())

    def test_lists_only_show_own_records(self):
        page = self.client.get("/operators/buses/")
        self.assertContains(page, self.b["bus"].bus_id)
        self.assertNotContains(page, self.a["bus"].bus_id)

    def test_created_objects_belong_to_own_company_even_if_company_posted(self):
        r = self.client.post("/operators/stops/new/", {"name": "New Stop", "latitude": "23.7", "longitude": "90.4", "company": self.a["company"].pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Stop.objects.get(name="New Stop").company, self.b["company"])

    def test_cannot_use_other_companys_route_or_driver_for_bus(self):
        r = self.client.post("/operators/buses/new/", {"plate_number": "DHA-9", "route": self.a["route"].pk, "capacity": 40, "is_active": "on"})
        self.assertEqual(r.status_code, 200)  # form error: invalid choice
        self.assertFalse(Bus.objects.filter(plate_number="DHA-9").exists())
        r = self.client.post("/operators/buses/new/", {"plate_number": "DHA-8", "driver": self.a["driver"].pk, "capacity": 40, "is_active": "on"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Bus.objects.filter(plate_number="DHA-8").exists())

    def test_bus_gets_unique_generated_id(self):
        r = self.client.post("/operators/buses/new/", {"plate_number": "DHA-77", "capacity": 30, "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        bus = Bus.objects.get(plate_number="DHA-77")
        self.assertTrue(bus.bus_id.startswith("DG-"))
        self.assertNotEqual(bus.bus_id, self.a["bus"].bus_id)

    def test_cannot_publish_route_without_stops_and_fare(self):
        route = Route.objects.create(company=self.b["company"], name="Empty", code="E1")
        r = self.client.post(f"/operators/routes/{route.pk}/edit/", {"name": "Empty", "code": "E1", "is_published": "on"})
        self.assertEqual(r.status_code, 200)
        route.refresh_from_db()
        self.assertFalse(route.is_published)

    def test_pass_plan_route_must_be_own(self):
        r = self.client.post("/operators/plans/new/", {"route": self.a["route"].pk, "name": "P", "token_count": 5, "price": "50", "validity_days": 10, "is_active": "on"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(PassPlan.objects.count(), 0)

    def test_operator_tickets_and_reports_are_company_scoped(self):
        pax = make_passenger(balance=100)
        issue_ticket(pax, self.a["bus"], self.a["stops"][0].pk, self.a["stops"][1].pk, 1, "wallet", uuid.uuid4())
        issue_ticket(pax, self.b["bus"], self.b["stops"][0].pk, self.b["stops"][3].pk, 1, "wallet", uuid.uuid4())
        page = self.client.get("/operators/tickets/")
        self.assertContains(page, self.b["bus"].bus_id)
        self.assertNotContains(page, self.a["bus"].bus_id)
        report = self.client.get("/reports/operator/")
        self.assertContains(report, "25.00")
        self.assertNotContains(report, "Tickets: <b>2</b>")

    def test_driver_management_scoped_and_driver_role_enforced(self):
        r = self.client.post("/operators/drivers/new/", {"username": "newdrv", "first_name": "D", "phone": "01755555555", "password1": PW, "password2": PW})
        self.assertEqual(r.status_code, 302)
        drv = User.objects.get(username="newdrv")
        self.assertEqual((drv.role, drv.company), ("driver", self.b["company"]))
        self.assertEqual(self.client.post(f"/operators/drivers/{self.a['driver'].pk}/toggle/").status_code, 404)


class ComplaintTests(TestCase):
    def setUp(self):
        self.a = make_company("Alpha", "op_alpha")
        self.b = make_company("Beta", "op_beta")
        self.pax = make_passenger()
        self.c = Complaint.objects.create(user=self.pax, company=self.a["company"], subject="Late bus", message="Very late")

    def test_passenger_submits_complaint(self):
        self.client.force_login(self.pax)
        r = self.client.post("/feedback/new/", {"kind": "complaint", "company": self.a["company"].pk, "subject": "Dirty", "message": "Seats dirty"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Complaint.objects.filter(user=self.pax).count(), 2)

    def test_only_owning_company_sees_and_updates(self):
        self.client.force_login(self.b["owner"])
        self.assertNotContains(self.client.get("/feedback/company/"), "Late bus")
        self.assertEqual(self.client.post(f"/feedback/company/{self.c.pk}/", {"status": "resolved", "response": "x"}).status_code, 404)
        self.client.force_login(self.a["owner"])
        self.assertContains(self.client.get("/feedback/company/"), "Late bus")
        r = self.client.post(f"/feedback/company/{self.c.pk}/", {"status": "resolved", "response": "Sorry, fixed."})
        self.assertEqual(r.status_code, 302)
        self.c.refresh_from_db()
        self.assertEqual((self.c.status, self.c.response, self.c.responded_by), ("resolved", "Sorry, fixed.", self.a["owner"]))
        self.assertTrue(Notification.objects.filter(user=self.pax, kind="complaint").exists())

    def test_passenger_sees_only_own_complaints(self):
        self.client.force_login(make_passenger("other"))
        self.assertNotContains(self.client.get("/feedback/mine/"), "Late bus")


class RolePermissionTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.pax = make_passenger(balance=50)
        self.admin = User.objects.create_superuser("root", "r@x.test", PW)

    def test_anonymous_redirected_to_login(self):
        for url in ["/payments/wallet/", "/tickets/history/", "/operators/", "/passes/mine/", "/feedback/new/", "/accounts/dashboard/", "/tracking/driver/", "/reports/admin/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/accounts/login/", r["Location"], url)

    def test_passenger_blocked_from_operator_driver_admin_areas(self):
        self.client.force_login(self.pax)
        for url in ["/operators/", "/operators/buses/", "/tracking/driver/", "/reports/admin/", "/reports/operator/", "/tickets/verify/", "/feedback/company/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_operator_blocked_from_passenger_areas(self):
        self.client.force_login(self.w["owner"])
        for url in ["/tickets/history/", "/tickets/scan/", "/passes/", "/reports/admin/", "/feedback/new/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_admin_report_only_for_admin(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/reports/admin/").status_code, 200)

    def test_suspended_user_cannot_log_in(self):
        self.pax.is_active = False
        self.pax.save()
        self.assertFalse(self.client.login(username="pax", password=PW))

    def test_login_rate_limited(self):
        from django.core.cache import cache

        cache.clear()
        for _ in range(10):
            self.client.post("/accounts/login/", {"username": "pax", "password": "wrong"})
        self.assertEqual(self.client.post("/accounts/login/", {"username": "pax", "password": "wrong"}).status_code, 429)
        cache.clear()

    def test_superuser_gets_admin_role(self):
        self.assertEqual(self.admin.role, "admin")


class PageRenderTests(TestCase):
    """Every main page renders for the right role (catches template errors)."""

    def setUp(self):
        self.w = make_company()
        self.pax = make_passenger(balance=300)
        self.s = self.w["stops"]
        self.ticket, _ = issue_ticket(self.pax, self.w["bus"], self.s[0].pk, self.s[2].pk, 1, "wallet", uuid.uuid4())
        self.plan = PassPlan.objects.create(company=self.w["company"], route=self.w["route"], name="5", token_count=5, price=Decimal("50"))

    def ok(self, user, urls):
        self.client.force_login(user)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_public_pages(self):
        for url in ["/", "/accounts/login/", "/accounts/register/", "/accounts/register/operator/", "/search/", "/search/?origin=Gabtoli&destination=Motijheel"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get("/search/?origin=Gabtoli&destination=Motijheel"), "Gabtoli-Motijheel")
        self.assertContains(self.client.get("/search/?origin=Nowhere&destination=Else"), "No published routes match")

    def test_passenger_pages(self):
        self.ok(self.pax, ["/accounts/dashboard/", "/accounts/profile/", "/payments/wallet/", "/passes/", "/passes/mine/", "/tickets/scan/",
                           f"/tickets/board/{self.w['bus'].qr_token}/", f"/tickets/t/{self.ticket.reference}/", "/tickets/history/",
                           f"/payments/receipt/{self.ticket.ledger_entry.reference}/", "/feedback/new/", "/feedback/mine/", "/notifications/",
                           f"/tracking/bus/{self.w['bus'].bus_id}/?stop={self.s[0].pk}"])

    def test_operator_pages(self):
        route = self.w["route"]
        self.ok(self.w["owner"], ["/operators/", "/operators/stops/", "/operators/stops/new/", "/operators/routes/", "/operators/routes/new/",
                                  f"/operators/routes/{route.pk}/stops/", f"/operators/routes/{route.pk}/edit/", "/operators/buses/", "/operators/buses/new/",
                                  f"/operators/buses/{self.w['bus'].pk}/qr/", f"/operators/buses/{self.w['bus'].pk}/edit/", f"/operators/stops/{self.s[0].pk}/delete/",
                                  "/operators/drivers/", "/operators/drivers/new/", "/operators/plans/", "/operators/plans/new/", "/operators/tickets/",
                                  "/feedback/company/", "/reports/operator/", "/tickets/verify/", f"/tickets/verify/{self.ticket.reference}/"])

    def test_driver_pages(self):
        self.ok(self.w["driver"], ["/tracking/driver/", "/tickets/verify/", "/notifications/"])

    def test_admin_pages(self):
        admin = User.objects.create_superuser("root", "r@x.test", PW)
        self.ok(admin, ["/reports/admin/", "/admin/", "/admin/operators/buscompany/", "/admin/payments/wallet/", "/admin/payments/ledgerentry/",
                        "/admin/tickets/ticket/", "/admin/core/auditlog/", "/admin/feedback/complaint/", "/admin/transport/route/",
                        f"/admin/payments/wallet/{self.pax.wallet.pk}/adjust/"])

    def test_route_stop_management_flow(self):
        self.client.force_login(self.w["owner"])
        route = self.w["route"]
        extra = Stop.objects.create(company=self.w["company"], name="Extra")
        r = self.client.post(f"/operators/routes/{route.pk}/stops/", {"add_stop": "1", "stop-stop": extra.pk, "stop-order": 1})
        self.assertEqual(r.status_code, 200)  # position 1 taken -> form error, nothing changes
        self.assertEqual(route.route_stops.count(), 4)
        r = self.client.post(f"/operators/routes/{route.pk}/stops/", {"add_stop": "1", "stop-stop": extra.pk, "stop-order": 5})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(route.route_stops.count(), 5)
        r = self.client.post(f"/operators/routes/{route.pk}/stops/", {"save_fare": "1", "fare-base_fare": "12", "fare-per_stop_fare": "4", "fare-minimum_fare": "15"})
        self.assertEqual(r.status_code, 302)
        route.fare_rule.refresh_from_db()
        self.assertEqual(route.fare_rule.base_fare, Decimal("12"))
