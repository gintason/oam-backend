"""
Personal O.A.M account numbers (Flutterwave permanent virtual accounts).

  * A customer gets one permanent NGN account number (BVN required by the CBN;
    the BVN goes straight to Flutterwave and is never stored here).
  * Every transfer into it is tagged by Flutterwave with the account's tx_ref
    and its own numeric id. We credit the wallet only after verifying that id
    with Flutterwave (never on the webhook body), exactly once per id.
  * sweep() re-checks recent transfers in case a webhook was missed.

Off until VIRTUAL_ACCOUNTS_ENABLED=true (Flutterwave must enable the product).
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from integrations.base import ProviderFactory

from .models import ServiceTransaction, VirtualAccount

logger = logging.getLogger(__name__)
TX_PREFIX = "VA-"


class VirtualAccountError(Exception):
    """A message that is safe to show the customer."""


def enabled() -> bool:
    return bool(getattr(settings, "VIRTUAL_ACCOUNTS_ENABLED", False))


def _gateway():
    return ProviderFactory.get("payments", "flutterwave")


def _fee(amount: Decimal) -> Decimal:
    pct = Decimal(str(getattr(settings, "VIRTUAL_ACCOUNT_FEE_PCT", 0) or 0))
    cap = Decimal(str(getattr(settings, "VIRTUAL_ACCOUNT_FEE_CAP", 0) or 0))
    fee = (amount * pct / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return min(fee, cap) if cap > 0 else fee


def get_or_create(user, bvn: str) -> VirtualAccount:
    existing = VirtualAccount.objects.filter(user=user, is_active=True).first()
    if existing:
        return existing
    if not enabled():
        raise VirtualAccountError("Personal account numbers aren't available yet.")
    bvn = re.sub(r"\D", "", str(bvn or ""))
    if len(bvn) != 11:
        raise VirtualAccountError("Enter your 11-digit BVN.")
    first, last = (user.first_name or "").strip(), (user.last_name or "").strip()
    if not first or not last:
        raise VirtualAccountError("Add your first and last name in your profile first. "
                                  "They must match the name on your BVN.")
    if not user.email:
        raise VirtualAccountError("Add an email address to your account first.")
    tx_ref = f"{TX_PREFIX}{uuid.uuid4().hex[:20].upper()}"
    try:
        data = _gateway().create_static_account(
            email=user.email, bvn=bvn, tx_ref=tx_ref, firstname=first, lastname=last,
            phonenumber=user.phone or "", narration=f"OAM {first} {last}")
    except Exception as exc:  # noqa: BLE001
        logger.warning("virtual account creation failed for %s: %s", user.pk, exc)
        raise VirtualAccountError("We couldn't create your account number. Check that your name "
                                  "and BVN match, then try again.") from exc
    number = str(data.get("account_number") or "").strip()
    if not number:
        raise VirtualAccountError("We couldn't create your account number. Please try again later.")
    try:
        return VirtualAccount.objects.create(
            user=user, account_number=number, bank_name=str(data.get("bank_name") or ""),
            account_name=str(data.get("account_name") or data.get("note") or f"OAM {first} {last}")[:160],
            tx_ref=tx_ref, provider_reference=str(data.get("order_ref") or data.get("flw_ref") or ""))
    except IntegrityError:                           # two taps at once: keep the first
        return VirtualAccount.objects.get(user=user)


def credit_transfer(transaction_id) -> ServiceTransaction | None:
    """Verify one incoming transfer with Flutterwave and credit it (idempotent)."""
    from apps.wallet.services import WalletService
    tid = str(transaction_id or "").strip()
    if not tid.isdigit():
        return None
    done = ServiceTransaction.objects.filter(internal_reference=f"{TX_PREFIX}TXN-{tid}").first()
    if done:
        return done
    d = _gateway().verify_transaction(tid)
    if str(d.get("status", "")).lower() != "successful" or str(d.get("currency", "")).upper() != "NGN":
        return None
    va = VirtualAccount.objects.filter(tx_ref=str(d.get("tx_ref") or "")).select_related("user").first()
    if va is None:
        return None
    amount = Decimal(str(d.get("amount") or 0)).quantize(Decimal("0.01"))
    if amount <= 0:
        return None
    fee = _fee(amount)
    credit = amount - fee
    ref = f"{TX_PREFIX}TXN-{tid}"
    with transaction.atomic():
        txn, created = ServiceTransaction.objects.get_or_create(
            internal_reference=ref,
            defaults={"user": va.user, "service_type": ServiceTransaction.Service.WALLET_FUND,
                      "provider": "flutterwave", "status": ServiceTransaction.Status.SUCCESS,
                      "amount": amount, "fee": fee, "currency": "NGN", "provider_reference": tid,
                      "idempotency_key": ref,
                      "metadata": {"kind": "virtual_account", "account": va.account_number,
                                   "payer": str((d.get("meta") or {}).get("originatorname") or "")[:120]},
                      "response_payload": {"verify": {k: d.get(k) for k in
                                                       ("id", "tx_ref", "flw_ref", "amount", "status",
                                                        "created_at", "payment_type")}}})
        if not created:
            return txn
        wallet = WalletService.get_or_create_wallet(va.user, "NGN")
        txn.wallet = wallet
        txn.journal = WalletService.credit(
            wallet, credit, source_code="gateway:flutterwave",
            description=f"Bank transfer to your O.A.M account {va.account_number[-4:]}",
            reference=ref, idempotency_key=f"va:{tid}", metadata={"txn": str(txn.id), "fee": str(fee)})
        txn.save(update_fields=["wallet", "journal", "updated_at"])

    def _notify(u=va.user, amt=credit):
        try:
            from apps.notifications.services import notify
            notify(u, kind="wallet_credit", title="Wallet funded",
                   body=f"NGN {amt:,.2f} from a bank transfer has been added to your wallet.",
                   data={"amount": str(amt), "currency": "NGN", "reference": ref}, email=True)
        except Exception:  # noqa: BLE001
            pass
    transaction.on_commit(_notify)
    logger.info("virtual account transfer %s credited NGN %s to %s", tid, credit, va.user_id)
    return txn


def sweep(*, days=2, max_pages=5) -> dict:
    """Safety net for missed webhooks: credit recent VA transfers not yet credited."""
    stats = {"seen": 0, "credited": 0}
    if not enabled() or not VirtualAccount.objects.exists():
        return stats
    today = timezone.localdate()
    date_from, date_to = (today - timedelta(days=days)).isoformat(), today.isoformat()
    for page in range(1, max_pages + 1):
        try:
            rows, info = _gateway().list_transactions(date_from=date_from, date_to=date_to, page=page)
        except Exception:  # noqa: BLE001
            logger.warning("virtual account sweep: could not list transactions", exc_info=True)
            break
        for r in rows:
            if not str(r.get("tx_ref") or "").startswith(TX_PREFIX):
                continue
            stats["seen"] += 1
            if ServiceTransaction.objects.filter(internal_reference=f"{TX_PREFIX}TXN-{r.get('id')}").exists():
                continue
            try:
                if credit_transfer(r.get("id")):
                    stats["credited"] += 1
            except Exception:  # noqa: BLE001
                logger.warning("virtual account sweep: credit failed for %s", r.get("id"), exc_info=True)
        if page >= int(info.get("total_pages") or 1):
            break
    return stats
