from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from accounts.serializers import MeUpdateSerializer, SignupSerializer, UserSerializer
from alerts.stoploss import publish, stop_prices

User = get_user_model()


def _text(request, name: str) -> str:
    # 본문이 JSON 객체가 아니면(목록·문자열) .get이 없어 500이 난다. 빈 값으로 보고 '맞지 않음' 400으로 끝낸다
    data = request.data
    return str(data.get(name, "")) if isinstance(data, dict) else ""


def _check_csrf(request):
    # DRF는 로그인한 요청만 CSRF를 검사한다. 로그인 전 요청도 막아야 남의 계정으로 몰래 로그인시키는 공격(login CSRF)을 막는다
    SessionAuthentication().enforce_csrf(request)


class IpThrottle(SimpleRateThrottle):
    # AnonRateThrottle은 로그인한 요청을 세지 않아, 자기 계정으로 로그인한 채 남의 비밀번호를 끝없이 넣을 수 있다
    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class LoginThrottle(IpThrottle):
    scope = "login"


class SignupThrottle(IpThrottle):
    # 가입은 '이미 가입한 이메일'을 알려 주므로, 막지 않으면 가입 여부를 무제한 캐낼 수 있다
    scope = "signup"


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([SignupThrottle])
def signup(request):
    _check_csrf(request)
    s = SignupSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    user = s.save()
    login(request, user)
    return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login_view(request):
    _check_csrf(request)
    email = _text(request, "email")
    password = _text(request, "password")
    # authenticate()는 이메일을 대소문자 그대로 찾는다. 소문자 저장 전에 만든 계정도 받으려고 iexact로 찾는다
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        # 없는 계정이면 해시를 건너뛰어 응답이 빨라진다. 응답 시간으로 가입 여부가 드러나지 않게 한 번 돌린다(ModelBackend와 같은 방식)
        User().set_password(password)
    if user is None or not user.is_active or not user.check_password(password):
        # 어느 쪽이 틀렸는지 알리지 않는다(가입 여부를 캐낼 수 없게)
        raise ValidationError("이메일 또는 비밀번호가 맞지 않습니다.")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Response(UserSerializer(user).data)


@api_view(["POST"])
# 세션이 이미 끝난 뒤 로그아웃을 눌러도 403 없이 끝나게 한다
@permission_classes([AllowAny])
def logout_view(request):
    logout(request)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "PATCH", "DELETE"])
def me(request):
    user = request.user
    if request.method == "GET":
        return Response(UserSerializer(user).data)

    if request.method == "PATCH":
        s = MeUpdateSerializer(user, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        if "password" in s.validated_data:
            # 비밀번호를 바꾸면 Django가 다른 세션을 끊는데, 지금 세션까지 끊기지 않게 한다
            update_session_auth_hash(request, user)
        return Response(UserSerializer(user).data)

    # 탈퇴: 세션만 탈취된 경우 계정을 지우지 못하게 현재 비밀번호를 다시 받는다.
    if not user.check_password(_text(request, "current_password")):
        raise ValidationError({"current_password": ["현재 비밀번호가 맞지 않습니다."]})
    # 명세서 4.2: 지우면 손절선을 읽을 수 없으므로 먼저 잡아 두고, 지운 뒤 전부 해제로 보낸다
    stops, user_key = stop_prices(user), user.user_key
    user.delete()
    transaction.on_commit(lambda: publish(user_key, stops, {}))
    logout(request)
    return Response(status=status.HTTP_204_NO_CONTENT)
