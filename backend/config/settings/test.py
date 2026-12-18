"""Settings used by the test suite."""
from .base import *  # noqa: F401,F403

DEBUG = False
CELERY_TASK_ALWAYS_EAGER = True            # tasks run inline during tests
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # faster tests

BILL_MAX_ORDERS_PER_HOUR = 0              # limits tested explicitly
BILL_MAX_ORDERS_PER_DAY = 0
BILL_NEW_ACCOUNT_DAILY_LIMIT = 0
BILL_CONFIRM_WAIT_SECONDS = 0            # no quick-confirm sleeps in tests

# Security-audit guards are tested explicitly; keep them out of the way elsewhere.
BILL_DUPLICATE_WINDOW_SECONDS = 0
NEW_ACCOUNT_WITHDRAW_DAILY_LIMIT = 0
NEW_ACCOUNT_TRANSFER_DAILY_LIMIT = 0
PASSWORDLESS_PIN_COOLDOWN_HOURS = 0
PIN_RESET_COOLDOWN_HOURS = 0             # tested explicitly
