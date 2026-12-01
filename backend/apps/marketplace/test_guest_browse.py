"""App Store 5.1.1(v): signed-out visitors can browse; everything else needs an account."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.marketplace.models import Category, Listing


@override_settings(SECURE_SSL_REDIRECT=False)
class GuestBrowseTests(TestCase):
    def setUp(self):
        self.seller = get_user_model().objects.create_user(email="seller.private@example.com",
                                                           password="x-Pass-12345", is_verified=True)
        self.cat = Category.objects.create(name="Phones", slug="phones")
        self.listing = Listing.objects.create(seller=self.seller, category=self.cat, title="iPhone 15",
                                              description="Clean", price=Decimal("900000"))
        self.guest = APIClient()

    def test_guest_can_browse_categories_listings_and_details(self):
        self.assertEqual(self.guest.get("/api/v1/marketplace/categories/").status_code, 200)
        r = self.guest.get("/api/v1/marketplace/listings/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("iPhone 15", r.content.decode())
        d = self.guest.get(f"/api/v1/marketplace/listings/{self.listing.id}/")
        self.assertEqual(d.status_code, 200, d.content)
        self.assertFalse(d.json()["is_owner"])
        self.assertEqual(self.guest.get(f"/api/v1/marketplace/listings/{self.listing.id}/comments/").status_code, 200)

    def test_seller_contact_details_are_never_shown(self):
        body = self.guest.get(f"/api/v1/marketplace/listings/{self.listing.id}/").content.decode()
        self.assertNotIn("seller.private@example.com", body)
        self.assertIn("O.A.M seller", body)

    def test_account_actions_still_need_sign_in(self):
        lid = self.listing.id
        self.assertEqual(self.guest.post(f"/api/v1/marketplace/listings/{lid}/like/").status_code, 401)
        self.assertEqual(self.guest.post(f"/api/v1/marketplace/listings/{lid}/comments/", {"body": "hi"}).status_code, 401)
        self.assertEqual(self.guest.patch(f"/api/v1/marketplace/listings/{lid}/", {"title": "x"}).status_code, 401)
        self.assertEqual(self.guest.delete(f"/api/v1/marketplace/listings/{lid}/").status_code, 401)
        self.assertEqual(self.guest.post("/api/v1/marketplace/listings/create/", {}).status_code, 401)
        self.assertEqual(self.guest.get("/api/v1/marketplace/my-listings/").status_code, 401)
