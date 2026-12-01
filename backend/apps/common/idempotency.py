"""
Idempotency-Key support for money-moving endpoints.

    class PurchaseView(APIView):
        @idempotent
        def post(self, request): ...

If the client sends an `Idempotency-Key` header (any unique string, max 128
chars, e.g. a UUID per purchase), a retry with the same key returns the stored
response with `Idempotency-Replayed: true` instead of buying/paying again.
  * same key, request still running   -> 409 (try again shortly)
  * same key, DIFFERENT request body  -> 422 (keys can't be reused)
  * only successful (2xx) replies are stored; errors can be retried with the key
Requests without the header behave exactly as before.
"""
from __future__ import annotations

import hashlib
import json
from functools import wraps

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.response import Response

IGNORED_FIELDS = {"pin", "password", "current_pin"}


def _request_hash(request) -> str:
    data = request.data
    try:
        items = {k: (data.getlist(k) if hasattr(data, "getlist") else data[k]) for k in data.keys()}
    except Exception:  # noqa: BLE001
        items = {}
    clean = {k: v for k, v in items.items() if k not in IGNORED_FIELDS}
    blob = json.dumps(clean, sort_keys=True, default=lambda v: getattr(v, "name", str(v)))
    return hashlib.sha256(f"{request.path}|{blob}".encode()).hexdigest()


def idempotent(view_method):
    @wraps(view_method)
    def wrapper(self, request, *args, **kwargs):
        from .models import IdempotencyRecord

        key = (request.headers.get("Idempotency-Key") or "").strip()
        user = getattr(request, "user", None)
        if not key or not getattr(user, "is_authenticated", False):
            return view_method(self, request, *args, **kwargs)
        if len(key) > 128:
            return Response({"detail": "Idempotency-Key is too long (max 128)."},
                            status=status.HTTP_400_BAD_REQUEST)

        digest = _request_hash(request)
        try:
            with transaction.atomic():
                record = IdempotencyRecord.objects.create(
                    user=user, key=key, endpoint=request.path[:200], request_hash=digest)
        except IntegrityError:
            record = IdempotencyRecord.objects.filter(user=user, key=key).first()
            if record is None:                       # vanished between the two queries
                return Response({"detail": "Please retry."}, status=status.HTTP_409_CONFLICT)
            if record.request_hash != digest:
                return Response({"detail": "This Idempotency-Key was already used for a different request.",
                                 "reason": "idempotency_key_reused"},
                                status=status.HTTP_422_UNPROCESSABLE_ENTITY)
            if record.status_code is None:
                return Response({"detail": "This request is still being processed. Please wait.",
                                 "reason": "idempotency_in_progress"}, status=status.HTTP_409_CONFLICT)
            replay = Response(record.response, status=record.status_code)
            replay["Idempotency-Replayed"] = "true"
            return replay

        try:
            response = view_method(self, request, *args, **kwargs)
        except Exception:
            IdempotencyRecord.objects.filter(pk=record.pk).delete()
            raise
        code = getattr(response, "status_code", 500)
        if 200 <= code < 300 and isinstance(getattr(response, "data", None), (dict, list)):
            IdempotencyRecord.objects.filter(pk=record.pk).update(
                status_code=code, response=json.loads(json.dumps(response.data, default=str)))
        else:
            IdempotencyRecord.objects.filter(pk=record.pk).delete()   # errors may be retried
        return response
    return wrapper
