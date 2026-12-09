from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password as check_password_rules
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from risk.allocation import next_check_date
from risk.profiles import GROUPS, TEMPLATES

User = get_user_model()


class AllocationSerializer(serializers.Serializer):
    stock = serializers.IntegerField(min_value=0, max_value=100)
    bond = serializers.IntegerField(min_value=0, max_value=100)
    cash = serializers.IntegerField(min_value=0, max_value=100)

    def validate(self, attrs):
        if sum(attrs.values()) != 100:
            raise serializers.ValidationError("세 비율의 합이 100이어야 합니다.")
        return attrs


def _allocation_pct(user) -> dict[str, int]:
    if user.stock_pct is not None:
        return {"stock": user.stock_pct, "bond": user.bond_pct, "cash": user.cash_pct}
    return {g: round(v * 100) for g, v in TEMPLATES[user.risk_profile].items()}


class UserSerializer(serializers.ModelSerializer):
    # user_key는 가명 ID라 응답에 내보내지 않는다(Kafka·ES에서만 쓴다)
    allocation = serializers.SerializerMethodField()
    allocation_custom = serializers.SerializerMethodField()
    next_check_date = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["email", "nickname", "risk_profile", "allocation", "allocation_custom", "check_months",
                  "check_base_date", "next_check_date"]
        read_only_fields = fields

    def get_allocation(self, user):
        return _allocation_pct(user)

    def get_allocation_custom(self, user):
        return user.stock_pct is not None

    def get_next_check_date(self, user):
        return next_check_date(user.check_base_date, user.check_months, timezone.localdate()).isoformat()


class SignupSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ["email", "password", "nickname", "risk_profile"]
        # 모델의 unique 검사는 대소문자를 구분하므로 끄고 validate_email에서 직접 본다
        extra_kwargs = {"email": {"validators": []}}

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("이미 가입한 이메일입니다.")
        return value

    def validate(self, attrs):
        # 이메일과 비슷한 비밀번호를 거르려면 사용자 정보가 필요해 필드 단위가 아니라 여기서 본다
        try:
            check_password_rules(attrs["password"], User(email=attrs["email"]))
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": e.messages})
        return attrs

    def create(self, data):
        # validate_email과 저장 사이에 같은 이메일 가입이 끼면 유일 제약이 막는다. 500 대신 같은 400으로 알린다
        try:
            with transaction.atomic():
                return User.objects.create_user(**data)
        except IntegrityError:
            raise serializers.ValidationError({"email": ["이미 가입한 이메일입니다."]})


class MeUpdateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    current_password = serializers.CharField(write_only=True, required=False)
    allocation = AllocationSerializer(required=False, allow_null=True)

    class Meta:
        model = User
        fields = ["nickname", "risk_profile", "password", "current_password", "allocation", "check_months"]

    def validate(self, attrs):
        if "password" in attrs:
            if not self.instance.check_password(attrs.get("current_password", "")):
                raise serializers.ValidationError({"current_password": ["현재 비밀번호가 맞지 않습니다."]})
            try:
                check_password_rules(attrs["password"], self.instance)
            except DjangoValidationError as e:
                raise serializers.ValidationError({"password": e.messages})
        return attrs

    def update(self, user, data):
        data.pop("current_password", None)
        password = data.pop("password", None)
        # 설계 4.1: 성향을 바꾸면 사용자 비율을 지우고 새 템플릿으로 돌아간다. 같은 요청에 비율이 오면 그 비율이 이긴다
        profile_changed = "risk_profile" in data and data["risk_profile"] != user.risk_profile
        if "allocation" in data:
            alloc = data.pop("allocation")
            user.stock_pct, user.bond_pct, user.cash_pct = (alloc[g] for g in GROUPS) if alloc else (None, None, None)
        elif profile_changed:
            user.stock_pct = user.bond_pct = user.cash_pct = None
        for k, v in data.items():
            setattr(user, k, v)
        if password:
            user.set_password(password)
        user.save()
        return user
