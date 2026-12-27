from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

DEFAULT_CANCELLATION_GRACE_MINUTES = 60


class CancellationPolicySerializer(serializers.Serializer):
    grace_minutes = serializers.IntegerField(min_value=0, max_value=120)

    def validate(self, attrs):
        if (
            set(self.initial_data) != {"grace_minutes"}
            or type(self.initial_data["grace_minutes"]) is not int
        ):
            raise serializers.ValidationError("Specify only grace_minutes as an integer.")
        return attrs


class CurrencySerializer(serializers.Serializer):
    code = serializers.RegexField(r"^[A-Z]{3}$")
    exponent = serializers.IntegerField(min_value=0, max_value=4)


class CalendarSerializer(serializers.Serializer):
    timezone = serializers.CharField(max_length=80)
    workdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), min_length=1, max_length=7
    )
    holidays = serializers.ListField(child=serializers.DateField(), max_length=366)
    opens = serializers.TimeField()
    closes = serializers.TimeField()
    pickup_start = serializers.TimeField()
    pickup_end = serializers.TimeField()
    return_due = serializers.TimeField()
    minimum_days = serializers.IntegerField(min_value=1, max_value=366)
    maximum_days = serializers.IntegerField(min_value=1, max_value=366)
    horizon_days = serializers.IntegerField(min_value=1, max_value=366)
    allocation_attempts = serializers.IntegerField(min_value=1, max_value=10000)
    allocation_ms = serializers.IntegerField(min_value=1, max_value=250)

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise serializers.ValidationError("Choose a valid IANA time zone.") from None
        return value

    def validate(self, values):
        if not (
            values["opens"] <= values["pickup_start"] < values["pickup_end"]
            <= values["return_due"] < values["closes"]
        ):
            raise serializers.ValidationError("Pickup and return must fit within working hours.")
        if not values["minimum_days"] <= values["maximum_days"] <= values["horizon_days"] + 1:
            raise serializers.ValidationError("Rental limits must fit within the booking horizon.")
        return values
