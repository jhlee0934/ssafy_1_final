import math

from rest_framework import serializers

from risk.serializers import HoldingList, HoldingSerializer, check_duplicates


class SaveList(HoldingList):
    # 전부 지우고 저장하는 것도 저장이다
    min_rows = 0


def _finite(value):
    # DRF FloatField는 "NaN"·"inf"를 통과시킨다(risk.serializers와 같은 이유)
    if value is not None and not math.isfinite(value):
        raise serializers.ValidationError("유한한 수여야 합니다.")
    return value


class SaveRowSerializer(HoldingSerializer):
    class Meta:
        list_serializer_class = SaveList

    avg_price = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=1e15)
    stop_price = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=1e15)

    def validate_avg_price(self, value):
        return _finite(value)

    def validate_stop_price(self, value):
        return _finite(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "cash_currency" in attrs and (attrs.get("avg_price") is not None or attrs.get("stop_price") is not None):
            raise serializers.ValidationError("현금에는 평균단가·손절선을 넣을 수 없습니다.")
        return attrs


class PortfolioSaveSerializer(serializers.Serializer):
    holdings = SaveRowSerializer(many=True)
    from_proposal = serializers.BooleanField(default=False)

    def validate_holdings(self, rows):
        return check_duplicates(rows)


class PortfolioNameSerializer(serializers.Serializer):
    # CharField가 앞뒤 공백을 지운다. 공백만 있으면 빈 이름이라 막힌다
    name = serializers.CharField(max_length=30)
