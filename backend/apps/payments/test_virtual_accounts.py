"""Personal O.A.M account numbers: create, credit once, never trust the webhook body."""
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.payments.models import ServiceTransaction, VirtualAccount
from apps.wallet.models import Wallet


class FakeFlw:
    provider_key = "flutterwave"

    def __init__(self):
        self.created = []
        self.txns = {}

    def create_static_account(self, **kw):
        self.created.append(kw)
        return {"account_number": "7824822527", "bank_name": "WEMA BANK", "order_ref": "URF_1",
                "account_name": "OAM Chika Mui"}

    def verify_transaction(self, tid):
        return self.txns.get(str(tid), {"status": "failed"})

    def list_transactions(self, **kw):
        rows = [{"id": int(k), "tx_ref": v["tx_ref"]} for k, v in self.txns.items()]
        return rows, {"total_pages": 1}

    def verify_webhook(self, payload, headers):
        return headers.get("verif-hash") == "hash"


@override_settings(SECURE_SSL_REDIRECT=False, VIRTUAL_ACCOUNTS_ENABLED=True)
class VirtualAccountTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="chika@example.com", password="x-Pass-12345",
                                                         first_name="Chika", last_name="Mui", is_verified=True)
        self.api = APIClient(); self.api.force_authenticate(self.user)
        self.flw = FakeFlw()
        p = mock.patch("apps.payments.virtual_accounts.ProviderFactory.get", return_value=self.flw)
        p.start(); self.addCleanup(p.stop)

    def balance(self):
        w = Wallet.objects.filter(user=self.user, currency="NGN").first()
        return w.cached_balance if w else Decimal("0")

    def create(self):
        return self.api.post("/api/v1/payments/account-number/", {"bvn": "22212345678"}, format="json")

    def test_create_once_and_bvn_not_stored(self):
        r = self.create()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["account"]["account_number"], "7824822527")
        self.create()
        self.assertEqual(len(self.flw.created), 1)                       # second call reuses it
        va = VirtualAccount.objects.get()
        self.assertNotIn("22212345678", json.dumps({f.name: str(getattr(va, f.name)) for f in va._meta.fields}))

    def test_bad_bvn_and_switched_off(self):
        self.assertEqual(self.api.post("/api/v1/payments/account-number/", {"bvn": "123"}, format="json").status_code, 400)
        with override_settings(VIRTUAL_ACCOUNTS_ENABLED=False):
            self.assertEqual(self.create().status_code, 400)
            self.assertFalse(self.api.get("/api/v1/payments/account-number/").json()["enabled"])

    def test_transfer_is_credited_once_after_verifying(self):
        from apps.payments.virtual_accounts import credit_transfer
        self.create()
        tx_ref = VirtualAccount.objects.get().tx_ref
        self.flw.txns["9001"] = {"id": 9001, "tx_ref": tx_ref, "status": "successful", "currency": "NGN",
                                 "amount": 5000}
        credit_transfer(9001); credit_transfer(9001)
        self.assertEqual(self.balance(), Decimal("5000"))
        self.assertEqual(ServiceTransaction.objects.filter(internal_reference="VA-TXN-9001").count(), 1)

    def test_two_transfers_same_tx_ref_both_credited_via_webhook(self):
        self.create()
        tx_ref = VirtualAccount.objects.get().tx_ref
        for tid, amt in (("9101", 1000), ("9102", 2500)):
            self.flw.txns[tid] = {"id": int(tid), "tx_ref": tx_ref, "status": "successful", "currency": "NGN",
                                  "amount": amt}
        with mock.patch("apps.payments.services.ProviderFactory.get", return_value=self.flw):
            for tid in ("9101", "9102"):
                body = {"event": "charge.completed", "data": {"id": int(tid), "tx_ref": tx_ref, "status": "successful"}}
                r = APIClient().post("/api/v1/payments/webhook/flutterwave/", data=json.dumps(body),
                                     content_type="application/json", HTTP_VERIF_HASH="hash")
                self.assertEqual(r.status_code, 200)
        self.assertEqual(self.balance(), Decimal("3500"))

    def test_forged_webhook_for_unpaid_transfer_credits_nothing(self):
        self.create()
        tx_ref = VirtualAccount.objects.get().tx_ref
        body = {"event": "charge.completed", "data": {"id": 9999, "tx_ref": tx_ref, "status": "successful",
                                                      "amount": 1000000}}
        with mock.patch("apps.payments.services.ProviderFactory.get", return_value=self.flw):
            APIClient().post("/api/v1/payments/webhook/flutterwave/", data=json.dumps(body),
                             content_type="application/json", HTTP_VERIF_HASH="hash")
        self.assertEqual(self.balance(), Decimal("0"))                  # Flutterwave says it doesn't exist

    def test_sweep_catches_missed_webhooks_and_fee(self):
        from apps.payments.virtual_accounts import sweep
        self.create()
        tx_ref = VirtualAccount.objects.get().tx_ref
        self.flw.txns["9201"] = {"id": 9201, "tx_ref": tx_ref, "status": "successful", "currency": "NGN",
                                 "amount": 10000}
        with override_settings(VIRTUAL_ACCOUNT_FEE_PCT=1, VIRTUAL_ACCOUNT_FEE_CAP=50):
            self.assertEqual(sweep()["credited"], 1)
        self.assertEqual(self.balance(), Decimal("9950"))               # 1% capped at 50
        self.assertEqual(sweep()["credited"], 0)
