"""
Mobile card-payment return bridge.

Paystack only accepts an https callback_url, so the mobile app points it here
(with ?app_return=<deep link>). After payment Paystack redirects to this page,
which immediately bounces the user back into the app via its deep link
(e.g. oam://card-return?reference=...). The app then verifies by reference.
"""
import json

from django.http import HttpResponse
from django.utils.html import escape
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView


def _safe_return(url: str) -> str:
    """Only bounce back into O.A.M (the app's deep-link schemes or our own
    website). Anything else - another site, javascript: - is dropped, so this
    page can't be used for phishing redirects or script injection."""
    from urllib.parse import urlparse
    from django.conf import settings
    u = (url or "").strip()
    if not u or any(c in u for c in "\r\n\t<>\"'`\\"):
        return ""
    parsed = urlparse(u)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = {s.strip().lower() for s in
                       getattr(settings, "APP_RETURN_SCHEMES", ["oammobile", "oam", "exp", "exps"]) if s.strip()}
    if scheme in allowed_schemes:
        return u
    if scheme == "https":
        site = (urlparse(getattr(settings, "FRONTEND_URL", "") or "").hostname or "").lower()
        base = site[4:] if site.startswith("www.") else site
        host = (parsed.hostname or "").lower()
        if base and (host == base or host.endswith("." + base)):
            return u
    return ""


class CardPurchaseReturnView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        app_return = _safe_return(request.query_params.get("app_return", "") or "")
        ref = request.query_params.get("reference") or request.query_params.get("trxref") or ""
        ref = "".join(ch for ch in str(ref) if ch.isalnum() or ch in "-_")[:100]

        target = app_return
        if target and ref:
            sep = "&" if "?" in target else "?"
            target = f"{target}{sep}reference={ref}"

        target_js = json.dumps(target)
        target_html = escape(target)
        html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<title>Returning to OAM</title>"
            f"<script>try{{if({target_js}){{window.location.replace({target_js});}}}}catch(e){{}}</script>"
            "</head><body style='font-family:-apple-system,Segoe UI,Roboto,sans-serif;"
            "text-align:center;padding:48px 24px;color:#111'>"
            "<h3 style='margin:0 0 8px'>Payment complete</h3>"
            "<p style='color:#6B7280'>Returning you to the OAM app&hellip;</p>"
            f"<p><a style='color:#0B7327;font-weight:600' href='{target_html}'>"
            "Tap here if it doesn't return automatically</a></p>"
            "</body></html>"
        )
        return HttpResponse(html, content_type="text/html")
