from rest_framework import serializers


class LocationSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    accuracy_m = serializers.FloatField(min_value=0, required=False, allow_null=True)
    recorded_at = serializers.DateTimeField(required=False)


class CrowdSerializer(serializers.Serializer):
    level = serializers.ChoiceField(choices=["less", "moderate", "crowded"])
