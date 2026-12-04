import uuid
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from core.models import Notification
from core.testing import fund, make_company, make_passenger
from payments.services import get_balance
from tickets.models import Ticket
from tickets.services import TicketError, bus_for_boarding, issue_ticket, redeem_ticket


class IssueTicketTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.user = make_passenger(balance=100)
        self.s = self.w["stops"]
        self.bus = self.w["bus"]

    def issue(self, key=None, b=0, d=3, pax=1, method="wallet", pass_id=None):
        return issue_ticket(self.user, self.bus, self.s[b].pk, self.s[d].pk, pax, method, key or uuid.uuid4(), pass_id)

    def test_wallet_ticket_debits_exact_fare(self):
        ticket, created = self.issue(pax=2)  # 3 hops: 25 x 2
        self.assertTrue(created)
        self.assertEqual(ticket.fare_total, Decimal("50.00"))
        self.assertEqual(get_balance(self.user), Decimal("50"))
        self.assertEqual(ticket.ledger_entry.amount, Decimal("50.00"))
        self.assertTrue(ticket.reference.startswith("TKT-"))
        self.assertTrue(Notification.objects.filter(user=self.user, kind="ticket").exists())

    def test_duplicate_submission_returns_same_ticket_and_charges_once(self):
        key = uuid.uuid4()
        t1, c1 = self.issue(key=key)
        t2, c2 = self.issue(key=key)
        self.assertEqual(t1.pk, t2.pk)
        self.assertTrue(c1)
        self.assertFalse(c2)
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(get_balance(self.user), Decimal("75"))

    def test_insufficient_balance_creates_nothing(self):
        poor = make_passenger("poor", balance=5)
        with self.assertRaises(TicketError):
            issue_ticket(poor, self.bus, self.s[0].pk, self.s[3].pk, 1, "wallet", uuid.uuid4())
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertEqual(get_balance(poor), Decimal("5"))

    def test_boarding_must_precede_destination(self):
        with self.assertRaises(TicketError):
            self.issue(b=3, d=1)
        self.assertEqual(Ticket.objects.count(), 0)

    def test_stop_from_other_route_rejected(self):
        other = make_company("Beta", "op_beta")
        with self.assertRaises(TicketError):
            issue_ticket(self.user, self.bus, other["stops"][0].pk, self.s[3].pk, 1, "wallet", uuid.uuid4())

    def test_inactive_or_unapproved_bus_rejected(self):
        self.bus.is_active = False
        self.bus.save()
        with self.assertRaises(TicketError):
            self.issue()
        self.bus.is_active = True
        self.bus.save()
        self.w["company"].status = "suspended"
        self.w["company"].save()
        with self.assertRaises(TicketError):
            self.issue()

    def test_unknown_method_rejected(self):
        with self.assertRaises(TicketError):
            self.issue(method="cash")
        self.assertEqual(Ticket.objects.count(), 0)


class BoardingViewTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.user = make_passenger(balance=200)
        self.client.force_login(self.user)
        self.bus = self.w["bus"]
        self.s = self.w["stops"]

    def test_fare_is_server_side_even_if_client_sends_one(self):
        r = self.client.post(
            f"/tickets/board/{self.bus.qr_token}/",
            {"idempotency_key": str(uuid.uuid4()), "boarding_stop": self.s[0].pk, "destination_stop": self.s[3].pk,
             "passengers": 1, "method": "wallet", "fare": "1", "fare_total": "1"},
        )
        self.assertEqual(r.status_code, 302)
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.fare_total, Decimal("25.00"))
        self.assertEqual(get_balance(self.user), Decimal("175"))

    def test_rotated_qr_is_invalid(self):
        old = self.bus.qr_token
        self.bus.rotate_qr()
        self.bus.refresh_from_db()
        self.assertIsNone(bus_for_boarding(old))
        self.assertEqual(bus_for_boarding(self.bus.qr_token).pk, self.bus.pk)

    def test_manual_code_works_and_junk_does_not(self):
        self.assertEqual(bus_for_boarding(self.bus.boarding_code.lower()).pk, self.bus.pk)
        self.assertIsNone(bus_for_boarding("nonsense"))
        self.assertIsNone(bus_for_boarding(""))

    def test_board_requires_passenger_login(self):
        self.client.logout()
        r = self.client.get(f"/tickets/board/{self.bus.qr_token}/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])

    def test_invalid_code_redirects_with_error(self):
        r = self.client.get("/tickets/board/not-a-real-code/")
        self.assertRedirects(r, "/tickets/scan/")


class TicketPrivacyAndVerificationTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.s = self.w["stops"]
        self.owner = make_passenger("owner", balance=100)
        self.ticket, _ = issue_ticket(self.owner, self.w["bus"], self.s[0].pk, self.s[1].pk, 1, "wallet", uuid.uuid4())

    def test_other_passenger_cannot_view_ticket(self):
        self.client.force_login(make_passenger("nosy"))
        self.assertEqual(self.client.get(f"/tickets/t/{self.ticket.reference}/").status_code, 404)

    def test_owner_sees_ticket_and_history(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(f"/tickets/t/{self.ticket.reference}/"), self.ticket.reference)
        self.assertContains(self.client.get("/tickets/history/"), self.ticket.reference)

    def test_driver_can_redeem_once_only(self):
        t, problem = redeem_ticket(self.w["driver"], self.ticket.reference)
        self.assertIsNone(problem)
        self.assertEqual(t.status, "used")
        _, problem2 = redeem_ticket(self.w["driver"], self.ticket.reference)
        self.assertIn("already been used", problem2)

    def test_other_company_cannot_verify(self):
        other = make_company("Beta", "op_beta")
        _, problem = redeem_ticket(other["owner"], self.ticket.reference)
        self.assertIn("not allowed", problem)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, "valid")
        self.client.force_login(other["owner"])
        page = self.client.get(f"/tickets/verify/{self.ticket.reference}/")
        self.assertContains(page, "not found for your company")

    def test_expired_ticket_rejected(self):
        Ticket.objects.filter(pk=self.ticket.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        _, problem = redeem_ticket(self.w["driver"], self.ticket.reference)
        self.assertIn("expired", problem)

    def test_passenger_cannot_use_verify_page(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/tickets/verify/").status_code, 403)

    def test_unknown_reference(self):
        _, problem = redeem_ticket(self.w["driver"], "TKT-0000000000000000")
        self.assertEqual(problem, "Ticket not found.")
