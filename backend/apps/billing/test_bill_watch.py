from decimal import Decimal
from io import StringIO
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from apps.billing.models import Biller, BillOrder
from apps.wallet.services import WalletService


class BillWatchTests(TestCase):
    def test_overview_trace_freeze(self):
        U = get_user_model()
        u = U.objects.create_user(email="b@x.com", password="pw12345678")
        b = Biller.objects.create(category="data", code="AIRTEL", name="Airtel")
        for i in range(6):
            BillOrder.objects.create(user=u, biller=b, category="data", recipient="09118000000",
                                     amount=Decimal("5820"), cost_amount=Decimal("5820"),
                                     reference=f"BILL{i}", status="success")
        out = StringIO(); call_command("bill_watch", stdout=out)
        self.assertIn("CHECK", out.getvalue())
        out = StringIO(); call_command("bill_watch", user="b@x.com", stdout=out)
        self.assertIn("BILL ORDERS", out.getvalue())
        call_command("bill_watch", freeze="b@x.com", stdout=StringIO())
        u.refresh_from_db(); self.assertFalse(u.is_active)
        call_command("bill_watch", unfreeze="b@x.com", stdout=StringIO())
        u.refresh_from_db(); self.assertTrue(u.is_active)
