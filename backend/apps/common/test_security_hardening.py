"""December security audit: attack tests for the hardening changes."""
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.billing.models import Biller, BillOrder
from apps.billing.services import BillingError, BillingService
from apps.payments.models import ServiceTransaction, WebhookEvent
from apps.wallet.models import Wallet
from apps.wallet.services import WalletService
from integrations.base.dto import TxnStatus

User = get_user_model()


def make_user(email, **kw):
    u = User.objects.create_user(email=email, password="x-Pass-12345", is_verified=True, **kw)
    WalletService.credit(WalletService.get_or_create_wallet(u, "NGN"), Decimal("100000"), description="fund")
    return u


def balance(u):
    return Wallet.objects.get(user=u, currency="NGN").cached_balance


class FakeVTU:
    provider_key = "vtung"
    v1 = None

    def __init__(self):
        self.calls = 0

    def purchase(self, req):
        self.calls += 1
        return SimpleNamespace(status=TxnStatus.SUCCESS, provider_reference=f"P{self.calls}", raw={})


@override_settings(SECURE_SSL_REDIRECT=False)
class IdempotencyKeyTests(TestCase):
    def setUp(self):
        Biller.objects.get_or_create(country="NG", category="airtime", code="MTN", defaults={"name": "MTN"})
        self.user = make_user("i@oam.test")
        self.api = APIClient(); self.api.force_authenticate(self.user)
        self.vtu = FakeVTU()
        p = mock.patch("apps.billing.services.ProviderFactory.get", return_value=self.vtu)
        p.start(); self.addCleanup(p.stop)
        self.body = {"category": "airtime", "code": "MTN", "recipient": "08031234567", "amount": "500"}

    def test_same_key_replays_instead_of_buying_twice(self):
        r1 = self.api.post("/api/v1/billing/purchase/", self.body, format="json", HTTP_IDEMPOTENCY_KEY="k-1")
        r2 = self.api.post("/api/v1/billing/purchase/", self.body, format="json", HTTP_IDEMPOTENCY_KEY="k-1")
        self.assertIn(r1.status_code, (200, 201), r1.content)
        self.assertEqual(r2.status_code, r1.status_code)
        self.assertEqual(r2["Idempotency-Replayed"], "true")
        self.assertEqual(r2.json()["reference"], r1.json()["reference"])
        self.assertEqual(self.vtu.calls, 1)
        self.assertEqual(balance(self.user), Decimal("99500"))

    def test_key_reused_for_a_different_purchase_is_refused(self):
        self.api.post("/api/v1/billing/purchase/", self.body, format="json", HTTP_IDEMPOTENCY_KEY="k-2")
        r = self.api.post("/api/v1/billing/purchase/", {**self.body, "amount": "900"}, format="json",
                          HTTP_IDEMPOTENCY_KEY="k-2")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.vtu.calls, 1)


class BillInputTests(TestCase):
    def setUp(self):
        Biller.objects.get_or_create(country="NG", category="airtime", code="MTN", defaults={"name": "MTN"})
        self.user = make_user("v@oam.test")

    def hold(self, **kw):
        args = dict(user=self.user, country="NG", category="airtime", code="MTN",
                    recipient="08031234567", amount=Decimal("100"))
        args.update(kw)
        return BillingService.create_and_hold(**args)

    def test_rejects_bad_phone_kobo_and_huge_amounts(self):
        for bad in (dict(recipient="0803"), dict(recipient="+1 555 0100"), dict(amount=Decimal("100.50")),
                    dict(amount=Decimal("999999999"))):
            with self.assertRaises(BillingError, msg=str(bad)):
                self.hold(**bad)
        self.assertEqual(balance(self.user), Decimal("100000"))

    @override_settings(BILL_DUPLICATE_WINDOW_SECONDS=30)
    def test_identical_purchase_seconds_apart_is_refused(self):
        self.hold()
        with self.assertRaises(BillingError):
            self.hold()
        self.hold(amount=Decimal("200"))          # a different purchase is fine


@override_settings(NEW_ACCOUNT_TRANSFER_DAILY_LIMIT=20000, NEW_ACCOUNT_WITHDRAW_DAILY_LIMIT=20000,
                   PASSWORDLESS_PIN_COOLDOWN_HOURS=12)
class OutflowLimitTests(TestCase):
    def test_new_account_cannot_cash_out_a_big_balance(self):
        from apps.wallet.transfer import TransferError, TransferService
        sender = make_user("new@oam.test")
        make_user("friend@oam.test")
        TransferService.send(sender=sender, identifier="friend@oam.test", amount=Decimal("15000"))
        with self.assertRaises(TransferError):
            TransferService.send(sender=sender, identifier="friend@oam.test", amount=Decimal("6000"))

        from apps.payouts.services import WithdrawalError, WithdrawalService
        with self.assertRaises(WithdrawalError):
            WithdrawalService.withdraw(user=sender, bank_account=None, amount=Decimal("25000"))

    def test_older_account_has_the_normal_limit(self):
        from apps.wallet.transfer import TransferService
        sender = make_user("old@oam.test")
        User.objects.filter(pk=sender.pk).update(date_joined=timezone.now() - timedelta(days=30))
        sender.refresh_from_db()
        make_user("friend2@oam.test")
        TransferService.send(sender=sender, identifier="friend2@oam.test", amount=Decimal("50000"))

    def test_passwordless_account_waits_after_creating_a_pin(self):
        from apps.wallet.transfer import TransferError, TransferService
        u = make_user("google@oam.test")
        User.objects.filter(pk=u.pk).update(date_joined=timezone.now() - timedelta(days=30))
        u.refresh_from_db()
        u.set_unusable_password(); u.set_transaction_pin("1234"); u.save()
        make_user("friend3@oam.test")
        with self.assertRaises(TransferError):
            TransferService.send(sender=u, identifier="friend3@oam.test", amount=Decimal("1000"))
        User.objects.filter(pk=u.pk).update(pin_set_at=timezone.now() - timedelta(hours=13))
        u.refresh_from_db()
        TransferService.send(sender=u, identifier="friend3@oam.test", amount=Decimal("1000"))


@override_settings(SECURE_SSL_REDIRECT=False)
class WebhookHardeningTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="w@oam.test", password="x-Pass-12345", is_verified=True)

    def test_signed_success_webhook_is_rechecked_with_the_gateway(self):
        # Attack: leaked Flutterwave secret hash + forged "successful" for an unpaid top-up.
        ServiceTransaction.objects.create(
            user=self.user, service_type=ServiceTransaction.Service.WALLET_FUND, provider="flutterwave",
            status=ServiceTransaction.Status.PROCESSING, amount=Decimal("50000"), currency="NGN",
            internal_reference="FUND-X1")
        gw = mock.Mock(provider_key="flutterwave")
        gw.verify_webhook.return_value = True
        gw.verify_charge.return_value = SimpleNamespace(status=TxnStatus.PENDING, raw={})
        payload = {"event": "charge.completed",
                   "data": {"tx_ref": "FUND-X1", "status": "successful", "amount": 50000, "currency": "NGN"}}
        with mock.patch("apps.payments.services.ProviderFactory.get", return_value=gw):
            r = APIClient().post("/api/v1/payments/webhook/flutterwave/", data=json.dumps(payload),
                                 content_type="application/json", HTTP_VERIF_HASH="leaked")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ServiceTransaction.objects.get(internal_reference="FUND-X1").status, "processing")
        self.assertFalse(Wallet.objects.filter(user=self.user, cached_balance__gt=0).exists())
        # and the secret header is not stored
        ev = WebhookEvent.objects.get()
        self.assertEqual(ev.headers.get("verif-hash"), "[redacted]")

    def test_vtung_webhook_needs_signature_once_a_secret_is_set(self):
        from integrations.vtu.vtung.adapter import VtuNgAdapter
        a = VtuNgAdapter({"secret_key": "vtu_sk_test_x", "webhook_secret": "whsec",
                          "base_url": "https://api.vtu.ng/v1"})
        with mock.patch("apps.billing.views.ProviderFactory.get", return_value=a), \
                mock.patch("apps.billing.webhook_vtung.ProviderFactory.get", return_value=a):
            r = APIClient().post("/api/v1/billing/webhook/vtung/",
                                 {"event": "transaction.completed", "data": {"reference": "BILL1"}}, format="json")
        self.assertEqual(r.status_code, 403)


class CardReturnRedirectTests(TestCase):
    @override_settings(SECURE_SSL_REDIRECT=False, FRONTEND_URL="https://www.oam-app.com")
    def test_only_our_app_or_site(self):
        from apps.billing.card_return import _safe_return
        self.assertEqual(_safe_return("oammobile://card-return"), "oammobile://card-return")
        self.assertEqual(_safe_return("https://oam-app.com/x"), "https://oam-app.com/x")
        for bad in ("javascript:alert(1)", "https://evil.example/phish", "https://oam-app.com.evil.net/",
                    "data:text/html,hi", "//evil.example"):
            self.assertEqual(_safe_return(bad), "", bad)
        r = APIClient().get("/api/v1/billing/purchase/card/return/",
                            {"app_return": "javascript:alert(document.domain)", "reference": "R1"})
        self.assertNotIn(b"javascript:", r.content)


class WalletRecheckTests(TestCase):
    def test_duplicate_credit_key_never_changes_balance_twice(self):
        u = User.objects.create_user(email="c@oam.test", password="x-Pass-12345")
        w = WalletService.get_or_create_wallet(u, "NGN")
        WalletService.credit(w, Decimal("500"), idempotency_key="fund:A")
        WalletService.credit(w, Decimal("500"), idempotency_key="fund:A")
        self.assertEqual(balance(u), Decimal("500"))
        self.assertEqual(WalletService.derived_balance(w), Decimal("500"))
