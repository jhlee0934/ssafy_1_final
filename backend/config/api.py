"""서비스 전체가 쓰는 API 공통 뷰와 오류 형식(명세서 4.3)."""
from django.core.cache import cache
from django.db import connection
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from market import pipeline_status as pipeline


def exception_handler(exc, context):
    # 명세서 4.3: 오류는 {"detail": "..."}. 입력 검증 오류는 DRF가 필드별 dict를 주므로
    # 화면이 필드 옆에 띄울 수 있게 fields에 그대로 두고 detail을 덧붙인다
    response = drf_exception_handler(exc, context)
    if response is None or (isinstance(response.data, dict) and "detail" in response.data):
        return response
    if isinstance(response.data, list):
        # ValidationError("메시지")처럼 필드 없이 던진 오류는 그 메시지가 곧 detail이다
        response.data = {"detail": str(response.data[0])}
    else:
        response.data = {"detail": "입력값을 확인해 주세요.", "fields": response.data}
    return response


def _db_ok() -> bool:
    try:
        with connection.cursor() as c:
            c.execute("select 1")
        return True
    except Exception:
        return False


def _redis_ok() -> bool:
    try:
        cache.set("health", "1", 5)
        return cache.get("health") == "1"
    except Exception:
        return False


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    db, redis = _db_ok(), _redis_ok()
    ok = db and redis
    return Response({"status": "ok" if ok else "degraded", "db": db, "redis": redis},
                    status=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(["GET"])
@permission_classes([IsAdminUser])
def pipeline_status(request):
    # 명세서 4.3 pipeline/status: 단계별 건수·최신 시각. 저장소 하나가 꺼져도 그 단계만 error로 두고 200이다
    return Response(pipeline.status())


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request):
    # 세션 인증은 POST·PUT·DELETE에 CSRF 토큰이 필요하다. 첫 쓰기 요청 전에 프론트가 이걸 불러 쿠키를 받는다
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "POST", "PUT", "PATCH", "DELETE"])
@permission_classes([AllowAny])
def not_found(request, *args, **kwargs):
    # 없는 /api 경로도 HTML 404가 아니라 같은 JSON 형식으로 준다
    raise NotFound("없는 API 경로입니다.")
