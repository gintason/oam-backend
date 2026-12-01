"""VTU.ng Partner API v1 adapter — HTTP is mocked; no real calls, no real key."""
import json
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.billing.models import Biller, BillOrder, CustomerVerification
from apps.billing.services import BillingService
from apps.wallet.models import Wallet
from apps.wallet.services import WalletService
from integrations.base.dto import TxnStatus
from integrations.base.exceptions import ProviderError
from integrations.vtu.vtung.adapter import VtuNgAdapter

CFG = {"secret_key": "vtu_sk_test_dummy", "base_url": "https://api.vtu.ng/v1"}


def resp(status, body):
    return SimpleNamespace(status_code=status, content=b"x", json=lambda: body, text=json.dumps(body))


def txn(status="processing", ref="BILL202611100001", **meta):
    return {"message": "ok", "transaction": {
        "reference": ref, "status": {"value": status, "is_final": status != "processing"},
        "amount": {"raw": 100}, "metadata": meta, "failure_reason": None}}


class AdapterTests(TestCase):
    def setUp(self):
        self.a = VtuNgAdapter(CFG)
        p = mock.patch("integrations.vtu.vtung.v1.requests.request")
        self.req = p.start(); self.addCleanup(p.stop)

    def call(self, i=-1):
        args, kw = self.req.call_args_list[i]
        return args[0], args[1], kw

    def test_legacy_used_without_secret_key(self):
        self.assertIsNone(VtuNgAdapter({"username": "u", "password": "p"}).v1)
        self.assertIsNotNone(self.a.v1)

    def test_airtime_maps_9mobile_and_sends_idempotency_key(self):
        self.req.return_value = resp(201, txn())
        r = self.a.purchase(SimpleNamespace(service="airtime", operator="9MOBILE", recipient="08091234567",
                                            amount=Decimal("100"), plan_code="", request_id="BILL-OURREF"))
        method, url, kw = self.call()
        self.assertEqual((method, url), ("POST", "https://api.vtu.ng/v1/bills/airtime"))
        self.assertEqual(kw["json"], {"phone": "08091234567", "network": "t2mobile", "amount": 100})
        self.assertEqual(kw["headers"]["Idempotency-Key"], "BILL-OURREF")
        self.assertEqual(kw["headers"]["Authorization"], "Bearer vtu_sk_test_dummy")
        self.assertEqual((r.status, r.provider_reference), (TxnStatus.PENDING, "BILL202611100001"))

    def test_status_mapping(self):
        rq = SimpleNamespace(service="airtime", operator="MTN", recipient="1", amount=50, plan_code="", request_id="R")
        for code, body, want in [
            (201, txn("completed"), TxnStatus.SUCCESS),
            (201, txn("refunded"), TxnStatus.FAILED),
            (422, {"error": {"code": "insufficient_funds"}}, TxnStatus.FAILED),
            (409, {"error": {"code": "idempotency_request_in_progress"}}, TxnStatus.PENDING),
            (502, {}, TxnStatus.PENDING),
            (401, {"error": {"code": "authentication_failed"}}, TxnStatus.FAILED),
        ]:
            self.req.return_value = resp(code, body)
            self.assertEqual(self.a.purchase(rq).status, want, (code, body))

    def test_electricity_payload_and_token_in_legacy_shape(self):
        self.req.return_value = resp(201, txn("completed", customer_name="JOHN", electricity_token="1234-5678",
                                              electricity_units="12.5"))
        r = self.a.purchase(SimpleNamespace(service="electricity", operator="ikeja-electric", recipient="4501",
                                            amount=Decimal("1000"), plan_code="prepaid", request_id="R2"))
        self.assertEqual(self.call()[2]["json"], {"disco_slug": "ikedc", "meter_number": "4501",
                                                  "meter_type": "prepaid", "amount": 1000})
        self.assertEqual(r.raw["data"]["token"], "1234-5678")
        self.assertEqual(r.raw["data"]["units"], "12.5")
        self.assertEqual(r.raw["data"]["customer_name"], "JOHN")

    def test_betting_and_cable_payloads(self):
        self.req.return_value = resp(201, txn())
        self.a.purchase(SimpleNamespace(service="betting", operator="LiveScoreBet", recipient="123",
                                        amount=Decimal("500"), plan_code="", request_id="R3"))
        self.assertEqual(self.call()[2]["json"], {"provider": "livescorebet", "account_id": "123", "amount": 500})
        self.a.purchase(SimpleNamespace(service="cable", operator="dstv", recipient="7012", amount=0,
                                        plan_code="dstv-compact", request_id="R4"))
        self.assertEqual(self.call()[2]["json"], {"provider": "dstv", "smartcard_number": "7012",
                                                  "subscription_type": "change", "variation_code": "dstv-compact"})
        n = self.req.call_count
        r = self.a.purchase(SimpleNamespace(service="cable", operator="showmax", recipient="1", amount=0,
                                            plan_code="x", request_id="R5"))
        self.assertEqual(r.status, TxnStatus.FAILED)
        self.assertEqual(self.req.call_count, n)                    # nothing sent

    def test_requery_by_our_reference(self):
        self.req.return_value = resp(200, {"data": txn("completed")["transaction"]})
        s = self.a.get_status("BILL-OURREF")
        method, url, kw = self.call()
        self.assertEqual(url, "https://api.vtu.ng/v1/transactions/BILL-OURREF")
        self.assertEqual(kw["params"], {"type": "bill_payment"})
        self.assertEqual(s.status, TxnStatus.SUCCESS)
        self.req.return_value = resp(404, {"error": {"code": "not_found"}})
        with self.assertRaises(ProviderError):
            self.a.get_status("BILL-UNKNOWN")

    def test_data_plans_and_verify(self):
        self.req.return_value = resp(200, {"data": [{"variation_code": "mtn-1gb", "name": "MTN 1GB", "amount": 500}]})
        self.assertEqual(self.a.list_variations("data", "MTN"),
                         [{"variation_id": "mtn-1gb", "name": "MTN 1GB", "price": "500",
                           "reseller_price": "", "validity": ""}])
        self.assertEqual(self.call()[2]["params"], {"network": "mtn"})
        self.req.return_value = resp(200, {"verification": {"customer_name": "ENGR JOHN",
                                                            "minimum_purchase_amount": 500}})
        d = self.a.verify_customer("ikeja-electric", "4501", "prepaid")
        self.assertEqual((d["customer_name"], d["min_purchase_amount"]), ("ENGR JOHN", 500))
        self.assertEqual(self.call()[2]["json"]["disco_slug"], "ikedc")
        self.req.return_value = resp(200, {"validation": {"name": "BETTOR", "min_payable_amount": 100}})
        self.assertEqual(self.a.verify_customer("Bet9ja", "123")["customer_name"], "BETTOR")
        self.req.return_value = resp(422, {"error": {"code": "smartcard_not_found", "message": "Not recognised"}})
        with self.assertRaises(ProviderError):
            self.a.verify_customer("dstv", "000")


@override_settings(SECURE_SSL_REDIRECT=False)
class BillingFlowV1Tests(TestCase):
    """Real BillingService + real adapter, only HTTP mocked."""

    def setUp(self):
        Biller.objects.create(country="NG", category="electricity", code="ikeja-electric", name="IKEDC")
        Biller.objects.create(country="NG", category="airtime", code="MTN", name="MTN")
        self.user = get_user_model().objects.create_user(email="v1@oam.test", password="x-Pass-12345", is_verified=True)
        self.wallet = WalletService.get_or_create_wallet(self.user, "NGN")
        WalletService.credit(self.wallet, Decimal("5000"), description="fund")
        adapter = VtuNgAdapter(CFG)
        for target in ("apps.billing.services.ProviderFactory.get", "apps.billing.webhook_vtung.ProviderFactory.get"):
            p = mock.patch(target, return_value=adapter); p.start(); self.addCleanup(p.stop)
        p = mock.patch("integrations.vtu.vtung.v1.requests.request")
        self.req = p.start(); self.addCleanup(p.stop)

    def balance(self):
        return Wallet.objects.get(pk=self.wallet.pk).cached_balance

    def test_processing_then_webhook_requery_completes_and_collects_token(self):
        cv = CustomerVerification.objects.create(user=self.user, service_id="ikeja-electric",
                                                 customer_id="4501", customer_name="JOHN")
        self.req.return_value = resp(201, txn("processing", ref="BILLV1A"))
        o = BillingService.purchase_electricity(user=self.user, country="NG", code="ikeja-electric",
                                                customer_id="4501", meter_type="prepaid", amount="1000",
                                                verification_id=str(cv.id))
        self.assertEqual(o.status, BillOrder.Status.PROCESSING)
        self.assertEqual(o.provider_reference, "BILLV1A")
        # VTU webhook arrives; we ignore its content and requery by our reference.
        self.req.return_value = resp(200, {"data": txn("completed", ref="BILLV1A",
                                                       electricity_token="1111-2222", electricity_units="9")["transaction"]})
        body = {"event": "transaction.completed", "data": {"reference": "BILLV1A", "status": "completed"}}
        r = APIClient().post("/api/v1/billing/webhook/vtung/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        self.assertEqual(o.status, BillOrder.Status.SUCCESS)
        self.assertEqual(o.token, "1111-2222")
        self.assertIn(f"/transactions/{o.reference}", self.req.call_args_list[-1][0][1])

    def test_refunded_releases_wallet(self):
        self.req.return_value = resp(201, txn("refunded"))
        before = self.balance()
        o = BillingService.purchase(user=self.user, country="NG", category="airtime", code="MTN",
                                    recipient="08031234567", amount="100")
        self.assertEqual(o.status, BillOrder.Status.FAILED)
        self.assertEqual(self.balance(), before)

    def test_unknown_webhook_reference_ignored(self):
        r = APIClient().post("/api/v1/billing/webhook/vtung/",
                             {"event": "transaction.completed", "data": {"reference": "NOPE"}}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.req.call_count, 0)


class BaseUrlGuardTests(TestCase):
    def test_legacy_wp_json_base_is_ignored(self):
        from integrations.vtu.vtung.v1 import VtuNgV1
        self.assertEqual(VtuNgV1({"secret_key": "k", "base_url": "https://vtu.ng/wp-json"}).base,
                         "https://api.vtu.ng/v1")
        self.assertEqual(VtuNgV1({"secret_key": "k", "base_url": "https://sandbox.vtu.ng/v1"}).base,
                         "https://sandbox.vtu.ng/v1")


@override_settings(SECURE_SSL_REDIRECT=False, BILL_CONFIRM_WAIT_SECONDS=3)
class QuickConfirmTests(TestCase):
    """VTU v1 says 'processing' first; the purchase reply should already say success."""

    def setUp(self):
        Biller.objects.create(country="NG", category="airtime", code="MTN", name="MTN")
        self.user = get_user_model().objects.create_user(email="qc@oam.test", password="x-Pass-12345", is_verified=True)
        WalletService.credit(WalletService.get_or_create_wallet(self.user, "NGN"), Decimal("5000"), description="fund")
        adapter = VtuNgAdapter(CFG)
        p = mock.patch("apps.billing.services.ProviderFactory.get", return_value=adapter); p.start(); self.addCleanup(p.stop)
        p = mock.patch("integrations.vtu.vtung.v1.requests.request"); self.req = p.start(); self.addCleanup(p.stop)
        p = mock.patch("time.sleep"); self.sleep = p.start(); self.addCleanup(p.stop)

    def test_processing_then_completed_within_wait(self):
        self.req.side_effect = [resp(201, txn("processing", ref="BQ1")),
                                resp(200, {"data": txn("processing", ref="BQ1")["transaction"]}),
                                resp(200, {"data": txn("completed", ref="BQ1")["transaction"]})]
        o = BillingService.purchase(user=self.user, country="NG", category="airtime", code="MTN",
                                    recipient="08031234567", amount="200")
        self.assertEqual(o.status, BillOrder.Status.SUCCESS)
        self.assertEqual(self.sleep.call_count, 2)

    def test_gives_up_after_budget(self):
        self.req.side_effect = [resp(201, txn("processing", ref="BQ2"))] + \
            [resp(200, {"data": txn("processing", ref="BQ2")["transaction"]})] * 20
        o = BillingService.purchase(user=self.user, country="NG", category="airtime", code="MTN",
                                    recipient="08031234567", amount="200")
        self.assertEqual(o.status, BillOrder.Status.PROCESSING)
        self.assertLessEqual(self.sleep.call_count, 6)


@override_settings(SECURE_SSL_REDIRECT=False)
class AutoRefundUnreachedTests(TestCase):
    """Orders still processing 30+ min that VTU.ng has never heard of are refunded."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        Biller.objects.create(country="NG", category="airtime", code="MTN", name="MTN")
        self.user = get_user_model().objects.create_user(email="ar@oam.test", password="x-Pass-12345", is_verified=True)
        self.wallet = WalletService.get_or_create_wallet(self.user, "NGN")
        WalletService.credit(self.wallet, Decimal("1000"), description="fund")
        self.adapter = VtuNgAdapter(CFG)
        p = mock.patch("apps.billing.services.ProviderFactory.get", return_value=self.adapter); p.start(); self.addCleanup(p.stop)
        p = mock.patch("integrations.vtu.vtung.v1.requests.request"); self.req = p.start(); self.addCleanup(p.stop)
        self.old = timezone.now() - timedelta(minutes=45)

    def make(self, provider_reference="", age_old=True):
        o = BillingService.create_and_hold(user=self.user, country="NG", category="airtime", code="MTN",
                                           recipient="08031234567", amount="200")
        BillOrder.objects.filter(pk=o.pk).update(provider_reference=provider_reference,
                                                 **({"created_at": self.old} if age_old else {}))
        return BillOrder.objects.get(pk=o.pk)

    def balance(self):
        return Wallet.objects.get(pk=self.wallet.pk).cached_balance

    def test_not_found_is_refunded_and_notified(self):
        o = self.make()
        self.assertEqual(self.balance(), Decimal("800"))
        self.req.return_value = resp(404, {"error": {"code": "not_found"}})
        with mock.patch("apps.notifications.services.notify") as n:
            o = BillingService.refund_if_unreached(o)
        self.assertEqual(o.status, BillOrder.Status.FAILED)
        self.assertEqual(self.balance(), Decimal("1000"))
        self.assertTrue(n.called)

    def test_found_completed_is_success_not_refunded(self):
        o = self.make(provider_reference="BILL202611100001")
        self.req.return_value = resp(200, {"data": txn("completed")["transaction"]})
        o = BillingService.refund_if_unreached(o)
        self.assertEqual(o.status, BillOrder.Status.SUCCESS)
        self.assertEqual(self.balance(), Decimal("800"))

    def test_vtu_down_leaves_it(self):
        o = self.make()
        self.req.return_value = resp(503, {"error": {"code": "api_disabled"}})
        o = BillingService.refund_if_unreached(o)
        self.assertEqual(o.status, BillOrder.Status.PROCESSING)
        self.assertEqual(self.balance(), Decimal("800"))

    def test_too_young_and_old_system_orders_untouched(self):
        young = self.make(age_old=False)
        legacy = self.make(provider_reference="6170805")
        legacy2 = self.make(provider_reference=legacy.reference)          # old system echoed our ref
        self.req.return_value = resp(404, {"error": {"code": "not_found"}})
        for o in (young, legacy, legacy2):
            self.assertEqual(BillingService.refund_if_unreached(o).status, BillOrder.Status.PROCESSING)
        self.assertEqual(self.req.call_count, 0)

    def test_sweep_and_wallet_screen(self):
        self.make()
        self.req.return_value = resp(404, {"error": {"code": "not_found"}})
        api = APIClient(); api.force_authenticate(self.user)
        with mock.patch("apps.notifications.services.notify"):
            r = api.get("/api/v1/wallet/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.balance(), Decimal("1000"))
        self.assertEqual(BillOrder.objects.get().status, BillOrder.Status.FAILED)


@override_settings(SECURE_SSL_REDIRECT=False)
class EducationEpinTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="ed@oam.test", password="x-Pass-12345", is_verified=True)
        self.wallet = WalletService.get_or_create_wallet(self.user, "NGN")
        WalletService.credit(self.wallet, Decimal("20000"), description="fund")
        self.api = APIClient(); self.api.force_authenticate(self.user)
        adapter = VtuNgAdapter(CFG)
        p = mock.patch("apps.billing.services.ProviderFactory.get", return_value=adapter); p.start(); self.addCleanup(p.stop)
        p = mock.patch("integrations.vtu.vtung.v1.requests.request"); self.req = p.start(); self.addCleanup(p.stop)

    def balance(self):
        return Wallet.objects.get(pk=self.wallet.pk).cached_balance

    def test_billers_seeded(self):
        self.assertTrue(Biller.objects.filter(category="education", code="jamb").exists())
        self.assertEqual(Biller.objects.filter(category="epin").count(), 4)

    def test_waec_result_checker_returns_pins(self):
        plans = resp(200, {"data": [{"variation_code": "waecdirect", "name": "WAEC Result Checker", "amount": 3500, "fixed_price": True}]})
        done = {"message": "ok", "transaction": {"reference": "BILLE1", "status": {"value": "completed"},
                "metadata": {}, "education_exam_pins": [{"serial": "SN1", "pin": "PIN1"}, {"serial": "SN2", "pin": "PIN2"}]}}
        self.req.side_effect = [plans, resp(201, done)]
        r = self.api.post("/api/v1/billing/purchase/", {"category": "education", "code": "waec", "recipient": "me",
                                                        "variation_id": "waecdirect", "quantity": 2}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["pins"], [{"serial": "SN1", "pin": "PIN1"}, {"serial": "SN2", "pin": "PIN2"}])
        self.assertEqual(Decimal(body["amount"]), Decimal("7000"))
        sent = self.req.call_args_list[1][1]["json"]
        self.assertEqual(sent, {"provider": "waec", "service_type": "result_checker", "variation_code": "waecdirect", "quantity": 2})
        self.assertEqual(self.balance(), Decimal("13000"))

    def test_jamb_requires_verification(self):
        self.req.return_value = resp(200, {"data": [{"variation_code": "utme", "name": "UTME", "amount": 7700}]})
        r = self.api.post("/api/v1/billing/purchase/", {"category": "education", "code": "jamb", "recipient": "12345678901",
                                                        "variation_id": "utme"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.req.return_value = resp(200, {"verification": {"customer_name": "ADA OBI", "profile_id": "12345678901"}})
        r = self.api.post("/api/v1/billing/verify-customer/", {"category": "education", "code": "jamb",
                                                               "customer_id": "12345678901", "variation": "utme"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["customer_name"], "ADA OBI")
        self.assertEqual(self.req.call_args[1]["json"], {"profile_id": "12345678901", "variation_code": "utme"})

    def test_epin_pack_priced_server_side_with_cards(self):
        stock = resp(200, {"stock": {"MTN": {"500": 10}}, "pack_size": 10, "max_packs_per_transaction": 5})
        done = {"message": "ok", "transaction": {"reference": "BILLP1", "status": {"value": "completed"}, "metadata": {},
                "epin_cards": [{"id": "c1", "network": "MTN", "denomination": 500, "pieces_count": 10,
                                "image_url": "data:image/webp;base64,AAAA"}]}}
        self.req.side_effect = [stock, resp(201, done)]
        r = self.api.post("/api/v1/billing/purchase/", {"category": "epin", "code": "MTN", "recipient": "x",
                                                        "plan_code": "500", "quantity": 1, "amount": "1"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        b = r.json()
        self.assertEqual(Decimal(b["amount"]), Decimal("5000"))                     # 10 x 500, not the "1" sent
        self.assertEqual(b["epin_cards"][0]["image_url"], "data:image/webp;base64,AAAA")
        self.assertEqual(self.req.call_args_list[1][1]["json"], {"network": "mtn", "denomination": 500, "quantity": 1})
        lst = self.api.get("/api/v1/billing/orders/").json()
        rows = lst["results"] if isinstance(lst, dict) else lst
        self.assertNotIn("image_url", rows[0]["epin_cards"][0])                      # list stays light

    def test_epin_out_of_stock_and_bad_value(self):
        self.req.return_value = resp(200, {"stock": {"GLO": {"1000": 0}}})
        r = self.api.post("/api/v1/billing/purchase/", {"category": "epin", "code": "GLO", "recipient": "x",
                                                        "plan_code": "1000"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api.post("/api/v1/billing/purchase/", {"category": "epin", "code": "GLO", "recipient": "x",
                                                        "plan_code": "300"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.balance(), Decimal("20000"))

    def test_epin_stock_endpoint_maps_9mobile(self):
        self.req.return_value = resp(200, {"stock": {"T2MOBILE": {"100": 3}}, "pack_size": 10, "max_packs_per_transaction": 5})
        r = self.api.get("/api/v1/billing/epin-stock/")
        self.assertEqual(r.json()["stock"], {"9MOBILE": {"100": 3}})
