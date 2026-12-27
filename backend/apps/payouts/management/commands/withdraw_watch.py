"""
Who withdrew money to a bank recently, and where that money came from.

Run (Render shell):
    python manage.py withdraw_watch              # last 7 days
    python manage.py withdraw_watch --days 14

Read-only. For one person's full money trail:
    python manage.py bill_watch --user someone@mail.com
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Sum
from django.utils import timezone

from apps.payouts.models import WithdrawalOrder
from apps.wallet.models import LedgerPosting, Wallet
from apps.wallet.services import WalletService

User = get_user_model()
PAID = ("success", "processing", "pending", "queued")

# Where money in a wallet can come from, by the journal description.
SOURCES = (
    ("Card / bank funding", ("wallet funding", "bank transfer to your o.a.m")),
    ("Gift card sales", ("gift card sale",)),
    ("From other O.A.M users", ("transfer from",)),
    ("Refunds (money given back)", ("refund", "release")),
    ("Referral commission", ("referral",)),
    ("Delivery / rider earnings", ("delivery", "rider")),
)


def money(v) -> str:
    return f"₦{Decimal(v or 0):,.0f}"


def source_of(desc: str) -> str:
    d = (desc or "").lower()
    for label, keys in SOURCES:
        if any(k in d for k in keys):
            return label
    return "OTHER (check)"


def name_matches(user, account_name: str) -> bool:
    mine = {w.lower() for w in f"{user.first_name} {user.last_name}".split() if len(w) > 2}
    theirs = {w.lower().strip(",.") for w in (account_name or "").split()}
    return not mine or bool(mine & theirs)


class Command(BaseCommand):
    help = "List recent bank withdrawals per person and where their money came from."

    def add_arguments(self, p):
        p.add_argument("--days", type=int, default=7)

    def handle(self, *a, days, **o):
        out = self.stdout.write
        since = timezone.now() - timedelta(days=days)
        orders = (WithdrawalOrder.objects.filter(created_at__gte=since)
                  .select_related("user", "bank_account").order_by("-created_at"))

        sent = orders.filter(status__in=PAID).aggregate(s=Sum("amount"))["s"] or 0
        out(f"\nWITHDRAWALS, last {days} days: {orders.count()} requests, "
            f"{money(sent)} sent or on the way\n")

        totals = {}
        for w in orders:
            t = totals.setdefault(w.user_id, [w.user, Decimal("0"), []])
            if w.status in PAID:
                t[1] += w.amount
            t[2].append(w)

        all_sources = {}
        for user, total, items in sorted(totals.values(), key=lambda t: -t[1]):
            flags = []
            age = (timezone.now() - user.date_joined).days
            if age < 14:
                flags.append(f"new account ({age} days old)")
            name = f"{user.first_name} {user.last_name}".strip() or "-"
            out("=" * 72)
            out(f"{user.email or user.phone}  ({name})  joined {user.date_joined:%d %b %Y}"
                f"  active={user.is_active}")
            out(f"  withdrew {money(total)} in {len(items)} request(s):")
            for w in items:
                b = w.bank_account
                acct = f"{b.bank_name[:18]} ****{b.account_number[-4:]} {b.account_name[:28]}"
                if not name_matches(user, b.account_name):
                    acct += "  <-- not their name"
                    flags.append("paid to someone else's bank account")
                out(f"    {w.created_at:%d %b %H:%M}  {money(w.amount):>10}  {w.status:<10} {acct}")

            wallet = Wallet.objects.filter(user=user, currency="NGN").first()
            if wallet:
                groups = {}
                for p in (LedgerPosting.objects.filter(account=wallet.account, direction="credit")
                          .select_related("journal")):
                    label = source_of(p.journal.description)
                    groups[label] = groups.get(label, Decimal("0")) + p.amount
                    all_sources[label] = all_sources.get(label, Decimal("0")) + p.amount
                out(f"  money that came INTO their wallet (all time):")
                for label, amt in sorted(groups.items(), key=lambda kv: -kv[1]):
                    out(f"    {money(amt):>12}  {label}")
                out(f"  balance now {money(wallet.cached_balance)}")
                if groups.get("OTHER (check)"):
                    flags.append("money from an unusual source")
                real = groups.get("Card / bank funding", 0) + groups.get("Gift card sales", 0)
                if groups.get("From other O.A.M users", 0) > real:
                    flags.append("mostly received from other users")
            out("  FLAGS: " + ("; ".join(dict.fromkeys(flags)) if flags else "none, looks normal"))

        out("=" * 72)
        self.senders([t[0] for t in totals.values()])
        self.check_refunds(orders)
        self.check_balances()
        if all_sources:
            out("\nWhere these people's money came from, combined:")
            for label, amt in sorted(all_sources.items(), key=lambda kv: -kv[1]):
                out(f"  {money(amt):>12}  {label}")
        out("\nOne person in detail:  python manage.py bill_watch --user <email>")
        out("Block someone:         python manage.py bill_watch --freeze <email>\n")

    def check_refunds(self, orders):
        """A withdrawal we refunded to the wallet, that Flutterwave says it actually paid."""
        out = self.stdout.write
        refunded = [w for w in orders if w.status in ("failed", "reversed", "cancelled")]
        out(f"\nREFUNDED withdrawals in this period: {len(refunded)}")
        bad = 0
        for w in refunded:
            if not w.provider_reference:
                continue                       # the gateway never accepted it: nothing was sent
            try:
                from integrations.base import ProviderFactory
                st = ProviderFactory.get("payouts", w.provider or None).fetch_transfer_status(
                    w.provider_reference)
            except Exception:
                st = None
            if st in ("success", "successful"):
                bad += 1
                out(f"  <-- PAID AND REFUNDED: {w.reference} {money(w.amount)} "
                    f"{w.user.email or w.user.phone}")
        out("  none paid twice" if not bad else f"  {bad} withdrawal(s) were paid AND refunded!")

    def check_balances(self):
        """Every wallet's shown balance must equal its ledger, and none may be below zero."""
        out = self.stdout.write
        problems = 0
        for w in Wallet.objects.select_related("account", "user"):
            ledger = WalletService.account_balance(w.account)
            if w.cached_balance < 0 or ledger < 0 or ledger != w.cached_balance:
                problems += 1
                out(f"  <-- WALLET PROBLEM {w.user.email or w.user.phone} {w.currency}: "
                    f"shown {money(w.cached_balance)} ledger {money(ledger)}")
        out(f"\nWALLET CHECK: {'all wallets correct, none below zero' if not problems else f'{problems} problem(s) above'}")

    def senders(self, users):
        """Who sent these people money inside O.A.M, and where the senders' money came from."""
        from apps.wallet.transfer import WalletTransfer
        out = self.stdout.write
        rows = (WalletTransfer.objects.filter(recipient__in=users)
                .select_related("sender", "recipient").order_by("created_at"))
        by_sender = {}
        for t in rows:
            g = by_sender.setdefault(t.sender_id, {"u": t.sender, "total": Decimal("0"), "items": []})
            g["total"] += t.amount
            g["items"].append(t)
        out(f"\nWHO SENT THESE PEOPLE MONEY (O.A.M wallet-to-wallet transfers, all time):")
        if not by_sender:
            out("  nobody")
            return
        for g in sorted(by_sender.values(), key=lambda g: -g["total"]):
            u = g["u"]
            name = f"{u.first_name} {u.last_name}".strip() or "-"
            role = " [STAFF/ADMIN]" if (u.is_staff or u.is_superuser) else ""
            everyone = (WalletTransfer.objects.filter(sender=u).aggregate(s=Sum("amount"))["s"] or 0)
            people = WalletTransfer.objects.filter(sender=u).values("recipient").distinct().count()
            out("-" * 72)
            out(f"{u.email or u.phone} ({name}){role}  joined {u.date_joined:%d %b %Y}")
            out(f"  sent {money(g['total'])} to the people above; {money(everyone)} to "
                f"{people} people in total")
            for t in g["items"][-12:]:
                r = t.recipient
                note = f'  "{t.note[:40]}"' if t.note else ""
                out(f"    {t.created_at:%d %b %H:%M}  {money(t.amount):>10} -> {r.email or r.phone}{note}")
            w = Wallet.objects.filter(user=u, currency="NGN").first()
            if w:
                groups = {}
                for p in (LedgerPosting.objects.filter(account=w.account, direction="credit")
                          .select_related("journal")):
                    d = p.journal.description or ""
                    label = source_of(d)
                    if label == "OTHER (check)":
                        label = "other: " + " ".join(x for x in d.split() if not any(c.isdigit() for c in x))[:40]
                    groups[label] = groups.get(label, Decimal("0")) + p.amount
                out(f"  where the SENDER's money came from (all time):")
                for label, amt in sorted(groups.items(), key=lambda kv: -kv[1])[:8]:
                    out(f"    {money(amt):>12}  {label}")
                out(f"  sender balance now {money(w.cached_balance)}")
