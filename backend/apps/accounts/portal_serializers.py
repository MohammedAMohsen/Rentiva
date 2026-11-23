from rest_framework import serializers

from apps.rentals.booking_serializers import BookingSummarySerializer
from apps.wallet.serializers import WalletSerializer

from .staff_serializers import OperatingStatusSerializer


class PortalMetadataSerializer(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    timezone = serializers.CharField(allow_null=True)
    local_date = serializers.DateField(allow_null=True)
    currency = serializers.CharField(allow_null=True)
    currency_exponent = serializers.IntegerField(allow_null=True)


class DashboardSerializer(PortalMetadataSerializer):
    upcoming = serializers.IntegerField()
    active = serializers.IntegerField()
    unread_notifications = serializers.IntegerField()
    unseen_support_replies = serializers.IntegerField()
    open_settlements = serializers.IntegerField()
    bookings = BookingSummarySerializer(many=True)
    booking_list_url = serializers.CharField(default="/api/v1/bookings/")
    support_url = serializers.CharField(default="/api/v1/conversations/")
    settlements_url = serializers.CharField(default="/api/v1/settlements/")
    wallet = WalletSerializer()
    operating_status = OperatingStatusSerializer()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data["operating_status"]["rentals_enabled"]:
            for booking in data["bookings"]:
                booking["available_actions"] = [
                    action
                    for action in booking["available_actions"]
                    if action not in {"amend", "extend"}
                ]
        return data


class CapabilitiesSerializer(serializers.Serializer):
    grants = serializers.ListField(child=serializers.CharField())
    routes = serializers.ListField(child=serializers.CharField())
