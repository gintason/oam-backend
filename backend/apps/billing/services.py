"""
Bill purchase orchestration (wallet-paid).

Flow:
  1) create order + HOLD funds        (atomic; funds reserved)
  2) call the VTU provider             (outside the DB transaction)
  3) settle:
       SUCCESS  -> CAPTURE  (suspense -> provider)
       FAILED   -> RELEASE  (refund the user)
       PENDING  -> keep the hold; resolve later via requery or webhook

Provider transport errors are treated as PENDING (NOT refunded), because the
airtime may actually have been delivered — requery/webhook determines the truth.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from django.conf import settings
from django.db import transaction

from integrations.base import ProviderFactory
from integrations.base.dto import TxnStatus, VTURequest
from integrations.base.exceptions import ProviderError
from apps.wallet.services import WalletService

from .models import Biller, BillOrder, CustomerVerification


def service_fee(category) -> Decimal:
    """Flat OAM fee the customer pays on top of a bill (cable TV, electricity)."""
    fees = getattr(settings, "BILL_SERVICE_FEES", {}) or {}
    try:
        return Decimal(str(fees.get(category, 0) or 0))
    except Exception:
        return Decimal("0")


def _bill_ref() -> str:
    return f"BILL-{uuid.uuid4().hex[:20]}"


class BillingError(Exception):
    """User-facing billing problem (bad biller, etc.)."""


import logging
logger = logging.getLogger("billing")


def _notify_refund(order) -> None:
    """Tell the customer their money is back. Never raises."""
    try:
        from apps.notifications.services import notify
        notify(order.user, kind="general", title="Purchase refunded",
               body=(f"Your {order.category} purchase of NGN {order.amount:,.0f} for {order.recipient} "
                     "could not be completed, so the money is back in your O.A.M wallet. Please try again."))
    except Exception:                                       # noqa: BLE001
        logger.warning("refund notification failed for %s", order.reference, exc_info=True)

class BillingService:
    # ---------------- catalog ----------------
    @staticmethod
    def list_billers(country="NG", category=None):
        qs = Biller.objects.filter(country=country.upper(), is_active=True)
        if category:
            qs = qs.filter(category=category)
        return qs

    @staticmethod
    def _resolve_biller(country, category, code) -> Biller:
        biller = Biller.objects.filter(
            country=country.upper(), category=category, code=code, is_active=True
        ).first()
        if biller is None:
            raise BillingError(f"Unknown or inactive biller '{code}' for {category}.")
        return biller

    # ---------------- purchase ----------------
    @staticmethod
    def create_and_hold(*, user, country, category, code, recipient, amount,
                        currency="NGN", plan_code="", expected_cost=None) -> BillOrder:
        amount = Decimal(str(amount))
        if str(currency or "").upper() != "NGN":
            # Every VTU.ng service is priced in naira; paying from another
            # currency's wallet would let 1 unit of anything buy ₦1.
            raise BillingError("Bills can only be paid in naira (NGN).")
        biller = BillingService._resolve_biller(country, category, code)
        BillingService._validate_request(user, category, recipient, amount)
        BillingService._check_velocity(user, amount)
        wallet = WalletService.get_or_create_wallet(user, currency)
        with transaction.atomic():
            order = BillOrder.objects.create(
                user=user, biller=biller, category=category, recipient=recipient,
                plan_code=plan_code, amount=amount, currency=currency.upper(),
                pay_with=BillOrder.PayWith.WALLET, wallet=wallet,
                reference=_bill_ref(), status=BillOrder.Status.PENDING,
                request_payload={"recipient": recipient, "amount": str(amount),
                                 "category": category, "biller": code},
                metadata=({"expected_cost": str(expected_cost)} if expected_cost is not None else {}),
            )
            WalletService.hold(wallet, amount, reference=order.reference,
                               description=f"Bill hold {order.reference}",
                               metadata={"order": str(order.id)})
            order.status = BillOrder.Status.PROCESSING
            order.save(update_fields=["status", "updated_at"])
        return order

    @staticmethod
    def _validate_request(user, category, recipient, amount):
        """Sanity checks every bill purchase passes before money is held."""
        import re
        from datetime import timedelta
        from django.conf import settings as dj
        from django.utils import timezone
        if not amount.is_finite() or amount <= 0:
            raise BillingError("Enter a valid amount.")
        cap = Decimal(str(getattr(dj, "BILL_MAX_AMOUNT", 500000) or 0))
        if cap > 0 and amount > cap:
            raise BillingError(f"The most you can pay at once is ₦{cap:,.0f}.")
        if category in ("airtime", "electricity", "betting") and amount != amount.to_integral_value():
            # VTU.ng takes whole naira; kobo would be silently dropped.
            raise BillingError("Enter a whole naira amount (no kobo).")
        if category in ("airtime", "data"):
            digits = re.sub(r"\D", "", str(recipient or ""))
            if not re.fullmatch(r"(0\d{10}|234\d{10})", digits):
                raise BillingError("Enter a valid 11-digit Nigerian phone number.")
        window = int(getattr(dj, "BILL_DUPLICATE_WINDOW_SECONDS", 30) or 0)
        if window and BillOrder.objects.filter(
                user=user, category=category, recipient=recipient, amount=amount,
                created_at__gte=timezone.now() - timedelta(seconds=window),
        ).exclude(status__in=[BillOrder.Status.FAILED, BillOrder.Status.REVERSED]).exists():
            raise BillingError("You just made this exact purchase. Check your transactions before "
                               "trying again (wait a minute if you really want to buy it twice).")

    @staticmethod
    def _check_velocity(user, amount=Decimal("0")):
        """Stop one account buying bills non-stop (abuse / a hijacked account).
        Limits come from settings; staff are exempt."""
        from datetime import timedelta
        from django.conf import settings as dj
        from django.utils import timezone
        if getattr(user, "is_staff", False):
            return
        now = timezone.now()
        mine = BillOrder.objects.filter(user=user)
        per_hour = int(getattr(dj, "BILL_MAX_ORDERS_PER_HOUR", 10))
        per_day = int(getattr(dj, "BILL_MAX_ORDERS_PER_DAY", 30))
        if per_hour and mine.filter(created_at__gte=now - timedelta(hours=1)).count() >= per_hour:
            raise BillingError("You've made a lot of purchases in the last hour. Please try again later.")
        if per_day and mine.filter(created_at__gte=now - timedelta(days=1)).count() >= per_day:
            raise BillingError("You've reached today's purchase limit. Please try again tomorrow "
                               "or contact support to raise it.")
        # Brand-new accounts are where stolen-card fraud happens (fund with a
        # stolen card, turn it into airtime at once, chargeback later). Cap
        # what a new account can spend on bills per day.
        new_days = int(getattr(dj, "BILL_NEW_ACCOUNT_DAYS", 3))
        new_cap = Decimal(str(getattr(dj, "BILL_NEW_ACCOUNT_DAILY_LIMIT", 50000)))
        joined = getattr(user, "date_joined", None)
        if new_days and new_cap > 0 and joined and joined > now - timedelta(days=new_days):
            from django.db.models import Sum
            spent = (mine.filter(created_at__gte=now - timedelta(days=1))
                         .exclude(status__in=["failed", "reversed"])
                         .aggregate(s=Sum("amount"))["s"] or Decimal("0"))
            if spent + Decimal(str(amount or 0)) > new_cap:
                raise BillingError(f"New accounts can spend up to ₦{new_cap:,.0f} a day on bills for the "
                                   f"first {new_days} days. Please try a smaller amount or contact support.")

    @staticmethod
    def _loss_alarm(order, cost):
        """VTU.ng charged us more than the customer paid: freeze the buyer and
        email ops at once. Runs after the money transaction commits."""
        def _fire():
            try:
                from django.conf import settings as dj
                from django.contrib.auth import get_user_model
                from django.core.mail import send_mail
                from apps.payouts.services import _ops_recipients
                get_user_model().objects.filter(pk=order.user_id, is_staff=False).update(is_active=False)
                logger.error("LOSS on bill %s: paid %s, VTU cost %s — user %s frozen",
                             order.reference, order.amount, cost, order.user_id)
                to = _ops_recipients()
                if to:
                    send_mail(
                        f"[O.A.M] ALERT: bill sold below cost — user frozen",
                        (f"Order {order.reference} ({order.category} {order.recipient}, plan {order.plan_code or '-'})\n"
                         f"Customer paid: NGN {order.amount}\nVTU.ng charged: NGN {cost}\n"
                         f"User {order.user_id} has been frozen automatically.\n\n"
                         "Check: python manage.py bill_watch --user <their email>\n"
                         "Unfreeze if it was a mistake: python manage.py bill_watch --unfreeze <email>"),
                        getattr(dj, "DEFAULT_FROM_EMAIL", None), to, fail_silently=True)
            except Exception:
                logger.exception("loss alarm failed for %s", order.reference)
        transaction.on_commit(_fire)

    @staticmethod
    def execute(order: BillOrder) -> BillOrder:
        o = BillingService._execute_once(order)
        return BillingService._confirm_briefly(o)

    @staticmethod
    def _confirm_briefly(o: BillOrder) -> BillOrder:
        """
        VTU.ng's Partner API answers every purchase with "processing" and settles
        a few seconds later. Re-check for a short while so the app can show
        "successful" (and the electricity token) straight away. Anything still
        unsettled afterwards is picked up by the refresh button / sweeper.
        """
        import time
        from django.conf import settings as dj_settings
        budget = float(getattr(dj_settings, "BILL_CONFIRM_WAIT_SECONDS", 3) or 0)
        if budget <= 0 or not o.provider_reference:
            return o
        waited, step = 0.0, 1.5
        while waited < budget:
            needs_token = (o.status == BillOrder.Status.SUCCESS and o.category == "electricity"
                           and (o.meter_type or "").lower() != "postpaid" and not o.token)
            if o.status != BillOrder.Status.PROCESSING and not needs_token:
                break
            time.sleep(step)
            waited += step
            try:
                from .refresh import refresh_order
                o = refresh_order(o)
            except Exception:                       # noqa: BLE001 — never break the purchase reply
                logger.warning("bill %s: quick confirm failed", o.reference, exc_info=True)
                break
        return o

    # ---------------- auto-refund orders that never reached VTU.ng ----------------
    UNREACHED_AFTER_MINUTES = 30

    @staticmethod
    def refund_if_unreached(order: BillOrder) -> BillOrder:
        """
        A bill order still "processing" 30+ minutes after purchase: ask VTU.ng.
          * VTU.ng settled it        -> apply that (success / refunded)
          * VTU.ng has NO record     -> it never reached them: refund the wallet
          * VTU.ng unreachable/other -> leave it; try again later
        Only for orders VTU.ng's Partner API can see: empty provider reference
        or a v1 reference (BILL2026...). Orders from the old VTU.ng system are
        never touched (the new API can't see them, so "not found" means nothing).
        """
        import re
        from datetime import timedelta
        from django.utils import timezone
        from integrations.base.exceptions import ProviderNotFound

        if order.status not in (BillOrder.Status.PENDING, BillOrder.Status.PROCESSING):
            return order
        if order.created_at > timezone.now() - timedelta(minutes=BillingService.UNREACHED_AFTER_MINUTES):
            return order
        ref = (order.provider_reference or "").strip()
        if ref:
            # VTU.ng acknowledged this order (gave us its reference). A later
            # "not found" is then suspicious, not proof it never arrived:
            # settle only on a definite answer, never auto-refund.
            if not re.match(r"^BILL\d", ref):
                return order                                # old-system order
            try:
                result = ProviderFactory.get("vtu").get_status(order.reference)
            except Exception:                               # noqa: BLE001 — retry later / staff check
                return order
            return BillingService._apply(order, result.status, result.raw,
                                         provider_reference=result.provider_reference or None)
        provider = ProviderFactory.get("vtu")
        if not getattr(provider, "v1", None):
            return order                                    # only the v1 API can say "not found"
        try:
            result = provider.get_status(order.reference)
        except ProviderNotFound:
            o = BillingService._apply(order, TxnStatus.FAILED,
                                      {"note": "auto-refund: VTU.ng has no record of this order"})
            if o.status == BillOrder.Status.FAILED:
                logger.warning("bill %s auto-refunded (never reached VTU.ng)", o.reference)
                _notify_refund(o)
            return o
        except ProviderError:
            return order                                    # VTU.ng down: retry later
        return BillingService._apply(order, result.status, result.raw,
                                     provider_reference=result.provider_reference or None)

    @staticmethod
    def sweep_unreached(*, user=None, limit=50) -> dict:
        """Run refund_if_unreached over old processing orders (optionally one user's)."""
        from datetime import timedelta
        from django.utils import timezone
        cutoff = timezone.now() - timedelta(minutes=BillingService.UNREACHED_AFTER_MINUTES)
        qs = BillOrder.objects.filter(status__in=[BillOrder.Status.PENDING, BillOrder.Status.PROCESSING],
                                      created_at__lte=cutoff,
                                      created_at__gte=timezone.now() - timedelta(days=30))
        if user is not None:
            qs = qs.filter(user=user)
        stats = {"checked": 0, "refunded": 0, "settled": 0}
        for o in qs.order_by("created_at")[:limit]:
            stats["checked"] += 1
            try:
                after = BillingService.refund_if_unreached(o)
            except Exception:                               # noqa: BLE001 — one bad order can't stop the rest
                logger.warning("bill %s: unreached sweep failed", o.reference, exc_info=True)
                continue
            if after.status == BillOrder.Status.FAILED and "auto-refund" in str((after.response_payload or {}).get("resolve", "")):
                stats["refunded"] += 1
            elif after.status not in (BillOrder.Status.PENDING, BillOrder.Status.PROCESSING):
                stats["settled"] += 1
        return stats

    @staticmethod
    def _execute_once(order: BillOrder) -> BillOrder:
        provider = ProviderFactory.get("vtu")
        result, error = None, None
        try:
            md = order.metadata or {}
            provider_amount = Decimal(str(md.get("provider_amount") or md.get("betting_amount") or order.amount))
            result = provider.purchase(VTURequest(
                service=order.category, operator=order.biller.code,
                recipient=order.recipient, amount=provider_amount,
                plan_code=order.plan_code, request_id=order.reference,
                quantity=int(md.get("quantity") or 1), profile_id=str(md.get("profile_id") or ""),
            ))
        except ProviderError as exc:
            error = str(exc)      # transport/unknown -> treat as PENDING (keep hold)

        with transaction.atomic():
            o = BillOrder.objects.select_for_update().get(pk=order.pk)
            if o.status in (BillOrder.Status.SUCCESS, BillOrder.Status.FAILED,
                            BillOrder.Status.REVERSED):
                return o
            o.provider = provider.provider_key
            if result is None:
                o.status = BillOrder.Status.PROCESSING          # keep hold; resolve later
                o.response_payload = {"error": error}
            elif result.status == TxnStatus.SUCCESS:
                BillingService._capture(o, result.raw)
                o.status = BillOrder.Status.SUCCESS
                o.provider_reference = result.provider_reference
                o.response_payload = result.raw
            elif result.status == TxnStatus.PENDING:
                o.status = BillOrder.Status.PROCESSING
                o.provider_reference = result.provider_reference
                o.response_payload = result.raw
            else:  # FAILED
                BillingService._release(o)
                o.status = BillOrder.Status.FAILED
                o.response_payload = result.raw
            o.save(update_fields=["status", "provider", "provider_reference",
                                  "response_payload", "cost_amount", "revenue_amount",
                                  "customer_name", "token", "units", "updated_at"])
        return o

    @staticmethod
    def data_variations(country, code):
        """Live data bundles for a network (fetched from the provider each call)."""
        BillingService._resolve_biller(country, "data", code)
        provider = ProviderFactory.get("vtu")
        lister = getattr(provider, "list_variations", None)
        return lister("data", code) if lister else []

    @staticmethod
    def _data_plan(country, code, variation_id):
        BillingService._resolve_biller(country, "data", code)
        provider = ProviderFactory.get("vtu")
        lister = getattr(provider, "list_variations", None)
        variations = lister("data", code) if lister else []
        match = next((v for v in variations if str(v.get("variation_id")) == str(variation_id)), None)
        if match is None:
            raise BillingError("Unknown or unavailable data plan.")
        try:
            amount = Decimal(str(match["price"]).replace(",", ""))         # retail (user pays)
        except Exception:
            raise BillingError("Could not determine the price of this data plan.")
        if amount <= 0:
            raise BillingError("Invalid data plan price.")
        return match, amount

    @staticmethod
    def data_plan_price(country, code, variation_id) -> Decimal:
        return BillingService._data_plan(country, code, variation_id)[1]

    @staticmethod
    def purchase_data(*, user, country, code, recipient, variation_id, currency="NGN") -> BillOrder:
        """Price is looked up SERVER-SIDE from the live catalog (tamper-proof)."""
        match, amount = BillingService._data_plan(country, code, variation_id)
        # our cost to VTU (reseller price) -> becomes the capture cost, so the
        # retail/reseller spread is booked as OAM revenue.
        expected_cost = None
        reseller = match.get("reseller_price")
        if reseller not in (None, ""):
            try:
                rc = Decimal(str(reseller).replace(",", ""))
                if 0 < rc <= amount:
                    expected_cost = rc
            except Exception:
                expected_cost = None
        order = BillingService.create_and_hold(
            user=user, country=country, category="data", code=code,
            recipient=recipient, amount=amount, currency=currency,
            plan_code=str(variation_id), expected_cost=expected_cost,
        )
        return BillingService.execute(order)

    @staticmethod
    def _extract_details(order, raw):
        """
        Pull customer_name / token / units from a provider response onto the order.

        VTU returns these in DIFFERENT places depending on the call:
          * purchase response        -> data.token / data.units
          * requery (still pending)  -> data.token is null, and the RESOLVED
                                        result is nested under `resolve`:
                                        resolve.data.meta_data.electricity_token
        So we check every known location, most-specific first.
        """
        raw = raw or {}
        data = raw.get("data", {}) or {}
        resolve = (raw.get("resolve", {}) or {}).get("data", {}) or {}
        meta = resolve.get("meta_data", {}) or {}

        name = (meta.get("customer_name") or resolve.get("customer_name")
                or data.get("customer_name"))
        if name:
            order.customer_name = str(name)[:160]

        token = (meta.get("electricity_token") or meta.get("token")
                 or resolve.get("token") or data.get("token"))
        if token:
            order.token = str(token)[:64]

        units = (meta.get("units") or meta.get("electricity_units")
                 or resolve.get("units") or data.get("units"))
        if units not in (None, ""):
            order.units = str(units)[:32]

    # ---------------- customer verification (cable / electricity) ----------------
    @staticmethod
    def verify_customer(*, user, country, category, code, customer_id, variation=None):
        biller = BillingService._resolve_biller(country, category, code)
        provider = ProviderFactory.get("vtu")
        verifier = getattr(provider, "verify_customer", None)
        if verifier is None:
            raise BillingError("Verification is not supported by the current provider.")
        try:
            details = verifier(biller.code, customer_id, variation)
        except ProviderError as exc:
            raise BillingError(str(exc))
        name = details.get("customer_name")
        if not name:
            raise BillingError("Could not verify this customer.")
        cv = CustomerVerification.objects.create(
            user=user, service_id=biller.code, customer_id=str(customer_id),
            variation=variation or "", customer_name=name, data=details,
        )
        return {"verification_id": str(cv.id), "customer_name": name, "details": details}

    @staticmethod
    def _require_verification(user, service_id, customer_id, verification_id):
        cv = CustomerVerification.objects.filter(
            id=verification_id, user=user, service_id=service_id,
            customer_id=str(customer_id),
        ).first()
        if cv is None:
            raise BillingError("Please verify the customer before paying.")
        if not cv.is_fresh():
            raise BillingError("Verification expired. Please verify again.")
        return cv

    # ---------------- cable ----------------
    @staticmethod
    def tv_variations(country, code):
        BillingService._resolve_biller(country, "cable", code)
        provider = ProviderFactory.get("vtu")
        lister = getattr(provider, "list_variations", None)
        return lister("cable", code) if lister else []

    @staticmethod
    def purchase_cable(*, user, country, code, customer_id, variation_id,
                       verification_id, currency="NGN") -> BillOrder:
        biller = BillingService._resolve_biller(country, "cable", code)
        cv = BillingService._require_verification(user, biller.code, customer_id, verification_id)
        provider = ProviderFactory.get("vtu")
        lister = getattr(provider, "list_variations", None)
        variations = lister("cable", code) if lister else []
        match = next((v for v in variations if str(v.get("variation_id")) == str(variation_id)), None)
        if match is None:
            raise BillingError("Unknown or unavailable cable package.")
        try:
            amount = Decimal(str(match["price"]).replace(",", ""))
        except Exception:
            raise BillingError("Could not determine the package price.")
        expected_cost = None
        reseller = match.get("reseller_price")
        if reseller not in (None, ""):
            try:
                rc = Decimal(str(reseller).replace(",", ""))
                if 0 < rc <= amount:
                    expected_cost = rc
            except Exception:
                expected_cost = None
        fee = service_fee("cable")
        order = BillingService.create_and_hold(
            user=user, country=country, category="cable", code=code,
            recipient=str(customer_id), amount=amount + fee, currency=currency,
            plan_code=str(variation_id), expected_cost=expected_cost or amount,
        )
        order.customer_name = cv.customer_name
        order.metadata = {**(order.metadata or {}), "provider_amount": str(amount), "fee": str(fee)}
        order.save(update_fields=["customer_name", "metadata", "updated_at"])
        return BillingService.execute(order)

    # ---------------- electricity ----------------
    @staticmethod
    def purchase_electricity(*, user, country, code, customer_id, meter_type, amount,
                             verification_id, currency="NGN") -> BillOrder:
        biller = BillingService._resolve_biller(country, "electricity", code)
        cv = BillingService._require_verification(user, biller.code, customer_id, verification_id)
        try:
            amount = Decimal(str(amount).replace(",", ""))
        except Exception:
            raise BillingError("Invalid amount.")
        if amount <= 0:
            raise BillingError("Amount must be positive.")
        # honour min/max from the verification if present
        details = cv.data or {}
        mn = details.get("min_purchase_amount")
        mx = details.get("max_purchase_amount")
        if mn and amount < Decimal(str(mn)):
            raise BillingError(f"Minimum purchase for this meter is {mn}.")
        if mx and amount > Decimal(str(mx)):
            raise BillingError(f"Maximum purchase for this meter is {mx}.")
        fee = service_fee("electricity")
        order = BillingService.create_and_hold(
            user=user, country=country, category="electricity", code=code,
            recipient=str(customer_id), amount=amount + fee, currency=currency,
            plan_code=str(meter_type),   # prepaid / postpaid -> VTU variation_id
            expected_cost=amount,
        )
        order.meter_type = str(meter_type)
        order.customer_name = cv.customer_name
        order.metadata = {**(order.metadata or {}), "provider_amount": str(amount), "fee": str(fee)}
        order.save(update_fields=["meter_type", "customer_name", "metadata", "updated_at"])
        return BillingService.execute(order)

    @staticmethod
    def purchase_betting(*, user, code, customer_id, amount, verification_id,
                         currency="NGN") -> BillOrder:
        """Fund a betting account. The user pays amount + the betting service fee
        (BILL_SERVICE_FEES["betting"], ₦0 by default); the account gets `amount`."""
        biller = BillingService._resolve_biller("NG", "betting", code)
        cv = BillingService._require_verification(user, biller.code, customer_id, verification_id)
        try:
            amount = Decimal(str(amount).replace(",", ""))
        except Exception:
            raise BillingError("Invalid amount.")
        if amount < Decimal("100"):
            raise BillingError("Minimum funding is ₦100.")
        if amount > Decimal("100000"):
            raise BillingError("Maximum funding is ₦100,000.")
        fee = service_fee("betting")
        total = amount + fee
        order = BillingService.create_and_hold(
            user=user, country="NG", category="betting", code=code,
            recipient=str(customer_id), amount=total, currency=currency,
        )
        order.cost_amount = amount
        order.revenue_amount = fee
        order.customer_name = cv.customer_name
        md = dict(order.metadata or {})
        md.update({"betting_amount": str(amount), "fee": str(fee), "service_id": biller.code})
        order.metadata = md
        order.save(update_fields=["cost_amount", "revenue_amount", "customer_name",
                                  "metadata", "updated_at"])
        return BillingService.execute(order)

    # ---------------- education (WAEC / JAMB) ----------------
    @staticmethod
    def _v1_provider():
        provider = ProviderFactory.get("vtu")
        if not getattr(provider, "v1", None):
            raise BillingError("This service is not available right now.")
        return provider

    @staticmethod
    def education_plans(country, code):
        BillingService._resolve_biller(country, "education", code)
        return BillingService._v1_provider().list_variations("education", code)

    @staticmethod
    def purchase_education(*, user, country, code, variation_id, quantity=1, recipient="",
                           verification_id=None, currency="NGN") -> BillOrder:
        """WAEC result checker / registration or JAMB. Price comes from the live catalog."""
        biller = BillingService._resolve_biller(country, "education", code)
        quantity = int(quantity or 1)
        if not 1 <= quantity <= 5:
            raise BillingError("You can buy 1 to 5 at a time.")
        plans = BillingService.education_plans(country, code)
        match = next((p for p in plans if str(p.get("variation_id")) == str(variation_id)), None)
        if match is None:
            raise BillingError("Unknown or unavailable exam type.")
        try:
            unit = Decimal(str(match["price"]).replace(",", ""))
        except Exception:
            raise BillingError("Could not determine the price.")
        if unit <= 0:
            raise BillingError("Invalid price.")
        profile_id, customer_name = "", ""
        if biller.code.lower() == "jamb":
            if not recipient:
                raise BillingError("Enter the JAMB profile ID.")
            cv = BillingService._require_verification(user, biller.code, recipient, verification_id)
            profile_id, customer_name = str(recipient), cv.customer_name
        provider_amount = unit * quantity
        fee = service_fee("education")
        order = BillingService.create_and_hold(
            user=user, country=country, category="education", code=code,
            recipient=str(recipient or match.get("name") or code)[:64], amount=provider_amount + fee,
            currency=currency, plan_code=str(variation_id), expected_cost=provider_amount,
        )
        order.customer_name = customer_name
        order.metadata = {**(order.metadata or {}), "provider_amount": str(provider_amount), "fee": str(fee),
                          "quantity": quantity, "profile_id": profile_id, "plan_name": match.get("name", "")}
        order.save(update_fields=["customer_name", "metadata", "updated_at"])
        return BillingService.execute(order)

    # ---------------- ePIN (recharge card packs) ----------------
    EPIN_DENOMINATIONS = (100, 200, 500, 1000)

    @staticmethod
    def epin_stock():
        return BillingService._v1_provider().v1.epin_stock()

    @staticmethod
    def purchase_epin(*, user, country, code, denomination, quantity=1, currency="NGN") -> BillOrder:
        """Packs of 10 printable recharge cards. Charged at face value (10 x denomination x packs)."""
        BillingService._resolve_biller(country, "epin", code)
        try:
            denomination = int(Decimal(str(denomination)))
        except Exception:
            raise BillingError("Choose a card value.")
        if denomination not in BillingService.EPIN_DENOMINATIONS:
            raise BillingError("Card value must be 100, 200, 500 or 1000.")
        quantity = int(quantity or 1)
        if not 1 <= quantity <= 5:
            raise BillingError("You can buy 1 to 5 packs at a time.")
        stock = (BillingService.epin_stock() or {}).get("stock") or {}
        net = {"9MOBILE": "T2MOBILE"}.get(code.upper(), code.upper())
        avail = (stock.get(net) or {}).get(str(denomination))
        if avail is not None and int(avail) < quantity:
            raise BillingError("Not enough cards of that value in stock right now. Try another value.")
        amount = Decimal(denomination * 10 * quantity)
        fee = service_fee("epin")
        order = BillingService.create_and_hold(
            user=user, country=country, category="epin", code=code,
            recipient=f"{quantity} pack(s) of 10", amount=amount + fee, currency=currency,
            plan_code=str(denomination), expected_cost=amount,
        )
        order.metadata = {**(order.metadata or {}), "provider_amount": str(amount), "fee": str(fee),
                          "quantity": quantity}
        order.save(update_fields=["metadata", "updated_at"])
        return BillingService.execute(order)

    # The generic purchase() takes the customer's amount as the price, so it is
    # only for airtime (where the amount IS the product). Everything else has
    # its own method that prices or verifies on the server.
    GENERIC_OK = ("airtime",)

    @staticmethod
    def purchase(**kwargs) -> BillOrder:
        if kwargs.get("category") not in BillingService.GENERIC_OK:
            raise BillingError("This service can't be bought with a custom amount.")
        return BillingService.execute(BillingService.create_and_hold(**kwargs))

    # ---------------- resolve pending (requery / webhook) ----------------
    @staticmethod
    def poll(order: BillOrder) -> BillOrder:
        """Requery the provider for a still-processing order and settle it."""
        provider = ProviderFactory.get("vtu")
        try:
            result = provider.get_status(order.reference)
        except ProviderError:
            return order      # leave as-is; try again later
        return BillingService._apply(order, result.status, result.raw,
                                     provider_reference=result.provider_reference)

    @staticmethod
    def apply_provider_status(request_id: str, provider_status: str, raw=None) -> BillOrder | None:
        """Used by the webhook. Maps VTU status strings and settles idempotently."""
        order = BillOrder.objects.filter(reference=request_id).first()
        if order is None:
            return None
        mapped = (TxnStatus.SUCCESS if provider_status in ("completed-api", "completed")
                  else TxnStatus.FAILED if provider_status in ("refunded", "failed", "cancelled")
                  else TxnStatus.PENDING)
        return BillingService._apply(order, mapped, raw or {})

    # ---------------- internal settle helpers ----------------
    @staticmethod
    def _cost_from_raw(raw, fallback):
        """Read the provider's real charge (VTU 'amount_charged') to book margin."""
        from decimal import Decimal
        data = (raw or {}).get("data", {}) or {}
        charged = data.get("amount_charged")
        if charged in (None, ""):
            return fallback
        try:
            return Decimal(str(charged).replace(",", ""))
        except Exception:
            return fallback

    @staticmethod
    def _capture(order, raw=None):
        from decimal import Decimal as _D
        fallback = order.amount
        exp = (order.metadata or {}).get("expected_cost")
        if exp:
            try:
                fallback = _D(str(exp))
            except Exception:
                fallback = order.amount
        cost = BillingService._cost_from_raw(raw, fallback)
        BillingService._extract_details(order, raw)
        WalletService.capture(order.currency, order.amount, cost=cost,
                              reference=order.reference, counterpart_code="provider:vtu",
                              description=f"Bill capture {order.reference}",
                              metadata={"order": str(order.id)})
        order.cost_amount = cost
        order.revenue_amount = order.amount - cost
        if cost > order.amount + Decimal("1"):
            BillingService._loss_alarm(order, cost)
        try:
            from apps.referrals.hooks import settle_referral
            settle_referral(user=order.wallet.user, oam_profit=order.revenue_amount,
                            currency=order.currency, source_reference=order.reference)
        except Exception:
            pass

    @staticmethod
    def _release(order):
        WalletService.release(order.wallet, order.amount, reference=order.reference,
                              description=f"Bill refund {order.reference}",
                              metadata={"order": str(order.id)})

    @staticmethod
    @transaction.atomic
    def _apply(order, mapped_status, raw, provider_reference=None) -> BillOrder:
        o = BillOrder.objects.select_for_update().get(pk=order.pk)
        if o.status in (BillOrder.Status.SUCCESS, BillOrder.Status.FAILED,
                        BillOrder.Status.REVERSED):
            return o
        if mapped_status == TxnStatus.SUCCESS:
            BillingService._capture(o, raw)
            o.status = BillOrder.Status.SUCCESS
        elif mapped_status == TxnStatus.FAILED:
            BillingService._release(o)
            o.status = BillOrder.Status.FAILED
        else:
            o.status = BillOrder.Status.PROCESSING
        if provider_reference:
            o.provider_reference = provider_reference
        if raw:
            o.response_payload = {**(o.response_payload or {}), "resolve": raw}
        o.save(update_fields=["status", "provider_reference", "response_payload",
                              "cost_amount", "revenue_amount", "customer_name",
                              "token", "units", "updated_at"])
        return o
