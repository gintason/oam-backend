"""
Spot unusual bill buying (e.g. one person buying data/airtime again and again).

Run (Render shell):
    python manage.py bill_watch                         # last 24h, busiest buyers
    python manage.py bill_watch --hours 72
    python manage.py bill_watch --recipient 09118       # who is buying for this number
    python manage.py bill_watch --user someone@mail.com # full money trail for one user
    python manage.py bill_watch --freeze someone@mail.com    # block login + purchases
    python manage.py bill_watch --unfreeze someone@mail.com

Read-only except --freeze / --unfreeze.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.billing.models import BillOrder
from apps.wallet.models import LedgerPosting, Wallet
from apps.wallet.services import WalletService

User = get_user_model()


def money(v) -> str:
    return f"₦{Decimal(v or 0):,.2f}"


def find_user(key: str):
    key = key.strip()
    u = User.objects.filter(Q(email__iexact=key) | Q(phone=key)).first()
    if u is None:
        try:
            u = User.objects.filter(pk=key).first()
        except Exception:  # not a uuid
            u = None
    if u is None:
        raise CommandError(f"No user found for '{key}'")
    return u


def who(u) -> str:
    name = f"{u.first_name} {u.last_name}".strip() or "-"
    return f"{u.email or u.phone} ({name})"


class Command(BaseCommand):
    help = "Spot unusual bill buying and trace where a user's money came from."

    def add_arguments(self, p):
        p.add_argument("--hours", type=int, default=24)
        p.add_argument("--recipient", default="", help="Phone/meter (or part of it).")
        p.add_argument("--user", default="", help="Email, phone or user id to trace.")
        p.add_argument("--freeze", default="", help="Email/phone: block this user.")
        p.add_argument("--unfreeze", default="", help="Email/phone: unblock this user.")

    def handle(self, *a, **o):
        if o["freeze"] or o["unfreeze"]:
            return self.set_frozen(o["freeze"] or o["unfreeze"], frozen=bool(o["freeze"]))
        if o["user"]:
            return self.trace(find_user(o["user"]), o["hours"])
        return self.overview(o["hours"], o["recipient"])

    # ------------------------------------------------------------------ overview
    def overview(self, hours, recipient):
        out = self.stdout.write
        since = timezone.now() - timedelta(hours=hours)
        qs = BillOrder.objects.filter(created_at__gte=since)
        if recipient:
            qs = qs.filter(recipient__icontains=recipient)

        out(f"\nBill orders in the last {hours}h" + (f" for recipient ~ {recipient}" if recipient else ""))
        rows = (qs.values("user").annotate(n=Count("id"), total=Sum("amount"),
                                           ok=Count("id", filter=Q(status="success")))
                  .order_by("-n")[:15])
        if not rows:
            out("  none")
            return
        for r in rows:
            u = User.objects.get(pk=r["user"])
            recips = (qs.filter(user=u).values("recipient", "category")
                        .annotate(n=Count("id"), t=Sum("amount")).order_by("-n")[:3])
            flag = "  <-- CHECK" if r["n"] >= 5 else ""
            out(f"\n  {who(u)}  joined {u.date_joined:%d %b %Y}{flag}")
            out(f"    {r['n']} orders ({r['ok']} success), total {money(r['total'])}")
            for x in recips:
                out(f"      {x['category']:<11} {x['recipient']:<14} x{x['n']}  {money(x['t'])}")
        out("\nTrace one user:  python manage.py bill_watch --user <email>\n")

    # ------------------------------------------------------------------ trace
    def trace(self, u, hours):
        out = self.stdout.write
        out(f"\nUSER  {who(u)}")
        out(f"  id {u.pk}")
        out(f"  joined {u.date_joined:%d %b %Y %H:%M}  verified={u.is_verified}  "
            f"active={u.is_active}  staff={u.is_staff}")

        for w in Wallet.objects.filter(user=u).select_related("account"):
            ledger = WalletService.account_balance(w.account)
            mismatch = "" if ledger == w.cached_balance else "   <-- MISMATCH!"
            out(f"\nWALLET {w.currency}: shown {money(w.cached_balance)}  ledger {money(ledger)}{mismatch}")

            posts = (LedgerPosting.objects.filter(account=w.account)
                     .select_related("journal").order_by("created_at"))
            money_in = posts.filter(direction="credit").aggregate(s=Sum("amount"))["s"] or 0
            money_out = posts.filter(direction="debit").aggregate(s=Sum("amount"))["s"] or 0
            out(f"  all-time in {money(money_in)}   out {money(money_out)}")

            # Where the money came from, grouped by what the journal says.
            out("\n  MONEY IN (all time, grouped):")
            groups = {}
            for p in posts.filter(direction="credit"):
                d = (p.journal.description or "?")[:48]
                g = groups.setdefault(d, [0, Decimal("0")])
                g[0] += 1
                g[1] += p.amount
            for d, (n, t) in sorted(groups.items(), key=lambda kv: -kv[1][1])[:15]:
                out(f"    {money(t):>14}  x{n:<4} {d}")

            out(f"\n  LAST 25 WALLET MOVES:")
            for p in posts.order_by("-created_at")[:25]:
                sign = "+" if p.direction == "credit" else "-"
                out(f"    {p.created_at:%d %b %H:%M}  {sign}{money(p.amount):>13}  "
                    f"{(p.journal.description or '')[:55]}")

        since = timezone.now() - timedelta(hours=hours)
        orders = BillOrder.objects.filter(user=u, created_at__gte=since).order_by("-created_at")
        agg = orders.aggregate(n=Count("id"), t=Sum("amount"), c=Sum("cost_amount"), r=Sum("revenue_amount"))
        out(f"\nBILL ORDERS last {hours}h: {agg['n']}  charged {money(agg['t'])}  "
            f"VTU cost {money(agg['c'])}  our margin {money(agg['r'])}")
        for b in orders[:30]:
            loss = "  <-- SOLD BELOW COST" if b.cost_amount and b.amount < b.cost_amount else ""
            out(f"    {b.created_at:%d %b %H:%M}  {b.category:<10} {b.recipient:<13} "
                f"{b.plan_code[:18]:<18} {money(b.amount):>12} cost {money(b.cost_amount):>12} "
                f"{b.status}{loss}")
        out("\nFreeze if needed:  python manage.py bill_watch --freeze <email>\n")

    # ------------------------------------------------------------------ freeze
    def set_frozen(self, key, frozen):
        u = find_user(key)
        u.is_active = not frozen
        u.save(update_fields=["is_active"])
        self.stdout.write(f"{'FROZEN' if frozen else 'UNFROZEN'}: {who(u)}  "
                          f"(can log in / buy: {u.is_active})")
