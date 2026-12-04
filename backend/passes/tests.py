import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import F
from django.test import TestCase
from django.utils import timezone

from core.models import Notification
from core.testing import make_company, make_passenger
from django.core.management import call_command
from passes.models import PassPlan, RoutePass
from passes.services import PassError, purchase_pass
from payments.services import InsufficientFunds, get_balance
from tickets.models import Ticket
from tickets.services import TicketError, issue_ticket


class PassTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.s = self.w["stops"]
        self.user = make_passenger(balance=500)
        self.plan = PassPlan.objects.create(company=self.w["company"], route=self.w["route"], name="10 trips", token_count=10, price=Decimal("200"), validity_days=30)

    def buy(self, key=None):
        return purchase_pass(self.user, self.plan, key or uuid.uuid4())

    def ride(self, rp, pax=1):
        return issue_ticket(self.user, self.w["bus"], self.s[0].pk, self.s[2].pk, pax, "route_pass", uuid.uuid4(), rp.pk)

    def test_purchase_debits_wallet_and_creates_tokens(self):
        rp, created = self.buy()
        self.assertTrue(created)
        self.assertEqual((rp.tokens_remaining, rp.tokens_total), (10, 10))
        self.assertEqual(get_balance(self.user), Decimal("300"))

    def test_duplicate_purchase_key_charges_once(self):
        key = uuid.uuid4()
        a, _ = self.buy(key)
        b, created = self.buy(key)
        self.assertEqual(a.pk, b.pk)
        self.assertFalse(created)
        self.assertEqual(get_balance(self.user), Decimal("300"))

    def test_cannot_buy_without_funds(self):
        poor = make_passenger("poor", balance=10)
        with self.assertRaises(InsufficientFunds):
            purchase_pass(poor, self.plan, uuid.uuid4())
        self.assertEqual(RoutePass.objects.filter(user=poor).count(), 0)

    def test_redeem_one_token_per_passenger_and_ticket_free_of_wallet(self):
        rp, _ = self.buy()
        ticket, _ = self.ride(rp, pax=2)
        rp.refresh_from_db()
        self.assertEqual(rp.tokens_remaining, 8)
        self.assertEqual(ticket.payment_method, "route_pass")
        self.assertIsNone(ticket.ledger_entry)
        self.assertEqual(get_balance(self.user), Decimal("300"))
        self.assertEqual(rp.redemptions.get().ticket_id, ticket.pk)

    def test_cannot_go_below_zero(self):
        rp, _ = self.buy()
        RoutePass.objects.filter(pk=rp.pk).update(tokens_remaining=1)
        with self.assertRaises(TicketError):
            self.ride(rp, pax=2)
        rp.refresh_from_db()
        self.assertEqual(rp.tokens_remaining, 1)
        self.assertEqual(Ticket.objects.count(), 0)

    def test_database_rejects_negative_tokens(self):
        rp, _ = self.buy()
        with self.assertRaises(IntegrityError), transaction.atomic():
            RoutePass.objects.filter(pk=rp.pk).update(tokens_remaining=F("tokens_remaining") - 11)

    def test_duplicate_checkout_key_redeems_once(self):
        rp, _ = self.buy()
        key = uuid.uuid4()
        issue_ticket(self.user, self.w["bus"], self.s[0].pk, self.s[1].pk, 1, "route_pass", key, rp.pk)
        issue_ticket(self.user, self.w["bus"], self.s[0].pk, self.s[1].pk, 1, "route_pass", key, rp.pk)
        rp.refresh_from_db()
        self.assertEqual(rp.tokens_remaining, 9)

    def test_expired_pass_and_wrong_route_and_other_users_pass(self):
        rp, _ = self.buy()
        RoutePass.objects.filter(pk=rp.pk).update(expires_at=timezone.now() - timedelta(days=1))
        with self.assertRaises(TicketError):
            self.ride(rp)
        rp2, _ = self.buy()
        thief = make_passenger("thief", balance=100)
        with self.assertRaises(TicketError):
            issue_ticket(thief, self.w["bus"], self.s[0].pk, self.s[1].pk, 1, "route_pass", uuid.uuid4(), rp2.pk)
        other = make_company("Beta", "op_beta")
        rp2.route = other["route"]
        rp2.save()
        with self.assertRaises(TicketError):
            self.ride(rp2)

    def test_unavailable_plan(self):
        self.plan.is_active = False
        self.plan.save()
        with self.assertRaises(PassError):
            self.buy()

    def test_expiry_reminder_command_is_deduplicated(self):
        rp, _ = self.buy()
        RoutePass.objects.filter(pk=rp.pk).update(expires_at=timezone.now() + timedelta(days=2))
        call_command("notify_expiring_passes")
        call_command("notify_expiring_passes")
        self.assertEqual(Notification.objects.filter(user=self.user, kind="pass", title__contains="expiring").count(), 1)

    def test_pass_history_is_private(self):
        rp, _ = self.buy()
        self.client.force_login(make_passenger("other"))
        self.assertEqual(self.client.get(f"/passes/mine/{rp.pk}/").status_code, 404)
