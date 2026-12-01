"""Guards added in the December security audit."""
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.billing.models import Biller
from apps.billing.services import BillingError, BillingService
from apps.wallet.services import WalletService


class AuditTests(TestCase):
    def setUp(self):
        for cat, code in (("airtime", "MTN"), ("betting", "bet9ja")):
            Biller.objects.create(country="NG", category=cat, code=code, name=code)
        self.user = get_user_model().objects.create_user(email="a@oam.test", password="x-Pass-12345", is_verified=True)
        for ccy in ("NGN", "USD"):
            WalletService.credit(WalletService.get_or_create_wallet(self.user, ccy), Decimal("50000"), description="fund")
        self.api = APIClient(); self.api.force_authenticate(self.user)

    def test_bills_only_in_naira(self):
        with self.assertRaises(BillingError):
            BillingService.create_and_hold(user=self.user, country="NG", category="airtime", code="MTN",
                                           recipient="08031234567", amount=Decimal("5000"), currency="USD")

    def test_generic_purchase_is_airtime_only(self):
        with self.assertRaises(BillingError):
            BillingService.purchase(user=self.user, country="NG", category="betting", code="bet9ja",
                                    recipient="123", amount=Decimal("500"))

    @override_settings(SECURE_SSL_REDIRECT=False, SUPPORTED_PAYMENT_CURRENCIES=["NGN"])
    def test_funding_rejects_unsupported_currency(self):
        r = self.api.post("/api/v1/payments/fund/", {"amount": "6000", "currency": "UGX"}, format="json")
        self.assertEqual(r.status_code, 400, r.content)

    def test_withdrawals_naira_only(self):
        from apps.payouts.services import WithdrawalError, WithdrawalService
        with self.assertRaises(WithdrawalError):
            WithdrawalService.withdraw(user=self.user, bank_account=None, amount=Decimal("1000"), currency="USD")

    def test_paystack_webhook_needs_a_secret(self):
        import hashlib, hmac
        from integrations.payments.paystack.adapter import PaystackGateway
        a = PaystackGateway({"secret_key": ""})
        body = b'{"event":"charge.success"}'
        forged = hmac.new(b"", body, hashlib.sha512).hexdigest()
        self.assertFalse(a.verify_webhook(body, {"x-paystack-signature": forged}))


class BusFareTests(TestCase):
    def test_fare_comes_from_travu_not_the_app(self):
        from apps.travu.booking import BusBookingService
        trips = [{"trip_id": "T1", "fare": 15000, "special_seats": ["1"], "special_seats_fare": "18000"}]
        with mock.patch("apps.travu.booking.TravuClient") as C:
            C.return_value.check_trips.return_value = trips
            self.assertEqual(BusBookingService.server_fare(departure_state="LAGOS", destination_state="ABUJA",
                                                           trip_date="2026-12-20", trip_id="T1", seats=["5"]),
                             Decimal("15000"))
            self.assertEqual(BusBookingService.server_fare(departure_state="LAGOS", destination_state="ABUJA",
                                                           trip_date="2026-12-20", trip_id="T1", seats=["1"]),
                             Decimal("18000"))
            from apps.travu.services import TravuError
            with self.assertRaises(TravuError):
                BusBookingService.server_fare(departure_state="LAGOS", destination_state="ABUJA",
                                              trip_date="2026-12-20", trip_id="GONE", seats=["5"])


class MoreGuardTests(TestCase):
    def setUp(self):
        Biller.objects.create(country="NG", category="airtime", code="MTN", name="MTN")
        self.user = get_user_model().objects.create_user(email="m@oam.test", password="x-Pass-12345", is_verified=True)
        self.wallet = WalletService.get_or_create_wallet(self.user, "NGN")
        WalletService.credit(self.wallet, Decimal("200000"), description="fund")

    def test_new_account_daily_cap(self):
        with override_settings(BILL_NEW_ACCOUNT_DAILY_LIMIT=50000, BILL_NEW_ACCOUNT_DAYS=3):
            BillingService.create_and_hold(user=self.user, country="NG", category="airtime", code="MTN",
                                           recipient="08031234567", amount=Decimal("40000"))
            with self.assertRaises(BillingError):
                BillingService.create_and_hold(user=self.user, country="NG", category="airtime", code="MTN",
                                               recipient="08031234567", amount=Decimal("20000"))

    def test_part_paid_funding_is_not_credited_in_full(self):
        from apps.payments.services import _reported_paid
        self.assertEqual(_reported_paid("flutterwave", {"amount": 6000, "charged_amount": 100}), Decimal("100"))
        self.assertEqual(_reported_paid("paystack", {"amount": 10000, "requested_amount": 600000}), Decimal("100"))

    def test_card_checkout_is_never_delivered_twice(self):
        from apps.billing.card import CardCheckout, CardCheckoutService
        c = CardCheckout.objects.create(user=self.user, category="airtime", code="MTN", recipient="08031234567",
                                        amount=Decimal("100"), funding_reference="F1")
        calls = []

        def fake(checkout):
            calls.append(1)
            from apps.billing.models import BillOrder
            return BillOrder.objects.create(user=self.user, biller=Biller.objects.filter(code="MTN", category="airtime").first(), category="airtime",
                                            recipient="08031234567", amount=Decimal("100"), reference=f"B{len(calls)}",
                                            status="processing")
        with mock.patch.object(CardCheckoutService, "_purchase_for", side_effect=fake):
            first = CardCheckoutService.deliver(c)
            self.assertIsNotNone(first.bill_order_id, first.failure_reason)
            CardCheckoutService.deliver(c)        # status screen polls again while VTU is processing
        self.assertEqual(len(calls), 1)

    def test_acknowledged_order_is_not_auto_refunded_on_not_found(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.billing.models import BillOrder
        from integrations.base.exceptions import ProviderNotFound
        o = BillingService.create_and_hold(user=self.user, country="NG", category="airtime", code="MTN",
                                           recipient="08031234567", amount=Decimal("100"))
        BillOrder.objects.filter(pk=o.pk).update(provider_reference="BILL202612010001",
                                                 created_at=timezone.now() - timedelta(hours=1))
        o.refresh_from_db()
        vtu = mock.Mock(v1=True); vtu.get_status.side_effect = ProviderNotFound("vtung", "404")
        with mock.patch("apps.billing.services.ProviderFactory.get", return_value=vtu):
            after = BillingService.refund_if_unreached(o)
        self.assertEqual(after.status, "processing")


@override_settings(SECURE_SSL_REDIRECT=False)
class BillPinTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="p@oam.test", password="x-Pass-12345", is_verified=True)
        self.api = APIClient(); self.api.force_authenticate(self.user)
        self.body = {"category": "airtime", "code": "MTN", "recipient": "08031234567", "amount": "100"}

    def post(self, **extra):
        return self.api.post("/api/v1/billing/purchase/", {**self.body, **extra}, format="json")

    def test_rollout_mode_allows_missing_pin_but_checks_a_sent_one(self):
        self.user.set_transaction_pin("1234"); self.user.save()
        r = self.post(pin="9999")
        self.assertEqual((r.status_code, r.json().get("reason")), (400, "invalid_pin"))
        self.assertNotIn(self.post().json().get("reason"), ("pin_required", "invalid_pin"))

    @override_settings(BILL_PIN_REQUIRED=True)
    def test_required_mode(self):
        self.assertEqual(self.post(pin="1234").json().get("reason"), "pin_not_set")
        self.user.set_transaction_pin("1234"); self.user.save()
        self.assertEqual(self.post().json().get("reason"), "pin_required")
        self.assertEqual(self.post(pin="0000").json().get("reason"), "invalid_pin")
        self.assertNotIn(self.post(pin="1234").json().get("reason"), ("pin_required", "invalid_pin", "pin_not_set"))
