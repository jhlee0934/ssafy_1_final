import math

from rest_framework import serializers

from risk.profiles import PROFILES


class HoldingList(serializers.ListSerializer):
    # 저장(PUT /portfolio)은 전부 지운 빈 목록도 받으므로 하위 클래스가 0으로 낮춘다
    min_rows = 1

    # 목록 전체 검사는 행 검사보다 먼저 해야 1만 줄이 와도 행마다 검증하지 않는다.
    # DRF 기본 검사는 {"non_field_errors": [...]} dict를 줘서 명세서 4.3의 목록 오류 모양({"holdings": ["..."]})과 어긋난다
    def to_internal_value(self, data):
        if not isinstance(data, list):
            raise serializers.ValidationError(["보유 자산 목록이 아닙니다."])
        if len(data) < self.min_rows:
            raise serializers.ValidationError(["보유 자산을 한 줄 이상 넣어 주세요."])
        if len(data) > 100:
            raise serializers.ValidationError(["보유 자산은 100줄까지 넣을 수 있습니다."])
        return super().to_internal_value(data)


class HoldingSerializer(serializers.Serializer):
    class Meta:
        list_serializer_class = HoldingList

    market = serializers.ChoiceField(["kr", "us"], required=False)
    symbol = serializers.CharField(max_length=20, required=False)
    cash_currency = serializers.ChoiceField(["KRW", "USD"], required=False)
    # 상한이 없으면 합계·가격 범위가 inf로 넘쳐 JSON 응답에서 500이 난다. 1천조는 원화 현금으로도 넉넉하다
    quantity = serializers.FloatField(max_value=1e15)

    def validate_quantity(self, value):
        # DRF FloatField는 "NaN"·"inf"를 그대로 통과시키고, NaN <= 0은 거짓이라 따로 막는다
        if not math.isfinite(value) or value <= 0:
            raise serializers.ValidationError("0보다 큰 수여야 합니다.")
        return value

    def validate_symbol(self, value):
        # 미국 티커는 대문자로 저장한다(명세서 1장)
        return value.upper()

    def validate(self, attrs):
        has_stock = "market" in attrs and "symbol" in attrs
        has_any_stock_field = "market" in attrs or "symbol" in attrs
        if has_stock == ("cash_currency" in attrs) or (has_any_stock_field and not has_stock):
            raise serializers.ValidationError("종목(market·symbol)이나 현금(cash_currency) 중 하나만 넣어 주세요.")
        return attrs


class EvaluateSerializer(serializers.Serializer):
    holdings = HoldingSerializer(many=True)
    risk_profile = serializers.ChoiceField(list(PROFILES), required=False)

    def validate_holdings(self, rows):
        return check_duplicates(rows)


def check_duplicates(rows):
    # 편집 표는 같은 자산을 한 줄로만 두므로 중복은 화면 버그다. 합치면 위험 기여가 둘로 갈려 보인다
    # 두 번째 이후 행에 오류를 둬서 화면이 고칠 줄을 가리킬 수 있게 한다
    seen, errors = set(), []
    for r in rows:
        key = (r.get("market"), r.get("symbol"), r.get("cash_currency"))
        field = "cash_currency" if "cash_currency" in r else "symbol"
        errors.append({field: ["같은 자산이 두 번 들어 있습니다."]} if key in seen else {})
        seen.add(key)
    if any(errors):
        raise serializers.ValidationError(errors)
    return rows
