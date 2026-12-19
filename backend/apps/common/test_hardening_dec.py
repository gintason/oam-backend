"""Second hardening pass: email escaping, public receipts, API docs, webhook scrub."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient


@override_settings(SECURE_SSL_REDIRECT=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class HardeningTests(TestCase):
    def test_notification_email_escapes_user_content(self):
        from apps.notifications.emails import send_notification_email
        u = get_user_model().objects.create_user(email="victim@example.com", password="x-Pass-12345",
                                                 first_name='<a href="https://evil.example">Verify</a>')
        send_notification_email(user=u, title="Money received",
                                body='Note: <a href="https://evil.example/login">Click to verify</a>')
        html = mail.outbox[0].alternatives[0][0]
        self.assertNotIn('<a href="https://evil.example', html)
        self.assertIn("&lt;a href=", html)

    def test_public_receipt_never_shows_an_email(self):
        from apps.wallet.services import WalletService
        from apps.wallet.transfer import TransferService
        U = get_user_model()
        a = U.objects.create_user(email="sender.private@example.com", password="x-Pass-12345")
        U.objects.create_user(email="friend@example.com", password="x-Pass-12345")
        WalletService.credit(WalletService.get_or_create_wallet(a, "NGN"), Decimal("1000"), description="f")
        t = TransferService.send(sender=a, identifier="friend@example.com", amount=Decimal("100"))
        body = APIClient().get(f"/api/v1/receipts/{t.reference}/").content.decode()
        self.assertNotIn("sender.private@example.com", body)
        self.assertNotIn("friend@example.com", body)

    def test_api_docs_are_staff_only_in_production(self):
        r = APIClient().get("/api/schema/")
        self.assertIn(r.status_code, (401, 403))

    def test_old_webhook_secrets_are_scrubbed(self):
        import importlib
        from django.apps import apps as django_apps
        from apps.payments.models import WebhookEvent
        ev = WebhookEvent.objects.create(provider="flutterwave", event_type="charge.completed", external_id="x",
                                         headers={"verif-hash": "THE-SECRET", "content-type": "application/json"})
        mod = importlib.import_module("apps.payments.migrations.0002_redact_stored_webhook_secrets")
        mod.redact(django_apps, None)
        ev.refresh_from_db()
        self.assertEqual(ev.headers["verif-hash"], "[redacted]")
        self.assertEqual(ev.headers["content-type"], "application/json")
