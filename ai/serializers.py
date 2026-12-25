from rest_framework import serializers

from catalog.serializers import CategorySerializer


class ClassifySerializer(serializers.Serializer):
    text = serializers.CharField(min_length=5, max_length=2000)


class ClassifyResponseSerializer(serializers.Serializer):
    category = CategorySerializer(allow_null=True)
    is_urgent = serializers.BooleanField()
