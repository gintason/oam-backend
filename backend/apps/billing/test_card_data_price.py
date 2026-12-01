"""Card checkout must never let the client set the price of a data bundle."""
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.billing.card import CardCheckout, CardCheckoutService
from apps.billing.models import Biller
from apps.billing.services import BillingError, BillingService
from apps.wallet.models import Wallet
from apps.wallet.services import WalletService
from integrations.base.dto import TxnStatus


class FakeVTU:
    provider_key = "vtung"

    def __init__(self):
        self.requests = []

    def purchase(self, req):
        self.requests.append(req)
        return SimpleNamespace(status=TxnStatus.SUCCESS, provider_reference="P1", raw={})

    def list_variations(self, category, code):
        return [{"variation_id": "airtel-big", "price": "5820", "reseller_price": ""}]


def _fake_init(user, amount, currency, callback_url=None, **kw):
    txn = SimpleNamespace(amount=Decimal(str(amount)), currency=currency, internal_reference=f"REF-{amount}")
    return txn, SimpleNamespace(authorization_url="https://checkout.example/pay")


class CardDataPriceTests(TestCase):
    def setUp(self):
        Biller.objects.create(country="NG", category="data", code="AIRTEL", name="Airtel")
        self.user = get_user_model().objects.create_user(email="d@oam.test", password="x-Pass-12345", is_verified=True)
        self.wallet = WalletService.get_or_create_wallet(self.user, "NGN")
        self.vtu = FakeVTU()
        p = mock.patch("apps.billing.services.ProviderFactory.get", return_value=self.vtu)
        p.start(); self.addCleanup(p.stop)

    @mock.patch("apps.billing.card.FundingService.initialize", side_effect=_fake_init)
    def test_card_charges_catalog_price_not_client_amount(self, init):
        c, _ = CardCheckoutService.start(user=self.user, category="data", code="AIRTEL",
                                         recipient="09118347827", amount=Decimal("100"),
                                         plan_code="airtel-big")
        self.assertEqual(init.call_args[0][1], Decimal("5820"))
        self.assertEqual(c.amount, Decimal("5820"))

    def test_underpaid_card_data_is_not_delivered(self):
        WalletService.credit(self.wallet, Decimal("100"), description="card payment")
        c = CardCheckout(user=self.user, category="data", code="AIRTEL", recipient="09118347827",
                         plan_code="airtel-big", amount=Decimal("100"), funding_reference="R1")
        with self.assertRaises(Exception):
            CardCheckoutService._purchase_for(c)
        self.assertEqual(self.vtu.requests, [])
        self.assertEqual(Wallet.objects.get(pk=self.wallet.pk).cached_balance, Decimal("100"))

    def test_generic_purchase_refuses_catalog_priced_categories(self):
        WalletService.credit(self.wallet, Decimal("100"), description="fund")
        for cat in ("data", "cable", "education", "epin"):
            with self.assertRaises(BillingError):
                BillingService.purchase(user=self.user, country="NG", category=cat, code="AIRTEL",
                                        recipient="09118347827", amount=Decimal("100"), plan_code="airtel-big")
        self.assertEqual(self.vtu.requests, [])


class GuardTests(TestCase):
    def setUp(self):
        Biller.objects.create(country="NG", category="airtime", code="MTN", name="MTN")
        self.user = get_user_model().objects.create_user(email="g@oam.test", password="x-Pass-12345", is_verified=True)
        self.wallet = WalletService.get_or_create_wallet(self.user, "NGN")
        WalletService.credit(self.wallet, Decimal("10000"), description="fund")

    def test_velocity_limit(self):
        from django.test import override_settings
        with override_settings(BILL_MAX_ORDERS_PER_HOUR=2, BILL_MAX_ORDERS_PER_DAY=0):
            for _ in range(2):
                BillingService.create_and_hold(user=self.user, country="NG", category="airtime",
                                               code="MTN", recipient="08031234567", amount=Decimal("100"))
            with self.assertRaises(BillingError):
                BillingService.create_and_hold(user=self.user, country="NG", category="airtime",
                                               code="MTN", recipient="08031234567", amount=Decimal("100"))

    def test_sold_below_cost_freezes_buyer(self):
        o = BillingService.create_and_hold(user=self.user, country="NG", category="airtime",
                                           code="MTN", recipient="08031234567", amount=Decimal("100"))
        with self.captureOnCommitCallbacks(execute=True):
            BillingService._apply(o, TxnStatus.SUCCESS, {"data": {"amount_charged": "5820"}})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_normal_sale_does_not_freeze(self):
        o = BillingService.create_and_hold(user=self.user, country="NG", category="airtime",
                                           code="MTN", recipient="08031234567", amount=Decimal("100"))
        with self.captureOnCommitCallbacks(execute=True):
            BillingService._apply(o, TxnStatus.SUCCESS, {"data": {"amount_charged": "97"}})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)


class V1ChargeTests(TestCase):
    def test_v1_reply_exposes_what_vtung_charged(self):
        from integrations.vtu.vtung.v1 import _legacy_raw
        raw = _legacy_raw({"transaction": {"status": "completed", "amount": {"raw": 5820}}})
        self.assertEqual(raw["data"]["amount_charged"], "5820")
        self.assertEqual(BillingService._cost_from_raw(raw, Decimal("100")), Decimal("5820"))
