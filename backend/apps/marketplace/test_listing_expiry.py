from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.marketplace.models import Category, Listing


class ListingExpiryTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.staff = U.objects.create_user(email="motors@oam.test", password="x-Pass-12345", is_staff=True)
        self.user = U.objects.create_user(email="seller@oam.test", password="x-Pass-12345")
        self.cat = Category.objects.create(name="Cars", slug="cars")

    def make(self, seller, status="active", expired=False):
        l = Listing.objects.create(seller=seller, category=self.cat, title="Item", description="d",
                                   price=Decimal("1000"), status=status)
        if expired:
            Listing.objects.filter(pk=l.pk).update(expires_at=timezone.now() - timedelta(days=1))
        return l

    def test_house_listings_never_expire_and_others_last_90_days(self):
        house = self.make(self.staff)
        theirs = self.make(self.user)
        self.assertGreater(house.expires_at, timezone.now() + timedelta(days=365 * 10))
        self.assertAlmostEqual((theirs.expires_at - timezone.now()).days, 89, delta=1)

    def test_renew_brings_back_expired_active_listings_only(self):
        active = self.make(self.user, expired=True)
        sold = self.make(self.user, status="sold", expired=True)
        house = self.make(self.staff, expired=True)
        call_command("renew_listings", stdout=StringIO())
        for l in (active, sold, house):
            l.refresh_from_db()
        self.assertTrue(active.is_live)
        self.assertEqual(sold.status, "sold")
        self.assertTrue(sold.is_expired)                         # sold items stay down
        self.assertGreater(house.expires_at, timezone.now() + timedelta(days=365 * 10))
