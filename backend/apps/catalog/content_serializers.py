from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from apps.accounts.operating_serializers import CurrencySerializer


class BilingualTextSerializer(serializers.Serializer):
    ar = serializers.CharField(max_length=20000)
    en = serializers.CharField(max_length=20000)

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) != {"ar", "en"}:
            raise serializers.ValidationError(_("Provide only Arabic and English text."))
        return super().to_internal_value(data)


class PublicPageWriteSerializer(serializers.Serializer):
    slug = serializers.SlugField(max_length=80)
    title = BilingualTextSerializer()
    body = BilingualTextSerializer()
    published = serializers.BooleanField(default=False)

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise serializers.ValidationError(_("Unknown public page field."))
        return super().to_internal_value(data)


class PublicPageSerializer(serializers.Serializer):
    slug = serializers.CharField()
    title = BilingualTextSerializer()
    body = BilingualTextSerializer()
    version = serializers.IntegerField()
    published_at = serializers.DateTimeField()


class HeadquartersHoursSerializer(serializers.Serializer):
    timezone = serializers.CharField(allow_null=True)
    workdays = serializers.ListField(child=serializers.IntegerField(), allow_null=True)
    holidays = serializers.ListField(child=serializers.DateField(), allow_null=True)
    opens = serializers.TimeField(allow_null=True)
    closes = serializers.TimeField(allow_null=True)
    pickup_start = serializers.TimeField(allow_null=True)
    pickup_end = serializers.TimeField(allow_null=True)
    return_due = serializers.TimeField(allow_null=True)


class HeadquartersSerializer(serializers.Serializer):
    version = serializers.IntegerField(allow_null=True)
    pickup_address = serializers.CharField(allow_null=True)
    pickup_directions = serializers.CharField(allow_null=True)
    contact_email = serializers.EmailField(allow_null=True)
    hours = HeadquartersHoursSerializer()
    currency = CurrencySerializer(allow_null=True)


class PublicCatalogSnapshotSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="pk")
    slug = serializers.CharField()
    names = serializers.DictField(child=serializers.CharField())
    description = serializers.DictField(child=serializers.CharField())
    guide = serializers.DictField(child=serializers.CharField())


@extend_schema_serializer(many=False)
class PublicCatalogSnapshotPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=0)
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PublicCatalogSnapshotSerializer(many=True)
    fetched_at = serializers.DateTimeField()
    offline_only = serializers.BooleanField(help_text="Always true; not a current offer.")
    requires_online_recheck = serializers.BooleanField(help_text="Always true before a decision.")
