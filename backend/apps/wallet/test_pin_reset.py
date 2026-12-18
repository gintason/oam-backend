"""Forgot PIN: email code -> new PIN; lockout lifted; outflows pause after a reset."""
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.wallet.services import WalletService


@override_settings(SECURE_SSL_REDIRECT=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PinResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="chika@example.com", password="x-Pass-12345",
                                                         is_verified=True)
        self.user.set_transaction_pin("1111"); self.user.save()
        self.api = APIClient(); self.api.force_authenticate(self.user)

    def request_code(self):
        with mock.patch("apps.accounts.otp._generate_code", return_value="246810"):
            return self.api.post("/api/v1/wallet/pin/reset/request/")

    def test_reset_with_emailed_code(self):
        r = self.request_code()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["sent_to"], "ch***@example.com")
        self.assertTrue(any("246810" in m.subject for m in mail.outbox))
        bad = self.api.post("/api/v1/wallet/pin/reset/confirm/", {"code": "000000", "pin": "2222"})
        self.assertEqual(bad.status_code, 400)
        ok = self.api.post("/api/v1/wallet/pin/reset/confirm/", {"code": "246810", "pin": "2222"})
        self.assertEqual(ok.status_code, 200, ok.content)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_transaction_pin("2222"))
        self.assertIsNotNone(self.user.pin_reset_at)
        # a code works once
        again = self.api.post("/api/v1/wallet/pin/reset/confirm/", {"code": "246810", "pin": "3333"})
        self.assertEqual(again.status_code, 400)

    def test_reset_lifts_a_pin_lockout(self):
        for _ in range(5):
            self.user.check_transaction_pin("9999")
        self.request_code()
        self.api.post("/api/v1/wallet/pin/reset/confirm/", {"code": "246810", "pin": "2222"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_transaction_pin("2222"))     # not locked any more

    @override_settings(PIN_RESET_COOLDOWN_HOURS=6)
    def test_transfers_pause_after_a_reset_but_bills_dont(self):
        from apps.wallet.transfer import TransferError, TransferService
        WalletService.credit(WalletService.get_or_create_wallet(self.user, "NGN"), Decimal("5000"), description="f")
        get_user_model().objects.create_user(email="friend@example.com", password="x-Pass-12345")
        self.request_code()
        self.api.post("/api/v1/wallet/pin/reset/confirm/", {"code": "246810", "pin": "2222"})
        self.user.refresh_from_db()
        with self.assertRaises(TransferError):
            TransferService.send(sender=self.user, identifier="friend@example.com", amount=Decimal("100"))
        from apps.wallet.limits import pin_cooldown_error
        self.assertIn("bills", pin_cooldown_error(self.user))
