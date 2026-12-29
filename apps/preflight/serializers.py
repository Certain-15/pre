from rest_framework import serializers


class RuleSerializer(serializers.Serializer):
    """The pass marks. The rules about them are in RuleService."""

    min_ppi = serializers.IntegerField()
    size_tolerance_in = serializers.DecimalField(max_digits=6, decimal_places=3)
    large_image_gb = serializers.DecimalField(max_digits=5, decimal_places=2)
    modified_at = serializers.DateTimeField(read_only=True)


class CheckResultSerializer(serializers.Serializer):
    """The result of one check."""

    code = serializers.CharField()
    level = serializers.CharField()
    required = serializers.CharField()
    actual = serializers.CharField()
    message = serializers.CharField()


class CheckRunSerializer(serializers.Serializer):
    """One run with its results, shown inside an artwork."""

    id = serializers.UUIDField()
    created_at = serializers.DateTimeField()
    results = CheckResultSerializer(many=True)
