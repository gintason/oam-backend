"""
Transaction PIN management.

The PIN authorizes money-out actions (bank withdrawals/transfers). It is stored
hashed (Django password hashers) on the user, never in plain text.

  GET  /wallet/pin/    -> {"has_pin": bool}
  POST /wallet/pin/    -> set or change the PIN
       set (first time): {"pin": "1234", "password": "<account password>"}
       change:           {"pin": "1234", "current_pin": "<old pin>"}

Setting the first PIN is authorized with the account password; changing an
existing PIN requires the current PIN. Accounts with no usable password (e.g.
provider-only) may set a first PIN without one.

Forgot PIN (email code):
  POST /wallet/pin/reset/request/  -> emails a 6-digit code     {"sent_to": "ch***@gmail.com"}
  POST /wallet/pin/reset/confirm/  {"code": "123456", "pin": "1234"} -> {"has_pin": true}
After a reset, withdrawals and transfers pause for PIN_RESET_COOLDOWN_HOURS.
"""
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework.throttling import UserRateThrottle

from apps.common.permissions import IsVerified


class PinResetThrottle(UserRateThrottle):
    scope = "pin_reset"


def _mask_email(email: str) -> str:
    name, _, domain = (email or "").partition("@")
    if not domain:
        return ""
    return f"{name[:2]}{'*' * max(3, len(name) - 2)}@{domain}"


class SetPinSerializer(serializers.Serializer):
    pin = serializers.RegexField(r"^\d{4,6}$", error_messages={
        "invalid": "PIN must be 4 to 6 digits."})
    password = serializers.CharField(required=False, allow_blank=True, write_only=True)
    current_pin = serializers.CharField(required=False, allow_blank=True, write_only=True)


class TransactionPinView(APIView):
    permission_classes = [IsAuthenticated, IsVerified]

    def get(self, request):
        return Response({"has_pin": request.user.has_transaction_pin})

    def post(self, request):
        s = SetPinSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user
        pin = s.validated_data["pin"]

        if user.has_transaction_pin:
            # Changing an existing PIN requires the current PIN.
            current = s.validated_data.get("current_pin") or ""
            if not user.check_transaction_pin(current):
                return Response({"detail": "Your current PIN is incorrect."},
                                status=status.HTTP_400_BAD_REQUEST)
        elif user.has_usable_password():
            # Setting the first PIN is authorized with the account password.
            password = s.validated_data.get("password") or ""
            if not user.check_password(password):
                return Response({"detail": "Your account password is incorrect."},
                                status=status.HTTP_400_BAD_REQUEST)

        user.set_transaction_pin(pin)
        user.save(update_fields=["transaction_pin", "pin_set_at", "updated_at"])
        return Response({"has_pin": True})


def bill_pin_error(request):
    """
    Transaction-PIN check for paying bills from the wallet. Returns a Response
    to send back if the PIN check fails, or None to carry on.

    BILL_PIN_REQUIRED (setting):
      False (rollout): a PIN that IS sent must be right; a missing PIN is allowed
                       so app versions without the PIN box keep working.
      True:            every wallet bill payment needs the right PIN.
    """
    from django.conf import settings as dj
    from rest_framework import status as http
    from rest_framework.response import Response

    pin = str((request.data or {}).get("pin") or "").strip()
    required = bool(getattr(dj, "BILL_PIN_REQUIRED", False))
    user = request.user
    if not pin and not required:
        return None
    if not user.has_transaction_pin:
        return Response({"detail": "Set a transaction PIN to pay bills from your wallet.",
                         "reason": "pin_not_set"}, status=http.HTTP_403_FORBIDDEN)
    if not pin:
        return Response({"detail": "Enter your transaction PIN.", "reason": "pin_required"},
                        status=http.HTTP_403_FORBIDDEN)
    if not user.check_transaction_pin(pin):
        return Response({"detail": "Incorrect transaction PIN.", "reason": "invalid_pin"},
                        status=http.HTTP_400_BAD_REQUEST)
    return None


class PinResetRequestView(APIView):
    """Forgot PIN, step 1: email a one-time code to the account's email."""
    permission_classes = [IsAuthenticated, IsVerified]
    throttle_classes = [PinResetThrottle]

    def post(self, request):
        from apps.accounts.models import OTPCode
        from apps.accounts.otp import issue_otp
        user = request.user
        if not user.email:
            return Response({"detail": "Add an email address to your account to reset your PIN, "
                                       "or contact support at info@oam-app.com."},
                            status=status.HTTP_400_BAD_REQUEST)
        otp = issue_otp(user, purpose=OTPCode.Purpose.PIN_RESET,
                        channel=OTPCode.Channel.EMAIL, destination=user.email)
        if not getattr(otp, "delivered", True):
            return Response({"detail": "We couldn't send the code right now. Please try again shortly."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"sent_to": _mask_email(user.email)})


class PinResetConfirmSerializer(serializers.Serializer):
    code = serializers.RegexField(r"^\d{4,8}$", error_messages={"invalid": "Enter the code from the email."})
    pin = serializers.RegexField(r"^\d{4,6}$", error_messages={"invalid": "PIN must be 4 to 6 digits."})


class PinResetConfirmView(APIView):
    """Forgot PIN, step 2: emailed code + new PIN."""
    permission_classes = [IsAuthenticated, IsVerified]
    throttle_classes = [PinResetThrottle]

    MESSAGES = {
        "no_active_code": "Request a new code first.",
        "expired": "That code has expired. Request a new one.",
        "too_many_attempts": "Too many wrong codes. Request a new one.",
        "invalid_code": "That code isn't right. Check the email and try again.",
    }

    def post(self, request):
        from django.utils import timezone
        from apps.accounts import pin_lockout
        from apps.accounts.models import OTPCode
        from apps.accounts.otp import verify_otp
        s = PinResetConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user
        ok, reason = verify_otp(user, purpose=OTPCode.Purpose.PIN_RESET, code=s.validated_data["code"])
        if not ok:
            return Response({"detail": self.MESSAGES.get(reason, "That code didn't work."), "reason": reason},
                            status=status.HTTP_400_BAD_REQUEST)
        user.set_transaction_pin(s.validated_data["pin"])
        user.pin_reset_at = timezone.now()
        user.save(update_fields=["transaction_pin", "pin_set_at", "pin_reset_at", "updated_at"])
        pin_lockout.clear(user.pk)
        try:
            from django.conf import settings
            from apps.notifications.services import notify
            hours = int(getattr(settings, "PIN_RESET_COOLDOWN_HOURS", 0) or 0)
            wait = (f" For your security, withdrawals and transfers are paused for {hours} hours."
                    if hours else "")
            notify(user, kind="general", title="Your transaction PIN was changed",
                   body="Your O.A.M transaction PIN was just reset." + wait +
                        " If this wasn't you, contact info@oam-app.com immediately.",
                   data={"type": "security.pin_reset"}, email=True)
        except Exception:  # noqa: BLE001 — never block the reset on a notification
            pass
        return Response({"has_pin": True})
