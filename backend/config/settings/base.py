"""
Base settings shared by all environments.

Environment-specific overrides live in dev.py / prod.py / test.py.
Secrets and connection strings are read from the environment via django-environ.
"""
from pathlib import Path

import environ

# backend/config/settings/base.py -> backend/
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CORS_ALLOWED_ORIGINS=(list, []),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY", default="insecure-dev-key-change-me")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

# --------------------------------------------------------------------------
# Applications
# --------------------------------------------------------------------------
# NOTE: 'modeltranslation' MUST come before django.contrib.admin so the admin
# picks up translated model fields.
INSTALLED_APPS = [
    "modeltranslation",

    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "drf_spectacular",
    "django_celery_beat",
    "django_celery_results",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",  # [oam-jobs]
    "channels",  # [oam-jobs]

    # Local apps
    "apps.common",
    "apps.affiliates",      # affiliate link generation + click/conversion tracking
    "apps.referrals",       # user referral links + 5% commission engine
    # Domain apps are added phase by phase:
     "apps.accounts",
     "apps.wallet",
     "apps.payments",
     "apps.billing",
     "apps.payouts",
     "apps.marketplace",
     "apps.assistant",
     "apps.messaging",
     "apps.homeservices",
     "apps.uploads",
     "beneficiaries",
     "apps.notifications",
     "apps.travu",
    "apps.reloadly",
    
    "apps.jobs",  # [oam-jobs] jobs & recruitment
    "apps.deliveries",  # [oam-deliveries] delivery & dispatch
    "apps.seo",  # [oam-seo] sitemap, robots, public pages
    "apps.moderation",  # reports & blocks (App Store 1.2)
    "apps.vtutrade",  # gift cards & RMB via VTU.ng (off until KYB)
    # ...
]

# Use our custom user model instead of Django's default.
AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # LocaleMiddleware must sit AFTER SessionMiddleware and BEFORE CommonMiddleware.
    # It resolves the active language from (in order): URL prefix, session,
    # cookie, then the Accept-Language header sent by the web/mobile clients.
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",  # enables {% trans %} + LANGUAGES
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://oam:oam@localhost:5432/oam"),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = False  # we manage atomicity in services

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --------------------------------------------------------------------------
# Internationalisation  (12 languages, including RTL)
# --------------------------------------------------------------------------
# Django language codes. Chinese uses "zh-hans" (Simplified).
LANGUAGE_CODE = "en"

LANGUAGES = [
    ("en", "English"),
    ("zh-hans", "Chinese (Simplified)"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("ar", "Arabic"),
    ("hi", "Hindi"),
    ("pt", "Portuguese"),
    ("ru", "Russian"),
    ("bn", "Bengali"),
    ("id", "Indonesian"),
    ("de", "German"),
    ("ur", "Urdu"),
]

# Languages that render right-to-left. The API exposes this so the web/mobile
# clients can flip layout direction (dir="rtl" / I18nManager.forceRTL).
RTL_LANGUAGES = {"ar", "ur"}

# Where gettext .po/.mo catalogues live (static UI strings, emails, errors).
LOCALE_PATHS = [BASE_DIR / "locale"]

# django-modeltranslation: which languages translatable MODEL FIELDS support
# (e.g. category names, CMS content, product descriptions).
MODELTRANSLATION_DEFAULT_LANGUAGE = "en"
MODELTRANSLATION_LANGUAGES = (
    "en", "zh-hans", "es", "fr", "ar", "hi",
    "pt", "ru", "bn", "id", "de", "ur",
)
MODELTRANSLATION_FALLBACK_LANGUAGES = ("en",)

USE_I18N = True
USE_TZ = True
TIME_ZONE = "UTC"

# --------------------------------------------------------------------------
# Static / media
# --------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# --------------------------------------------------------------------------
# DRF + JWT
# --------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

from datetime import timedelta  # noqa: E402

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=12),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "OAM Platform API",
    "DESCRIPTION": "Travel, commerce & lifestyle super-app backend.",
    "VERSION": "0.1.0",
    # The full API map is for O.A.M developers: staff-only outside local DEBUG.
    "SERVE_PERMISSIONS": (["rest_framework.permissions.AllowAny"] if DEBUG
                          else ["rest_framework.permissions.IsAdminUser"]),
}

# --------------------------------------------------------------------------
# CORS
# --------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True

# --------------------------------------------------------------------------
# Celery / Redis
# --------------------------------------------------------------------------
CELERY_BROKER_URL = env("REDIS_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = "django-db"
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
CELERY_TASK_ACKS_LATE = True               # re-queue if a worker dies mid-task
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    # Financial work gets its own queue so a notification backlog never delays it.
    "tasks.payments.*": {"queue": "payments"},
    "tasks.remittance.*": {"queue": "payments"},
    "tasks.travel.*": {"queue": "bookings"},
    "tasks.notifications.*": {"queue": "notifications"},
    "tasks.reconciliation.*": {"queue": "beat"},
}

# --------------------------------------------------------------------------
# Third-party provider selection (resolved by integrations.base.registry)
# --------------------------------------------------------------------------
# Maps each integration category -> the adapter key that is currently active.
# Adapters self-register; the factory looks the key up here.
#
# Integration STYLE per category:
#   payments   -> API        (Paystack / Flutterwave: money flows through us)
#   vtu        -> API        (bills/airtime/data via a VTU aggregator)
#   hotels     -> API        (Hotelbeds / Booking.com: real bookings)
#   flights    -> AFFILIATE  (Travelpayouts deep links)
#   carhire    -> AFFILIATE  (Travelpayouts deep links)
#   delivery   -> AFFILIATE  (Uber Eats affiliate link/code)
#   remittance -> AFFILIATE  (Wise / Lemfi / Remitly / Taptap links; API later)

def _provider(key, default=""):
    return env(key, default=default).split("#")[0].strip()

SUPPORTED_PAYMENT_CURRENCIES = [
    c.strip().upper()
    for c in env("SUPPORTED_PAYMENT_CURRENCIES", default="NGN").split(",")
    if c.strip()
]

DEFAULT_PROVIDERS = {
    "payments": _provider("DEFAULT_PROVIDER_PAYMENTS", "paystack"),
    "vtu": _provider("DEFAULT_PROVIDER_VTU", "default"),
    "hotels": _provider("DEFAULT_PROVIDER_HOTELS", "klook"),
    "flights": _provider("DEFAULT_PROVIDER_FLIGHTS", "travelpayouts"),
    "carhire": _provider("DEFAULT_PROVIDER_CARHIRE", "travelpayouts"),
    "transfers": _provider("DEFAULT_PROVIDER_TRANSFERS", "travelpayouts"),
    "delivery": _provider("DEFAULT_PROVIDER_DELIVERY", "ubereats"),
    "remittance": _provider("DEFAULT_PROVIDER_REMITTANCE", "wise"),
    "payouts": _provider("DEFAULT_PROVIDER_PAYOUTS", "mock"),
    "giftcards": _provider("DEFAULT_PROVIDER_GIFTCARDS", "g2a"),
}

# Per-(category, key) credentials/config. Adapters read their slice via the
# factory. Everything is sourced from the environment so no secret is committed.
PROVIDER_CONFIG = {
    "payments": {
        "paystack": {"secret_key": env("PAYSTACK_SECRET_KEY", default=""),
                     "public_key": env("PAYSTACK_PUBLIC_KEY", default="")},
        "flutterwave": {"secret_key": env("FLUTTERWAVE_SECRET_KEY", default=""),
                        "public_key": env("FLUTTERWAVE_PUBLIC_KEY", default=""),
                        "secret_hash": env("FLUTTERWAVE_SECRET_HASH", default=""),
                        "redirect_url": env("FLUTTERWAVE_REDIRECT_URL", default="")},
    },
    "vtu": {
        # Generic adapter — point it at your chosen aggregator (VTpass,
        # Reloadly, Flutterwave Bills, etc.).
        "default": {"base_url": env("VTU_BASE_URL", default=""),
                    "api_key": env("VTU_API_KEY", default=""),
                    "secret": env("VTU_SECRET", default="")},
        "vtung": {"username": env("VTU_NG_USERNAME", default=""),
                  "password": env("VTU_NG_PASSWORD", default=""),
                  "user_pin": env("VTU_NG_USER_PIN", default=""),
                  # New Partner API (v1): when set, used instead of username/password.
                  "secret_key": env("VTU_NG_SECRET_KEY", default=""),
                  "webhook_secret": env("VTU_NG_WEBHOOK_SECRET", default=""),
                  # NOT VTU_NG_BASE_URL: that older setting holds the legacy wp-json address.
                  "base_url": env("VTU_NG_V1_BASE_URL", default="https://api.vtu.ng/v1")},
    },

    "hotels": {
        
        "klook": {"url": env("KLOOK_URL", default=""),
                   # Where the Klook link should land (hotels, in English). Always set
                   # explicitly so Klook's redirect never ends at "null" abroad.
                   "landing_url": env("KLOOK_LANDING_URL", default="https://www.klook.com/en-US/hotels/")},

        "hotelbeds": {"api_key": env("HOTELBEDS_API_KEY", default=""),
                      "secret": env("HOTELBEDS_SECRET", default=""),
                      "base_url": env("HOTELBEDS_BASE_URL",
                                      default="https://api.test.hotelbeds.com")},
        "booking": {"api_key": env("BOOKING_API_KEY", default="")},
    },
   "flights":   {"travelpayouts": {"marker": env("TRAVELPAYOUTS_MARKER", default=""),
                                     "token": env("TRAVELPAYOUTS_TOKEN", default=""),
                                     "url": env("AVIASALES_URL", default="")}
                            },

    "carhire":   {"travelpayouts": {"marker": env("TRAVELPAYOUTS_MARKER", default=""),
                                     "token": env("TRAVELPAYOUTS_TOKEN", default=""),
                                     "url": env("GETRENTACAR_URL", default="")}
                                     
                            },

    "transfers": {"travelpayouts": {"marker": env("TRAVELPAYOUTS_MARKER", default=""),
                                     "token": env("TRAVELPAYOUTS_TOKEN", default=""),
                                     "url": env("WELCOMEPICKUPS_URL", default="")}
                            },
    "delivery": {
        "ubereats": {"affiliate_url": env("UBEREATS_AFFILIATE_URL", default=""),
                     "affiliate_code": env("UBEREATS_AFFILIATE_CODE", default="")},
    },
    "remittance": {
        "wise":   {"affiliate_url": env("WISE_AFFILIATE_URL", default=""),
                   "api_token": env("WISE_API_TOKEN", default="")},
        "lemfi":  {"affiliate_url": env("LEMFI_AFFILIATE_URL", default=""),
                   "api_token": env("LEMFI_API_TOKEN", default="")},
        "remitly": {"affiliate_url": env("REMITLY_AFFILIATE_URL", default="")},
        "taptap":  {"affiliate_url": env("TAPTAP_AFFILIATE_URL", default="")},
    },

    "payouts": {
        "paystack": {"secret_key": env("PAYSTACK_SECRET_KEY", default="")},
        # Pays withdrawals from the Flutterwave balance. DEFAULT_PROVIDER_PAYOUTS=flutterwave
        "flutterwave": {"secret_key": env("FLUTTERWAVE_SECRET_KEY", default=""),
                        "secret_hash": env("FLUTTERWAVE_SECRET_HASH", default=""),
                        # Fixed-IP proxy for transfer calls (Flutterwave whitelists single IPs;
                        # Render's outbound IPs change). e.g. the URL QuotaGuard Static / Fixie gives you.
                        "proxy_url": (env("FLUTTERWAVE_PROXY_URL", default="")
                                      or env("QUOTAGUARDSTATIC_URL", default="")
                                      or env("FIXIE_URL", default=""))},
        "mock": {},
    },

    "giftcards": {"g2a": {"url": env("G2A_REFLINK", default="")}},


}


# --------------------------------------------------------------------------
# Currencies (wallet switches active currency by user country/location)
# --------------------------------------------------------------------------
SUPPORTED_CURRENCIES = ["NGN", "USD", "GBP", "EUR"]
DEFAULT_CURRENCY = "NGN"


# --------------------------------------------------------------------------
# Social authentication (Google / Facebook / Apple)
# --------------------------------------------------------------------------
SOCIAL_AUTH = {
    "google":   {"client_ids": env.list("GOOGLE_CLIENT_IDS", default=[])},
    "facebook": {"app_id": env("FACEBOOK_APP_ID", default=""),
                 "app_secret": env("FACEBOOK_APP_SECRET", default="")},
    # Sign in with Apple from the iOS app: the identity token's audience is the
    # app's bundle ID. Add a Services ID here too if Apple sign-in comes to the web.
    # An empty APPLE_CLIENT_IDS still falls back to the bundle ID.
    "apple":    {"client_ids": [c for c in env.list("APPLE_CLIENT_IDS", default=[]) if c.strip()]
                               or ["com.oam.mobile"]},
}
# DEV ONLY: lets you test the link-or-create flow with token "MOCK".
# Must stay False in production (it is overridden there anyway).
SOCIAL_AUTH_ALLOW_MOCK = env.bool("SOCIAL_AUTH_ALLOW_MOCK", default=DEBUG)

EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)


# ---------------------------------------------------------------- email
APP_DISPLAY_NAME = env("APP_DISPLAY_NAME", default="OAM Platform")

EMAIL_HOST = env("EMAIL_HOST", default="mail.oam-app.com")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)      # ← ADDED
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL",
    default=f"{APP_DISPLAY_NAME} <{EMAIL_HOST_USER or 'no-reply@oam-app.com'}>",
)
# Seconds to wait for the mail server. Short, so a mail outage can't make
# sign-up hang (the user can always tap "Resend code").
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=15)

# HTTPS email API (Resend or Brevo). Render's free plan blocks SMTP ports, so
# set these there instead of the SMTP settings. See apps/common/email_backends.py.
EMAIL_API_PROVIDER = env("EMAIL_API_PROVIDER", default="")
EMAIL_API_KEY = env("EMAIL_API_KEY", default="")

# Order: explicit EMAIL_BACKEND > email API > SMTP > console (local dev: the
# email just prints to the terminal instead).
EMAIL_BACKEND = env(
    "EMAIL_BACKEND",
    default=("apps.common.email_backends.ApiEmailBackend" if (EMAIL_API_PROVIDER and EMAIL_API_KEY)
             else "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST_PASSWORD
             else "django.core.mail.backends.console.EmailBackend"),
)

# Withdrawal queue (apps/payouts): queued payouts are refunded after this many
# hours (0 = never); WITHDRAWAL_QUEUE_KEY enables POST /payouts/queue/run/ for an
# external scheduler; OPS_ALERT_EMAILS get "top up Paystack" alerts (default:
# superusers' emails).
WITHDRAWAL_QUEUE_MAX_HOURS = env.int("WITHDRAWAL_QUEUE_MAX_HOURS", default=72)
WITHDRAWAL_QUEUE_KEY = env("WITHDRAWAL_QUEUE_KEY", default="")
OPS_ALERT_EMAILS = [e for e in env.list("OPS_ALERT_EMAILS", default=[]) if e.strip()]

PAYSTACK_CALLBACK_URL = env("PAYSTACK_CALLBACK_URL", default="")
PAYSTACK_DEPOSIT_SUBACCOUNT_CODE = env("PAYSTACK_DEPOSIT_SUBACCOUNT_CODE", default="")
# Customer deposits always stay in the MAIN Paystack balance — withdrawals are paid
# from it. Only payments that are purely OAM income (seller/artisan upgrades, job
# plans) settle to this subaccount. Falls back to the old deposit subaccount code,
# so existing Render settings keep working.
PAYSTACK_REVENUE_SUBACCOUNT_CODE = env("PAYSTACK_REVENUE_SUBACCOUNT_CODE",
                                       default=PAYSTACK_DEPOSIT_SUBACCOUNT_CODE)
FLUTTERWAVE_REDIRECT_URL = env("FLUTTERWAVE_REDIRECT_URL", default=PAYSTACK_CALLBACK_URL)
# How customers may pay when funding a naira wallet through Flutterwave checkout.
FLUTTERWAVE_WALLET_PAYMENT_OPTIONS = env("FLUTTERWAVE_WALLET_PAYMENT_OPTIONS",
                                         default="card,banktransfer,ussd")

# Gateway used ONLY for Marketplace/Artisan listing-upgrade payments (Pro/
# Premium seller tiers and artisan boosts). Everything else uses
# DEFAULT_PROVIDERS["payments"]. Set to "paystack" to revert.
LISTING_UPGRADE_PROVIDER = env("LISTING_UPGRADE_PROVIDER", default="flutterwave")

# --- Cloudinary (file uploads) ----------------------------------------------
# The browser uploads straight to Cloudinary using a signature generated here,
# so large videos never pass through this server. The SECRET must stay
# server-side: it's what proves an upload was authorised by us.
# [oam-seo] Public web address used in canonical URLs, the sitemap and link previews.
SEO_SITE_URL = env("SEO_SITE_URL", default="https://www.oam-app.com")
# Where to fetch the web app's index.html for server-rendered previews (default: SEO_SITE_URL/index.html).
SEO_SHELL_URL = env("SEO_SHELL_URL", default="")
# Bus tickets stay "coming soon" until the live provider keys are in: set to true to open booking.
BUS_TICKETS_LIVE = env.bool("BUS_TICKETS_LIVE", default=False)
CLOUDINARY_CLOUD_NAME = env("CLOUDINARY_CLOUD_NAME", default="")
# Artisan work videos go live on upload (admins can still reject them).
ARTISAN_VIDEOS_AUTO_APPROVE = env.bool("ARTISAN_VIDEOS_AUTO_APPROVE", default=True)
CLOUDINARY_API_KEY = env("CLOUDINARY_API_KEY", default="")
CLOUDINARY_API_SECRET = env("CLOUDINARY_API_SECRET", default="")


# --- Assistant --------------------------------------------------------------
# Optional. With a key, the assistant answers freely using a language model.
# Without one it falls back to answering from the built-in knowledge base, so
# the feature works either way and the button is never broken.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
ASSISTANT_MODEL = env("ASSISTANT_MODEL", default="claude-sonnet-4-6")
RELOADLY_CHARGE_PROVIDER = env("RELOADLY_CHARGE_PROVIDER", default="flutterwave")


# [oam-jobs] ------------------------------------------------------------------------
# Jobs & Recruitment
# --------------------------------------------------------------------------
# Real-time chat + live pipeline updates (Django Channels). With REDIS_URL set,
# every web worker shares one channel layer; without it (local dev) an
# in-memory layer is used, which only works with a single process.
_REDIS_FOR_CHANNELS = env("REDIS_URL", default="")
CHANNEL_LAYERS = (
    {"default": {"BACKEND": "channels_redis.core.RedisChannelLayer",
                  "CONFIG": {"hosts": [_REDIS_FOR_CHANNELS]}}}
    if _REDIS_FOR_CHANNELS else
    {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
)

# Run alert fan-out / moderation on Celery (True) or inline after commit (False).
# Leave False until a Celery worker is actually running in production.
JOBS_USE_CELERY = env.bool("JOBS_USE_CELERY", default=False)
# Hold listings from unverified employers for staff review before they go live.
JOBS_MODERATE_UNVERIFIED = env.bool("JOBS_MODERATE_UNVERIFIED", default=False)
# Risk score (0-100) at which a listing is flagged / held for review.
JOBS_FLAG_THRESHOLD = env.int("JOBS_FLAG_THRESHOLD", default=40)
JOBS_HOLD_THRESHOLD = env.int("JOBS_HOLD_THRESHOLD", default=70)
# Gateway for employer plans / job credits / boosts (defaults to the listing one).
JOBS_PAYMENT_PROVIDER = env("JOBS_PAYMENT_PROVIDER", default=LISTING_UPGRADE_PROVIDER)

from celery.schedules import crontab  # noqa: E402

CELERY_BEAT_SCHEDULE = {
    **globals().get("CELERY_BEAT_SCHEDULE", {}),
    "jobs-expire-listings": {"task": "jobs.expire_listings",
                             "schedule": crontab(minute="*/15")},
    "jobs-alert-digests": {"task": "jobs.send_due_alert_digests",
                           "schedule": crontab(minute=5)},
    "jobs-flag-suspicious": {"task": "jobs.flag_suspicious_listings",
                             "schedule": crontab(minute=20, hour="*/6")},
    "jobs-plan-reminders": {"task": "jobs.subscription_reminders",
                            "schedule": crontab(minute=0, hour=9)},
    "jobs-matching-index": {"task": "jobs.rebuild_matching_index",
                            "schedule": crontab(minute=40)},
}
CELERY_TASK_ROUTES = {**CELERY_TASK_ROUTES, "jobs.*": {"queue": "default"}}


# --------------------------------------------------------------------------- #
# oam-security: security hardening
# --------------------------------------------------------------------------- #
# Shared cache (throttle counters, PIN lockouts) — Redis when available so the
# limits hold across every worker; per-process memory otherwise.
_SEC_REDIS = env("REDIS_URL", default="")
if _SEC_REDIS:
    # Shared, capped connection pool + in-memory fallback (apps/common/cache.py):
    # Redis being full or down must never break logins or payments.
    CACHES = {"default": {
        "BACKEND": "apps.common.cache.ResilientRedisCache",
        "LOCATION": _SEC_REDIS, "KEY_PREFIX": "oam",
        "OPTIONS": {
            "pool_class": "redis.BlockingConnectionPool",
            "max_connections": env.int("CACHE_REDIS_MAX_CONNECTIONS", default=10),
            "timeout": 2,                 # seconds to wait for a free pooled connection
            "socket_connect_timeout": 2,
            "socket_timeout": 2,
        },
    }}

# Brute-force limits for the public auth endpoints (see apps/accounts/throttles.py).
# Every endpoint also gets a generous baseline (anon per IP, user per account);
# views with their own throttle_classes use those instead.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        **REST_FRAMEWORK.get("DEFAULT_THROTTLE_RATES", {}),
        "auth_login": env("THROTTLE_AUTH_LOGIN", default="10/min"),           # per IP
        "auth_login_account": env("THROTTLE_AUTH_LOGIN_ACCOUNT", default="20/hour"),  # per email/phone
        "auth_otp": "10/min",
        "auth_otp_account": "15/hour",
        "auth_reset": "5/hour",
        "auth_reset_account": "5/hour",
        "auth_register": "20/hour",
        "auth_social": "30/min",
        # Per user: purchases / transfers / withdrawals / funding, and lookups.
        "money": env("THROTTLE_MONEY", default="20/min"),
        "lookup": env("THROTTLE_LOOKUP", default="30/min"),
        # Signed-out marketplace browsing, per IP.
        "guest_browse": env("THROTTLE_GUEST_BROWSE", default="120/min"),
        "pin_reset": "5/hour",
        "anon": env("THROTTLE_ANON", default="300/min"),
        "user": env("THROTTLE_USER", default="600/min"),
    },
}

# Password strength for new passwords (register / reset). The serializers
# already call validate_password(); until now no rules were configured.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Short-lived access tokens: a leaked token is only useful briefly. The web and
# mobile apps refresh silently with the (rotating, blacklisted) refresh token.
SIMPLE_JWT = {**SIMPLE_JWT,
              "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("JWT_ACCESS_MINUTES", default=30))}

# Transaction PIN lockout (apps/accounts/pin_lockout.py).
PIN_MAX_ATTEMPTS = env.int("PIN_MAX_ATTEMPTS", default=5)
PIN_LOCK_MINUTES = env.int("PIN_LOCK_MINUTES", default=15)

# API schema / Swagger: public in development, admin-only in production.
if not DEBUG:
    SPECTACULAR_SETTINGS = {**SPECTACULAR_SETTINGS,
                            "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"]}


# [oam-deliveries] ------------------------------------------------------------------
# Delivery & Dispatch
# --------------------------------------------------------------------------
# Card payments for deliveries (wallet payments need no gateway).
DELIVERIES_PAYMENT_GATEWAY = env("DELIVERIES_PAYMENT_GATEWAY", default="flutterwave")
# Secret for POST /api/v1/deliveries/internal/tick/ (falls back to JOBS_CRON_SECRET).
DELIVERIES_CRON_SECRET = env("DELIVERIES_CRON_SECRET", default="")

# Flat OAM service fee added on top of these bills (NGN). Airtime/data have none.
# Personal O.A.M account numbers (Flutterwave permanent virtual accounts).
# Leave off until Flutterwave has enabled the product on the O.A.M account.
VIRTUAL_ACCOUNTS_ENABLED = env.bool("VIRTUAL_ACCOUNTS_ENABLED", default=False)
# Optional O.A.M fee on each incoming transfer: percent, capped in naira (0 = free).
VIRTUAL_ACCOUNT_FEE_PCT = env.float("VIRTUAL_ACCOUNT_FEE_PCT", default=0)
VIRTUAL_ACCOUNT_FEE_CAP = env.float("VIRTUAL_ACCOUNT_FEE_CAP", default=0)

# Path of the Django admin (keep the trailing slash).
ADMIN_URL = env("ADMIN_URL", default="admin/")

# Marketplace: days a listing stays up before its seller must renew it.
MARKETPLACE_LISTING_DAYS = env.int("MARKETPLACE_LISTING_DAYS", default=90)

# Anti-abuse: most bill purchases one (non-staff) account may make. 0 = no limit.
BILL_MAX_ORDERS_PER_HOUR = env.int("BILL_MAX_ORDERS_PER_HOUR", default=10)
BILL_MAX_ORDERS_PER_DAY = env.int("BILL_MAX_ORDERS_PER_DAY", default=30)
# Same purchase (user + service + recipient + amount) twice within this many
# seconds is refused as an accidental double tap / replay. 0 = off.
BILL_DUPLICATE_WINDOW_SECONDS = env.int("BILL_DUPLICATE_WINDOW_SECONDS", default=30)
# Largest single bill payment (naira).
BILL_MAX_AMOUNT = env.int("BILL_MAX_AMOUNT", default=500000)
# Withdrawals and wallet-to-wallet transfers: per-user daily caps (naira, 0 = off).
# New accounts (first NEW_ACCOUNT_DAYS days) get the lower cap - this is the main
# defence against stolen-card cash-out (fund with a stolen card, withdraw to a bank).
WITHDRAW_DAILY_LIMIT = env.int("WITHDRAW_DAILY_LIMIT", default=1000000)
TRANSFER_DAILY_LIMIT = env.int("TRANSFER_DAILY_LIMIT", default=1000000)
NEW_ACCOUNT_DAYS = env.int("NEW_ACCOUNT_DAYS", default=3)
NEW_ACCOUNT_WITHDRAW_DAILY_LIMIT = env.int("NEW_ACCOUNT_WITHDRAW_DAILY_LIMIT", default=20000)
NEW_ACCOUNT_TRANSFER_DAILY_LIMIT = env.int("NEW_ACCOUNT_TRANSFER_DAILY_LIMIT", default=20000)
# Accounts without a password (Google / Apple sign-in) set their first PIN with no
# extra proof, so a hijacked session could set one: hold withdrawals and transfers
# for this many hours after such a PIN is created. 0 = off.
PASSWORDLESS_PIN_COOLDOWN_HOURS = env.int("PASSWORDLESS_PIN_COOLDOWN_HOURS", default=12)
# After "forgot PIN" (email code), withdrawals and transfers wait this long, so a
# hijacked account can't reset the PIN and cash out at once. Bills still work. 0 = off.
PIN_RESET_COOLDOWN_HOURS = env.int("PIN_RESET_COOLDOWN_HOURS", default=6)
# Ask for the transaction PIN on wallet bill payments. False = check it when the
# app sends one (rollout); set True once every app version sends the PIN.
BILL_PIN_REQUIRED = env.bool("BILL_PIN_REQUIRED", default=False)
# New accounts (first N days) may spend at most this much on bills per day. 0 = off.
BILL_NEW_ACCOUNT_DAYS = env.int("BILL_NEW_ACCOUNT_DAYS", default=3)
BILL_NEW_ACCOUNT_DAILY_LIMIT = env.int("BILL_NEW_ACCOUNT_DAILY_LIMIT", default=50000)

BILL_SERVICE_FEES = {
    "cable": env.int("CABLE_SERVICE_FEE", default=50),
    "electricity": env.int("ELECTRICITY_SERVICE_FEE", default=50),
    "betting": env.int("BETTING_SERVICE_FEE", default=0),
    "education": env.int("EDUCATION_SERVICE_FEE", default=0),
    "epin": env.int("EPIN_SERVICE_FEE", default=0),
}

# O.A.M admin accounts that share ONE company wallet (owned by COMPANY_WALLET_OWNER):
# all of them see and spend the same balance. Leave COMPANY_WALLET_OWNER empty to disable.
COMPANY_WALLET_OWNER = env("COMPANY_WALLET_OWNER", default="oammotors@gmail.com")
COMPANY_WALLET_SHARED_WITH = env.list("COMPANY_WALLET_SHARED_WITH",
                                      default=["oammotors@gmail.com", "gintason@gmail.com"])


# --- Gift cards & RMB via VTU.ng (apps.vtutrade) -----------------------------
# Off until VTU.ng approves O.A.M's KYB and the API key has the gift_cards / rmb scopes.
VTU_GIFTCARDS_ENABLED = env.bool("VTU_GIFTCARDS_ENABLED", default=False)
VTU_RMB_ENABLED = env.bool("VTU_RMB_ENABLED", default=False)
# Keep these off the iPhone app even when switched on (App Store: financial services).
VTU_TRADE_SHOW_ON_IOS = env.bool("VTU_TRADE_SHOW_ON_IOS", default=False)
# O.A.M's cut, in percent: added to gift card / RMB prices, taken from gift card sale payouts.
GIFTCARD_BUY_MARKUP_PCT = env.float("GIFTCARD_BUY_MARKUP_PCT", default=0)
GIFTCARD_SELL_MARGIN_PCT = env.float("GIFTCARD_SELL_MARGIN_PCT", default=0)
RMB_MARKUP_PCT = env.float("RMB_MARKUP_PCT", default=0)
