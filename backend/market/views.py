from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from market import search

# 종목명·코드 자동완성이라 이보다 긴 입력은 붙여 넣기 실수로 본다
MAX_Q = 50


@api_view(["GET"])
@permission_classes([AllowAny])
def search_view(request):
    # 상단 검색창은 로그인 전에도 쓴다(명세서 4.3)
    q = request.query_params.get("q", "").strip()
    zone = request.query_params.get("zone") or None
    if len(q) > MAX_Q:
        raise ValidationError({"q": [f"검색어는 {MAX_Q}자 이하로 입력해 주세요."]})
    if zone is not None and zone not in search.ZONES:
        raise ValidationError({"zone": ["zone은 stock, bond, etf 중 하나입니다."]})
    # 입력 중에 지운 경우다. 빈 질의는 ES가 전부 맞는 것으로 볼 수 있어 부르지 않는다
    if not q:
        return Response([])
    try:
        return Response(search.search(q, zone))
    except search.SearchUnavailable as e:
        return Response({"detail": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
