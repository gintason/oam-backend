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
                                           recipient="0803", amount=Decimal("5000"), currency="USD")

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
