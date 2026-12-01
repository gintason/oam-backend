from rest_framework import serializers
from decimal import Decimal

from .models import ServiceTransaction


class FundInitSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("50"),
                                      max_value=Decimal("5000000"))
    currency = serializers.CharField(max_length=3)
    callback_url = serializers.CharField(max_length=300, required=False, allow_blank=True)

    def validate_currency(self, value):
        from apps.payments.pricing import supported_currencies
        ccy = str(value or "").upper()
        if ccy not in supported_currencies():
            raise serializers.ValidationError("This currency isn't supported for wallet funding.")
        return ccy


class ServiceTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceTransaction
        fields = ("id", "service_type", "provider", "status", "amount", "currency",
                  "internal_reference", "provider_reference", "created_at", "updated_at")
        read_only_fields = fields
