from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings

from accounts.models import User
from core.models import AuditLog
from core.testing import PW, fund, make_passenger
from payments import services
from payments.models import LedgerEntry, Payment
from payments.providers.base import ConfirmResult, NullProvider


class LedgerTests(TestCase):
    def setUp(self):
        self.user = make_passenger()

    def test_balance_from_ledger(self):
        fund(self.user, 100)
        services.debit(self.user, Decimal("30"), LedgerEntry.Reason.TICKET, "t:1")
        self.assertEqual(services.get_balance(self.user), Decimal("70"))

    def test_cannot_overspend(self):
        fund(self.user, 20)
        with self.assertRaises(services.InsufficientFunds):
            services.debit(self.user, Decimal("25"), LedgerEntry.Reason.TICKET, "t:2")
        self.assertEqual(services.get_balance(self.user), Decimal("20"))

    def test_duplicate_reference_rejected(self):
        fund(self.user, 100)
        services.debit(self.user, Decimal("10"), LedgerEntry.Reason.TICKET, "same")
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            services.debit(self.user, Decimal("10"), LedgerEntry.Reason.TICKET, "same")
        self.assertEqual(services.get_balance(self.user), Decimal("90"))

    def test_entries_are_immutable(self):
        entry = fund(self.user, 50)
        entry.amount = Decimal("999")
        with self.assertRaises(RuntimeError):
            entry.save()
        with self.assertRaises(RuntimeError):
            entry.delete()
        with self.assertRaises(RuntimeError):
            LedgerEntry.objects.all().update(amount=1)
        with self.assertRaises(RuntimeError):
            LedgerEntry.objects.all().delete()

    def test_admin_adjustment_is_audited(self):
        admin = User.objects.create_superuser("root", "r@x.test", PW)
        services.admin_adjustment(admin, self.user, Decimal("40"), "credit", "goodwill")
        services.admin_adjustment(admin, self.user, Decimal("15"), "debit", "correction")
        self.assertEqual(services.get_balance(self.user), Decimal("25"))
        self.assertEqual(AuditLog.objects.filter(action="wallet.adjust").count(), 2)
        with self.assertRaises(ValueError):
            services.admin_adjustment(admin, self.user, Decimal("1"), "credit", " ")


class SettlementTests(TestCase):
    def setUp(self):
        self.user = make_passenger()
        self.payment = Payment.objects.create(user=self.user, amount=Decimal("200"), provider="test")

    def ok(self, amount="200", currency="BDT"):
        return ConfirmResult(True, provider_reference="VAL1", amount=Decimal(amount), currency=currency)

    def test_idempotent_settlement(self):
        _, first = services.settle_payment(self.payment.pk, self.ok())
        _, second = services.settle_payment(self.payment.pk, self.ok())
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(services.get_balance(self.user), Decimal("200"))
        self.assertEqual(LedgerEntry.objects.filter(payment=self.payment).count(), 1)

    def test_amount_mismatch_never_credits(self):
        payment, credited = services.settle_payment(self.payment.pk, self.ok(amount="1"))
        self.assertFalse(credited)
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(services.get_balance(self.user), Decimal("0"))

    def test_failed_result_never_credits(self):
        payment, credited = services.settle_payment(self.payment.pk, ConfirmResult(False, reason="declined"))
        self.assertFalse(credited)
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(services.get_balance(self.user), Decimal("0"))

    def test_later_verified_success_after_failure_is_credited_once(self):
        services.settle_payment(self.payment.pk, ConfirmResult(False, reason="x"))
        services.settle_payment(self.payment.pk, self.ok())
        services.settle_payment(self.payment.pk, self.ok())
        self.assertEqual(services.get_balance(self.user), Decimal("200"))


class StubProvider(NullProvider):
    name = "stub"
    success = True

    def is_configured(self):
        return True

    def confirm(self, payment, params):
        if params.get("val_id") == "GOOD" and self.success:
            return ConfirmResult(True, provider_reference="GOOD", amount=payment.amount, currency="BDT")
        return ConfirmResult(False, reason="not valid")


class CallbackViewTests(TestCase):
    def setUp(self):
        self.user = make_passenger()
        self.payment = Payment.objects.create(user=self.user, amount=Decimal("100"), provider="stub")

    def post(self, val_id, tran_id=None):
        with mock.patch("payments.views.get_provider", return_value=StubProvider()):
            return self.client.post("/payments/callback/success/", {"val_id": val_id, "tran_id": tran_id or self.payment.reference, "status": "VALID"})

    def test_duplicate_callbacks_credit_once(self):
        self.post("GOOD")
        self.post("GOOD")
        with mock.patch("payments.views.get_provider", return_value=StubProvider()):
            self.client.post("/payments/callback/ipn/", {"val_id": "GOOD", "tran_id": self.payment.reference})
        self.assertEqual(services.get_balance(self.user), Decimal("100"))

    def test_forged_browser_status_does_not_credit(self):
        self.post("FORGED")  # the browser says VALID, the provider does not confirm
        self.assertEqual(services.get_balance(self.user), Decimal("0"))

    def test_unknown_transaction_ignored(self):
        self.post("GOOD", tran_id="PAY-DOESNOTEXIST")
        self.assertEqual(services.get_balance(self.user), Decimal("0"))


class TopupAvailabilityTests(TestCase):
    def test_topup_unavailable_without_provider(self):
        user = make_passenger()
        self.client.force_login(user)
        response = self.client.post("/payments/wallet/topup/", {"amount": "100"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(services.get_balance(user), Decimal("0"))
        page = self.client.get("/payments/wallet/")
        self.assertContains(page, "Wallet funding is unavailable")

    def test_receipt_is_private(self):
        owner, other = make_passenger("a"), make_passenger("b")
        entry = fund(owner, 10, ref="r-private")
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/payments/receipt/{entry.reference}/").status_code, 404)
        self.client.force_login(owner)
        self.assertEqual(self.client.get(f"/payments/receipt/{entry.reference}/").status_code, 200)
