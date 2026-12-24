"""
Funding orchestration.

initialize(): create a PENDING ServiceTransaction and ask the gateway to start
a charge (returns an authorization URL the user pays at).

settle(): idempotently move the transaction to SUCCESS/FAILED. On success it
credits the wallet through WalletService with an idempotency key, so a duplicate
webhook + a client-side verify can BOTH call settle and the wallet is credited
exactly once.
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal, ROUND_CEILING

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from integrations.base import ProviderFactory
from integrations.base.dto import TxnStatus
from apps.wallet.services import WalletService

from .models import ServiceTransaction, WebhookEvent
import logging
logger = logging.getLogger("payments")


def _funding_ref() -> str:
    return f"FUND-{uuid.uuid4().hex[:20]}"


# Paystack NGN pricing: 1.5% + ₦100, the ₦100 flat waived below ₦2,500, fee capped at ₦2,000.
# Gross-up so that AFTER Paystack's fee the reserve nets the customer's intended deposit —
# i.e. the customer bears the fee at checkout and receives 100% of their deposit in-wallet.
_PS_PCT = Decimal("0.015")
_PS_FLAT = Decimal("100")
_PS_CAP = Decimal("2000")
_PS_FLAT_THRESHOLD = Decimal("2500")


def paystack_gross_up(net: Decimal) -> Decimal:
    """Amount to charge so the settled value equals `net` after Paystack's fee."""
    net = Decimal(str(net))
    if net <= 0:
        return net
    gross_with_flat = (net + _PS_FLAT) / (Decimal("1") - _PS_PCT)
    if gross_with_flat >= _PS_FLAT_THRESHOLD:
        gross = gross_with_flat
    else:
        gross = net / (Decimal("1") - _PS_PCT)   # flat waived for small charges
    if (gross - net) > _PS_CAP:                    # fee is capped
        gross = net + _PS_CAP
    return gross.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def revenue_split(gateway) -> dict:
    """
    Extra charge arguments for a payment that is purely OAM income (seller and
    artisan upgrades, job plans): on Paystack it settles in full to the revenue
    subaccount, which also bears the Paystack fee. Empty for any other gateway,
    or when no revenue subaccount is configured.
    """
    code = getattr(settings, "PAYSTACK_REVENUE_SUBACCOUNT_CODE", "") or ""
    if not code or getattr(gateway, "provider_key", "") != "paystack":
        return {}
    return {"subaccount": code, "transaction_charge": 0, "bearer": "subaccount"}


class FundingService:
    @staticmethod
    @transaction.atomic
    def initialize(user, amount: Decimal, currency: str, *, provider_key=None, callback_url=None,
                   subaccount=None, transaction_charge=None, bearer=None,
                   settle_amount: Decimal | None = None,
                   settle_currency: str | None = None):
        """
        Create a PENDING funding transaction and open a gateway charge.

        `currency`/`amount` are what the CARD is charged. By default the wallet
        is credited the same; pass `settle_amount`/`settle_currency` to
        decouple — the airtime flow charges USD/GBP/EUR but credits NGN.

        The Paystack deposit-subaccount gross-up is only applied to an NGN
        charge on Paystack; it models Paystack's fee schedule and would
        overcharge a foreign-currency or Flutterwave charge.
        """
        charge_ccy = currency.upper()
        settle_ccy = (settle_currency or charge_ccy).upper()
        settle_amt = Decimal(str(settle_amount)) if settle_amount is not None else amount

        wallet = WalletService.get_or_create_wallet(user, settle_ccy)
        gateway = ProviderFactory.get("payments", provider_key)
        reference = _funding_ref()

        meta = {
            "user_id": str(user.id),
            "charge_currency": charge_ccy,
            "charge_amount": str(amount),
            "settle_currency": settle_ccy,
            "settle_amount": str(settle_amt),
        }

        txn = ServiceTransaction.objects.create(
            user=user, service_type=ServiceTransaction.Service.WALLET_FUND,
            provider=gateway.provider_key, status=ServiceTransaction.Status.PENDING,
            amount=amount, currency=charge_ccy,
            internal_reference=reference, idempotency_key=reference, wallet=wallet,
            request_payload={"amount": str(amount), "currency": charge_ccy},
            metadata=meta,
        )

        # The customer pays EXACTLY the amount they entered — no Paystack-fee gross-up.
        # Deposits are customer money: they stay in OAM's MAIN Paystack balance, which
        # is what withdrawals and bank transfers are paid from. (They used to be routed
        # to a subaccount that settled straight to a bank account, leaving nothing in
        # Paystack to pay withdrawals with.)
        charge_amount = amount

        # Naira wallet funding on Flutterwave: offer bank transfer and USSD as well as card.
        if gateway.provider_key == "flutterwave" and charge_ccy == "NGN":
            from django.conf import settings as dj_settings
            meta = {**meta, "payment_options": getattr(dj_settings, "FLUTTERWAVE_WALLET_PAYMENT_OPTIONS", "card")}

        init = gateway.initialize_charge(
            amount=charge_amount, currency=charge_ccy,
            email=user.email or f"{user.id}@no-email.oam",
            reference=reference, metadata=meta,
            callback_url=callback_url,
            subaccount=subaccount, transaction_charge=transaction_charge, bearer=bearer,
        )
        txn.provider_reference = init.provider_reference
        txn.response_payload = init.raw
        txn.status = ServiceTransaction.Status.PROCESSING
        txn.save(update_fields=["provider_reference", "response_payload", "status", "updated_at"])
        return txn, init

    @staticmethod
    @transaction.atomic
    def settle(reference: str, *, verified_status: str | None = None, raw: dict | None = None):
        """
        Idempotently settle a funding transaction.

        Before crediting, cross-checks the gateway's reported amount and
        currency against the initiated record. A mismatch (tampered webhook,
        unexpected FX move, or a payload from a different transaction) is
        logged and the transaction is left in PROCESSING for investigation.
        """
        txn = (ServiceTransaction.objects
               .select_for_update()
               .filter(internal_reference=reference).first())
        if txn is None:
            return None
        if txn.status == ServiceTransaction.Status.SUCCESS:
            return txn

        status_val = verified_status
        if status_val is None:
            gateway = ProviderFactory.get("payments", txn.provider)
            try:
                result = gateway.verify_charge(txn.provider_reference or reference)
            except Exception as exc:  # noqa: BLE001
                if not _gateway_has_no_such_charge(exc):
                    raise
                # The customer opened the checkout but never paid. After a day,
                # close it, so abandoned checkouts don't crowd out real payments
                # in the re-checks. (`reconcile_payments --include-failed` can
                # still re-check them.)
                if txn.created_at < timezone.now() - ABANDONED_AFTER:
                    txn.status = ServiceTransaction.Status.FAILED
                    txn.response_payload = {**(txn.response_payload or {}),
                                            "settle": {"abandoned": True, "gateway": str(exc)[:200]}}
                    txn.save(update_fields=["status", "response_payload", "updated_at"])
                return txn
            status_val, raw = result.status, result.raw

        # Cross-check amount + currency when the gateway reported success.
        if status_val == TxnStatus.SUCCESS and isinstance(raw, dict):
            d = raw.get("data", raw) or {}
            reported_ccy = str(d.get("currency", "")).upper()
            if reported_ccy and reported_ccy != txn.currency.upper():
                logger.error("settle %s: currency mismatch gateway=%s txn=%s",
                             reference, reported_ccy, txn.currency)
                return txn
            paid = _reported_paid(txn.provider, d)
            # Underpayment is refused. Paying MORE is normal: with "pass fees to
            # customer" on, Paystack charges e.g. ₦507.62 for a ₦500 deposit.
            if paid is not None and paid < txn.amount:
                logger.error("settle %s: amount mismatch gateway=%s txn=%s",
                             reference, paid, txn.amount)
                return txn

        if status_val == TxnStatus.SUCCESS:
            meta = txn.metadata or {}
            credit_amount = Decimal(str(meta.get("settle_amount") or txn.amount))
            credit_currency = (meta.get("settle_currency") or txn.currency).upper()

            if txn.wallet is None or txn.wallet.currency != credit_currency:
                txn.wallet = WalletService.get_or_create_wallet(txn.user, credit_currency)

            journal = WalletService.credit(
                txn.wallet, credit_amount,
                source_code=f"gateway:{txn.provider}",
                description=f"Wallet funding {reference}",
                reference=reference, idempotency_key=f"fund:{reference}",
                metadata={
                    "txn": str(txn.id), "provider": txn.provider,
                    "charge_currency": txn.currency, "charge_amount": str(txn.amount),
                    "settle_currency": credit_currency, "settle_amount": str(credit_amount),
                },
            )
            txn.journal = journal
            txn.status = ServiceTransaction.Status.SUCCESS

            _u, _amt, _cur, _ref = txn.user, credit_amount, credit_currency, reference
            def _notify_deposit():
                try:
                    from apps.notifications.services import notify
                    notify(_u, kind="wallet_credit", title="Wallet funded",
                           body=f"Your wallet was funded with {_cur} {_amt:,.2f}.",
                           data={"amount": str(_amt), "currency": _cur, "reference": _ref}, email=True)
                except Exception:
                    pass
            transaction.on_commit(_notify_deposit)
        elif status_val == TxnStatus.FAILED:
            txn.status = ServiceTransaction.Status.FAILED

        if raw:
            txn.response_payload = {**(txn.response_payload or {}), "settle": raw}
        txn.save(update_fields=["journal", "status", "response_payload", "updated_at"])

        if txn.status == ServiceTransaction.Status.SUCCESS:
            def _book_bus(ref=reference):
                try:
                    from apps.travu.booking import BusBookingService
                    BusBookingService.on_funding_settled(ref)
                except Exception:
                    pass
            transaction.on_commit(_book_bus)

            def _send_airtime(ref=reference):
                try:
                    from apps.reloadly.topup import AirtimeTopupService
                    AirtimeTopupService.on_funding_settled(ref)
                except Exception:
                    pass
            transaction.on_commit(_send_airtime)

        return txn


from datetime import timedelta as _td

ABANDONED_AFTER = _td(hours=24)


def _gateway_has_no_such_charge(exc) -> bool:
    """The gateway says this checkout never became a payment (opened, not paid)."""
    text = f"{exc} {getattr(exc, 'raw', '')}".lower()
    return any(s in text for s in ("no transaction was found", "transaction reference not found",
                                   "transaction not found"))


def reconcile_pending_funding(*, limit=40, max_age_days=30, min_age_minutes=3) -> dict:
    """
    Scheduled safety net (called by the queue-run endpoint): re-check recent
    unconfirmed top-ups with the gateway, NEWEST first, and credit any that were
    paid. Abandoned checkouts are closed by settle() after a day, so they don't
    pile up. Idempotent; never raises.
    """
    from datetime import timedelta
    S = ServiceTransaction.Status
    now = timezone.now()
    refs = list(ServiceTransaction.objects.filter(
        service_type=ServiceTransaction.Service.WALLET_FUND,
        status__in=[S.PENDING, S.PROCESSING],
        created_at__gte=now - timedelta(days=max_age_days),
        created_at__lte=now - timedelta(minutes=min_age_minutes),
    ).order_by("-created_at").values_list("internal_reference", flat=True)[:limit])
    stats = {"checked": 0, "credited": 0, "closed": 0}
    for ref in refs:
        stats["checked"] += 1
        try:
            txn = FundingService.settle(ref)
        except Exception:                            # noqa: BLE001
            logger.warning("funding sweep: could not verify %s", ref, exc_info=True)
            continue
        if txn is not None and txn.status == S.SUCCESS:
            stats["credited"] += 1
            logger.info("funding sweep: credited %s", ref)
        elif txn is not None and txn.status == S.FAILED:
            stats["closed"] += 1
    return stats


def reconcile_user_funding(user, *, max_age_hours=24 * 30, min_age_seconds=20, limit=10, every_seconds=60) -> int:
    """
    Re-check this user's unconfirmed wallet top-ups with the gateway and credit
    any that were paid. Called when the user opens their wallet, so a payment
    that was still "pending" when they came back from the checkout (bank
    transfer / USSD) — or whose webhook never arrived — is credited the next
    time they look. settle() is idempotent: a wallet can't be credited twice.
    Throttled per user; never raises. Returns how many were credited.
    """
    from datetime import timedelta
    from django.core.cache import cache
    from django.utils import timezone

    if not getattr(user, "is_authenticated", False):
        return 0
    key = f"fund-reconcile:{user.pk}"
    if not cache.add(key, 1, every_seconds):        # checked very recently
        return 0
    now = timezone.now()
    S = ServiceTransaction.Status
    refs = list(ServiceTransaction.objects.filter(
        user=user, service_type=ServiceTransaction.Service.WALLET_FUND,
        status__in=[S.PENDING, S.PROCESSING],
        created_at__gte=now - timedelta(hours=max_age_hours),
        created_at__lte=now - timedelta(seconds=min_age_seconds),
    ).order_by("-created_at").values_list("internal_reference", flat=True)[:limit])
    credited = 0
    for ref in refs:
        try:
            txn = FundingService.settle(ref)
            if txn is not None and txn.status == S.SUCCESS:
                credited += 1
                logger.info("reconcile: credited late wallet funding %s", ref)
        except Exception:                            # never break the wallet screen
            logger.warning("reconcile: could not verify %s", ref, exc_info=True)
    return credited


def _to_decimal(v):
    try:
        return Decimal(str(v)) if v not in (None, "") else None
    except Exception:
        return None


def _reported_paid(provider: str, d: dict):
    """
    What the gateway says was paid, in MAJOR units (naira, dollars), or None.

    Paystack reports kobo/cents (50762 = ₦507.62) and, when fees are passed to
    the customer, `requested_amount` is the original amount before fees.
    Flutterwave reports major units (`amount`; `charged_amount` includes fees).
    """
    # Use what was ACTUALLY taken from the customer, never the amount that was
    # merely requested: a part-paid bank transfer must not credit in full.
    if (provider or "").lower() == "paystack":
        amt = _to_decimal(d.get("amount"))            # kobo actually charged
        return amt / 100 if amt else None
    charged = _to_decimal(d.get("charged_amount"))
    return charged if charged else _to_decimal(d.get("amount"))


SENSITIVE_HEADERS = {"verif-hash", "x-paystack-signature", "x-vtu-signature-256", "authorization",
                     "cookie", "x-api-key", "x-queue-key", "x-cron-secret"}


def redact_headers(headers: dict) -> dict:
    """Copy of request headers safe to store: secrets and signatures removed.
    (Flutterwave's verif-hash IS the webhook secret — storing it would let anyone
    who can read the database forge webhooks.)"""
    return {k: ("[redacted]" if str(k).lower() in SENSITIVE_HEADERS else v)
            for k, v in (headers or {}).items()}


class WebhookService:
    @staticmethod
    def ingest(provider: str, raw_body: bytes, headers: dict):
        """Verify signature, persist once, return (event, should_process)."""
        gateway = ProviderFactory.get("payments", provider)
        valid = gateway.verify_webhook(raw_body, headers)
        try:
            payload = json.loads(raw_body or b"{}")
        except ValueError:
            payload = {}

        event_type = payload.get("event", "")
        data = payload.get("data", {}) or {}

        # Paystack uses `data.reference`; Flutterwave uses `data.tx_ref`.
        # We always initialise Flutterwave with our own tx_ref (== internal
        # reference), so either shape resolves to the same value.
        reference = data.get("reference") or data.get("tx_ref") or ""
        # Permanent account numbers reuse one tx_ref for every transfer, so the
        # gateway's own transaction id is part of the key.
        txn_id = str(data.get("id") or "")
        external_id = f"{event_type}:{reference}" + (f":{txn_id}" if txn_id else "")

        event, created = WebhookEvent.objects.get_or_create(
            provider=provider, external_id=external_id,
            defaults={"event_type": event_type, "signature_valid": valid,
                      "raw_payload": payload, "headers": redact_headers(headers)},
        )
        if not valid:
            if created:
                event.status = WebhookEvent.Status.FAILED
                event.save(update_fields=["status"])
            return event, False

        # Paystack signals a success with event="charge.success".
        # Flutterwave signals it with event="charge.completed" +
        # data.status == "successful".
        is_success = (
            event_type == "charge.success"
            or (event_type == "charge.completed"
                and str(data.get("status", "")).lower() == "successful")
        )
        should = created and is_success
        return event, should

    @staticmethod
    def mark_processed(event: WebhookEvent):
        event.status = WebhookEvent.Status.PROCESSED
        event.processed_at = timezone.now()
        event.save(update_fields=["status", "processed_at"])
