"""
Reusable base models shared across every domain app.

These are abstract — they create no tables themselves. Domain apps inherit
from them so behaviour (UUID PKs, timestamps, immutability) stays consistent.
"""
import uuid

from django.core.exceptions import PermissionDenied
from django.db import models


class TimeStampedModel(models.Model):
    """Adds self-managing created/updated timestamps."""
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDModel(models.Model):
    """Uses a non-sequential UUID primary key (for sensitive / financial rows)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class ImmutableModel(models.Model):
    """
    Append-only base for ledger / audit rows.

    Rows may be created but never updated or deleted through the ORM. The
    correct way to 'change' an immutable record is to write a new, reversing
    record. DB-level UPDATE/DELETE revocation should back this up in prod.
    """
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            raise PermissionDenied(
                "This record is immutable; create a reversing entry instead."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Immutable records cannot be deleted.")


class IdempotencyRecord(models.Model):
    """
    One row per (user, Idempotency-Key) on money-moving endpoints. A retried
    request with the same key gets the first response back instead of moving
    money a second time. See apps/common/idempotency.py.
    """
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=128)
    endpoint = models.CharField(max_length=200)
    request_hash = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)   # null = in progress
    response = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="uniq_idempotency_user_key")]

    def __str__(self):
        return f"{self.user_id} {self.key} -> {self.status_code}"
