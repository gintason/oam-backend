"""A paid top-up hidden behind many abandoned checkouts still gets credited."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.payments.models import ServiceTransaction as T
from apps.payments.services import reconcile_pending_funding, reconcile_user_funding
from apps.wallet.models import Wallet
from integrations.base.dto import TxnStatus
from integrations.base.exceptions import ProviderValidationError


class FakeFlw:
    provider_key = "flutterwave"

    def __init__(self, paid):
        self.paid = paid

    def verify_charge(self, ref):
        if ref in self.paid:
            return SimpleNamespace(status=TxnStatus.SUCCESS, raw={"data": {
                "status": "successful", "amount": 1000, "charged_amount": 1000, "currency": "NGN"}})
        raise ProviderValidationError("flutterwave", "rejected (400)",
                                      raw={"status": "error", "message": "No transaction was found for this id"})


class FundingSweepTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="chika@oam.test", password="x-Pass-12345")
        base = timezone.now() - timedelta(days=26)
        self.paid_ref = "FUND-PAID"
        for i, ref in enumerate([self.paid_ref] + [f"FUND-ABANDONED-{n}" for n in range(8)]):
            t = T.objects.create(user=self.user, service_type=T.Service.WALLET_FUND, provider="flutterwave",
                                 status=T.Status.PROCESSING, amount=Decimal("1000"), currency="NGN",
                                 internal_reference=ref, provider_reference=ref)
            T.objects.filter(pk=t.pk).update(created_at=base + timedelta(minutes=5 * i))
        p = mock.patch("apps.payments.services.ProviderFactory.get", return_value=FakeFlw({self.paid_ref}))
        p.start(); self.addCleanup(p.stop)

    def balance(self):
        w = Wallet.objects.filter(user=self.user, currency="NGN").first()
        return w.cached_balance if w else Decimal("0")

    def test_wallet_open_check_finds_the_paid_one_and_closes_abandoned(self):
        self.assertEqual(reconcile_user_funding(self.user), 1)
        self.assertEqual(self.balance(), Decimal("1000"))
        self.assertEqual(T.objects.filter(status=T.Status.FAILED).count(), 8)
        cache.clear()
        self.assertEqual(reconcile_user_funding(self.user), 0)          # never twice
        self.assertEqual(self.balance(), Decimal("1000"))

    def test_scheduled_sweep_credits_it(self):
        stats = reconcile_pending_funding()
        self.assertEqual(stats["credited"], 1)
        self.assertEqual(self.balance(), Decimal("1000"))

    def test_recent_unpaid_checkout_is_left_open(self):
        t = T.objects.create(user=self.user, service_type=T.Service.WALLET_FUND, provider="flutterwave",
                             status=T.Status.PROCESSING, amount=Decimal("500"), currency="NGN",
                             internal_reference="FUND-NEW", provider_reference="FUND-NEW")
        T.objects.filter(pk=t.pk).update(created_at=timezone.now() - timedelta(minutes=10))
        reconcile_pending_funding()
        t.refresh_from_db()
        self.assertEqual(t.status, T.Status.PROCESSING)                  # bank transfer may still land
