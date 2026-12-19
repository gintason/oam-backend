"""
Security: webhook headers used to be stored as received, including Flutterwave's
`verif-hash` (which IS the webhook secret) and signatures. Redact them in the
rows saved before the fix. Data-only; safe to run on live data.
"""
from django.db import migrations

SENSITIVE = {"verif-hash", "x-paystack-signature", "x-vtu-signature-256", "authorization",
             "cookie", "x-api-key", "x-queue-key", "x-cron-secret"}


def redact(apps, schema_editor):
    WebhookEvent = apps.get_model("payments", "WebhookEvent")
    for ev in WebhookEvent.objects.exclude(headers={}).only("id", "headers").iterator():
        h = ev.headers or {}
        if any(str(k).lower() in SENSITIVE and v != "[redacted]" for k, v in h.items()):
            ev.headers = {k: ("[redacted]" if str(k).lower() in SENSITIVE else v) for k, v in h.items()}
            ev.save(update_fields=["headers"])


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]
    operations = [migrations.RunPython(redact, migrations.RunPython.noop)]
