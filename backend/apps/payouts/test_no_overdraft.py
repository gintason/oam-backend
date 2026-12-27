"""Nobody can withdraw more than their wallet holds, even with many requests at once."""
import threading
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.payouts.models import BankAccount, WithdrawalOrder
from apps.payouts.services import WithdrawalService
from apps.payouts.test_flutterwave_payouts import FakeFlutterwave
from apps.wallet.models import Wallet
from apps.wallet.exceptions import InsufficientFunds
from apps.wallet.services import WalletService


def make_user(email, balance):
    u = get_user_model().objects.create_user(email=email, password="x-Pass-12345", is_verified=True,
                                             first_name="Ada", last_name="Obi")
    WalletService.credit(WalletService.get_or_create_wallet(u, "NGN"), Decimal(balance),
                         description="Wallet funding FND-1")
    b = BankAccount.objects.create(user=u, bank_code="070", bank_name="Fidelity", account_number="4011564651",
                                   account_name="ADA OBI")
    return u, b


def bal(u):
    return Wallet.objects.get(user=u, currency="NGN").cached_balance


class NoOverdraftTests(TestCase):
    def test_cannot_withdraw_5000_from_1000(self):
        u, b = make_user("a@oam.test", "1000")
        fake = FakeFlutterwave(balance=Decimal("999999"))
        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=fake):
            with self.assertRaises(InsufficientFunds):
                WithdrawalService.withdraw(user=u, bank_account=b, amount=Decimal("5000"))
        self.assertEqual(fake.sent, [])                       # nothing sent to the bank
        self.assertEqual(bal(u), Decimal("1000"))

    def test_fee_counts_too(self):
        u, b = make_user("f@oam.test", "1000")                # 1000 + ₦25 fee > 1000
        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=FakeFlutterwave(Decimal("9e6"))):
            with self.assertRaises(InsufficientFunds):
                WithdrawalService.withdraw(user=u, bank_account=b, amount=Decimal("1000"))

    def test_negative_or_tiny_amount_rejected_by_api(self):
        u, b = make_user("n@oam.test", "1000")
        u.set_transaction_pin("1234") if hasattr(u, "set_transaction_pin") else None
        c = APIClient(); c.force_authenticate(u)
        for amt in ("-5000", "0", "50"):
            r = c.post("/api/v1/payouts/withdrawals/", {"bank_account_id": str(b.id), "amount": amt, "pin": "1234"},
                       format="json")
            self.assertIn(r.status_code, (400, 403, 404))
        self.assertEqual(bal(u), Decimal("1000"))
        self.assertFalse(WithdrawalOrder.objects.exists())

    def test_cannot_use_someone_elses_bank_account_id_to_pay_from_their_wallet(self):
        rich, rb = make_user("r@oam.test", "90000")
        poor, _ = make_user("p@oam.test", "0.01")
        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=FakeFlutterwave(Decimal("9e6"))):
            with self.assertRaises(InsufficientFunds):
                WithdrawalService.withdraw(user=poor, bank_account=rb, amount=Decimal("5000"))
        self.assertEqual(bal(rich), Decimal("90000"))

    def test_watch_command_reports_clean(self):
        u, b = make_user("w@oam.test", "30000")
        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=FakeFlutterwave(Decimal("9e6"))):
            WithdrawalService.withdraw(user=u, bank_account=b, amount=Decimal("20000"))
        s = StringIO()
        call_command("withdraw_watch", stdout=s)
        self.assertIn("all wallets correct, none below zero", s.getvalue())
        self.assertIn("none paid twice", s.getvalue())

    def test_watch_command_spots_paid_and_refunded(self):
        u, b = make_user("d@oam.test", "30000")
        fake = FakeFlutterwave(Decimal("9e6"))
        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=fake):
            o = WithdrawalService.withdraw(user=u, bank_account=b, amount=Decimal("20000"))
            WithdrawalService._release(o)                       # simulate a wrong refund
            WithdrawalOrder.objects.filter(pk=o.pk).update(status="failed")
            s = StringIO()
            call_command("withdraw_watch", stdout=s)
        self.assertIn("PAID AND REFUNDED", s.getvalue())


class ConcurrentWithdrawTests(TransactionTestCase):
    def test_ten_at_once_only_what_the_wallet_holds(self):
        u, b = make_user("c@oam.test", "5000")                # enough for exactly one ₦4,000 (+₦25)
        fake = FakeFlutterwave(balance=Decimal("9e6"))
        results, start = [], threading.Barrier(10)

        def go():
            try:
                start.wait()
                WithdrawalService.withdraw(user=u, bank_account=b, amount=Decimal("4000"))
                results.append("ok")
            except InsufficientFunds:
                results.append("refused")
            finally:
                connection.close()

        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=fake):
            threads = [threading.Thread(target=go) for _ in range(10)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        self.assertEqual(results.count("ok"), 1, results)
        self.assertEqual(len(fake.sent), 1)
        self.assertEqual(bal(u), Decimal("975"))


class SenderTraceTests(TestCase):
    def test_lists_who_sent_the_money(self):
        from apps.wallet.transfer import TransferService
        boss, _ = make_user("boss@oam.test", "60000")
        u, b = make_user("kid@oam.test", "0.01")
        TransferService.send(sender=boss, identifier="kid@oam.test", amount=Decimal("50000"), note="salary")
        with mock.patch("apps.payouts.services.ProviderFactory.get", return_value=FakeFlutterwave(Decimal("9e6"))):
            WithdrawalService.withdraw(user=u, bank_account=b, amount=Decimal("20000"))
        s = StringIO()
        call_command("withdraw_watch", stdout=s)
        out = s.getvalue()
        self.assertIn("WHO SENT THESE PEOPLE MONEY", out)
        self.assertIn("boss@oam.test", out)
        self.assertIn('"salary"', out)
