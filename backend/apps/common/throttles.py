"""Per-user rate limits for endpoints that move money or call paid providers."""
from rest_framework.throttling import UserRateThrottle


class MoneyThrottle(UserRateThrottle):
    """Purchases, transfers, withdrawals, funding: settings THROTTLE_MONEY (default 20/min)."""
    scope = "money"


class LookupThrottle(UserRateThrottle):
    """Customer / account lookups that hit VTU.ng or the bank (default 30/min)."""
    scope = "lookup"
