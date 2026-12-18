"""
Daily caps on money leaving O.A.M (withdrawals to banks, transfers to other
users). New accounts get a lower cap: stolen-card fraud funds a fresh account
and cashes out at once. Settings: see "Withdrawals and wallet-to-wallet
transfers" in config/settings/base.py.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone


def _naira(v) -> str:
    return f"₦{Decimal(v):,.0f}"


def outflow_error(user, amount, *, kind: str) -> str | None:
    """A message if `amount` would break today's cap for this user, else None.
    kind: "withdraw" or "transfer". Staff are exempt."""
    if getattr(user, "is_staff", False):
        return None
    amount = Decimal(str(amount or 0))
    now = timezone.now()
    since = now - timedelta(days=1)
    if kind == "withdraw":
        from apps.payouts.models import WithdrawalOrder
        S = WithdrawalOrder.Status
        spent = (WithdrawalOrder.objects.filter(user=user, created_at__gte=since)
                 .exclude(status__in=[S.FAILED, S.CANCELLED, S.REVERSED])
                 .aggregate(s=Sum("amount"))["s"] or Decimal("0"))
        daily = int(getattr(settings, "WITHDRAW_DAILY_LIMIT", 0) or 0)
        new_cap = int(getattr(settings, "NEW_ACCOUNT_WITHDRAW_DAILY_LIMIT", 0) or 0)
        verb = "withdraw"
    else:
        from apps.wallet.transfer import WalletTransfer
        spent = (WalletTransfer.objects.filter(sender=user, created_at__gte=since)
                 .aggregate(s=Sum("amount"))["s"] or Decimal("0"))
        daily = int(getattr(settings, "TRANSFER_DAILY_LIMIT", 0) or 0)
        new_cap = int(getattr(settings, "NEW_ACCOUNT_TRANSFER_DAILY_LIMIT", 0) or 0)
        verb = "send"

    new_days = int(getattr(settings, "NEW_ACCOUNT_DAYS", 3) or 0)
    joined = getattr(user, "date_joined", None)
    if new_cap and new_days and joined and joined > now - timedelta(days=new_days) \
            and spent + amount > new_cap:
        return (f"New accounts can {verb} up to {_naira(new_cap)} a day for the first {new_days} days. "
                f"You can {verb} {_naira(max(Decimal(new_cap) - spent, 0))} more today.")
    if daily and spent + amount > daily:
        return (f"You've reached today's limit of {_naira(daily)}. "
                f"You can {verb} {_naira(max(Decimal(daily) - spent, 0))} more today.")
    return None


def pin_cooldown_error(user) -> str | None:
    """Passwordless accounts (Google/Apple sign-in) set their first PIN with no
    extra proof; hold money leaving the account for a while after that."""
    reset_hours = int(getattr(settings, "PIN_RESET_COOLDOWN_HOURS", 0) or 0)
    reset_at = getattr(user, "pin_reset_at", None)
    if reset_hours and reset_at and timezone.now() < reset_at + timedelta(hours=reset_hours):
        ready = reset_at + timedelta(hours=reset_hours)
        left = max(1, int((ready - timezone.now()).total_seconds() // 3600) + 1)
        return (f"For your security, withdrawals and transfers are paused for {reset_hours} hours after a "
                f"PIN reset. Please try again in about {left} hour{'s' if left != 1 else ''}. "
                "You can still pay bills.")
    hours = int(getattr(settings, "PASSWORDLESS_PIN_COOLDOWN_HOURS", 0) or 0)
    set_at = getattr(user, "pin_set_at", None)
    if not hours or not set_at or user.has_usable_password():
        return None
    ready = set_at + timedelta(hours=hours)
    if timezone.now() < ready:
        left = max(1, int((ready - timezone.now()).total_seconds() // 3600) + 1)
        return (f"For your security, money can leave your wallet {hours} hours after you create your PIN. "
                f"Please try again in about {left} hour{'s' if left != 1 else ''}.")
    return None
