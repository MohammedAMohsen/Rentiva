from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from apps.wallet.serializers import MinorUnitsField


class ReportQuerySerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    kind = serializers.ChoiceField(choices=["operations", "finance"], default="operations")

    def validate(self, values):
        days = (values["end_date"] - values["start_date"]).days
        if not 0 <= days <= 365:
            raise serializers.ValidationError(
                _("Choose an ordered date range of at most 366 days.")
            )
        # The exclusive following date must remain representable.
        if values["end_date"].year == 9999:
            raise serializers.ValidationError(_("Choose an end date before year 9999."))
        return values


class ReportRowSerializer(serializers.Serializer):
    date = serializers.DateField()
    metric = serializers.CharField()
    state = serializers.CharField()
    count = serializers.IntegerField()
    currency = serializers.CharField(allow_null=True)
    currency_exponent = serializers.IntegerField(allow_null=True)
    amount_minor = MinorUnitsField(allow_null=True)
    held_minor = MinorUnitsField(allow_null=True)


@extend_schema_serializer(many=False)
class ReportPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=0)
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ReportRowSerializer(many=True)
    generated_at = serializers.DateTimeField()
    timezone = serializers.CharField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
